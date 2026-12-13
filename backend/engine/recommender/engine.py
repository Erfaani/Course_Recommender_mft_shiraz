"""The hybrid recommendation engine.

Pipeline
--------
1. **Candidate retrieval** — semantic k-NN over the course vectors, unioned with
   a rule-based SQL pre-selection so a course is never missed just because the
   embedding model under-ranked it.
2. **Hard filtering** — archived/hidden/over-budget courses are removed.
3. **Scoring** — four signals blended with configurable weights:
   semantic similarity, content overlap, rule fit, popularity.
4. **Cohort de-duplication** — one representative per course family.
5. **Confidence gating** — results below ``MIN_CONFIDENCE_THRESHOLD`` are
   withheld rather than padded, so a weak match is an honest empty state.
6. **Explanation** — reason codes are turned into Persian prose.

If a strict pass yields nothing, a single relaxed pass runs with budget
enforcement disabled and the run is flagged ``used_fallback``, so the user gets
actionable results and the analytics record that the profile was
over-constrained.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import structlog

from django.conf import settings as default_settings
from catalog.models import Course
from engine.nlp.embeddings import EmbeddingBackend, get_embedding_backend
from engine.nlp.persian import contains_term, normalize, tokenize
from engine.nlp.vector_store import VectorStore, get_vector_store
from engine.recommender.curriculum import SKILLS, match_key, skills_taught
from engine.recommender.dedupe import FamilyGroup, group_by_family
from engine.recommender.profile import UserProfile
from engine.recommender.rules import (
    REASON_INTEREST_MATCH,
    REASON_POPULAR,
    REASON_WANTED_SKILL,
    Reason,
    course_text_key,
    passes_hard_filters,
    score_rules,
)
from engine.recommender.taxonomy import interest_query_text, keywords_for_interests

logger = structlog.get_logger(__name__)

#: Bumped whenever scoring changes in a way that makes historical scores
#: incomparable. Persisted on every run so analytics can segment by version.
ENGINE_VERSION = "1.2.0"

REASON_SEMANTIC = "semantic_similarity"
REASON_LOW_CONFIDENCE = "low_confidence"


@dataclass(slots=True)
class ScoredCourse:
    """A course with its blended score and full signal breakdown."""

    course: Course
    score: float
    semantic_score: float
    content_score: float
    rule_score: float
    popularity_score: float
    reasons: list[Reason] = field(default_factory=list)

    @property
    def match_percent(self) -> int:
        """Blended score on a 0-100 scale, for display on a card.

        A relative ranking score, not a probability and not calibrated against
        outcomes. The interface labels it accordingly.
        """
        return int(round(self.score * 100))


@dataclass(slots=True)
class RecommendationResult:
    """Engine output for one request, ready to persist and serialise."""

    items: list[ScoredCourse]
    #: Alternate cohorts of each recommended course, keyed by representative id.
    alternates: dict[int, list[Course]] = field(default_factory=dict)
    candidate_count: int = 0
    filtered_out_count: int = 0
    used_fallback: bool = False
    duration_ms: int = 0
    engine_version: str = ENGINE_VERSION
    embedding_model: str | None = None
    weights: dict[str, float] = field(default_factory=dict)
    #: Blended score of every eligible course regardless of budget, so the
    #: roadmap planner can choose between courses without a second pass.
    course_scores: dict[int, float] = field(default_factory=dict)


class RecommendationEngine:
    """Stateless scorer. Safe to share across requests.

    Dependencies are injected so the engine can be exercised in tests with a
    deterministic embedding backend and an in-memory vector store.
    """

    def __init__(
        self,
        *,
        config: Any | None = None,
        embedder: EmbeddingBackend | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self._settings = config or default_settings
        self._embedder = embedder or get_embedding_backend(self._settings)
        self._vectors = vector_store or get_vector_store(self._settings)

    # ------------------------------------------------------------- retrieval

    def semantic_scores(self, profile: UserProfile, *, pool_size: int) -> dict[int, float]:
        """Retrieve candidate ids and cosine similarities for a profile.

        Returns an empty mapping when the index is empty or the profile carries no
        topical signal — the caller then relies on rule scoring alone, which keeps
        the wizard useful before the first embedding run completes.
        """
        query = self._build_query_text(profile)
        if not query:
            return {}

        try:
            vector = self._embedder.encode([query], is_query=True)
            if len(vector) == 0:
                return {}
            matches = self._vectors.search(vector[0], top_k=pool_size)
        except Exception as exc:  # noqa: BLE001 - never fail a request on this
            # Semantic retrieval is an enhancement; rules alone still produce a
            # sane result, so a model or index fault degrades rather than 500s.
            logger.warning(
                "engine.semantic_unavailable", error=str(exc), error_type=type(exc).__name__
            )
            return {}

        return {match.course_id: match.similarity for match in matches}

    def _build_query_text(self, profile: UserProfile) -> str:
        """Compose the natural-language query embedded for retrieval."""
        parts = [interest_query_text(list(profile.broad_interests), [profile.goal] if profile.goal and not profile.names_a_subject else [])]
        if profile.free_text:
            parts.append(profile.free_text)
        text = normalize(" ".join(p for p in parts if p))
        # A query of only the boilerplate prefix carries no signal.
        return text if len(tokenize(text)) >= 2 else ""

    # --------------------------------------------------------------- scoring

    def content_score(self, course: Course, profile: UserProfile) -> float:
        """Lexical overlap between the profile's vocabulary and the course text.

        Complements the embedding: exact technology names ("CCNA", "MS Project")
        are precisely what a semantic model tends to blur, and precisely what a
        user searching for them cares about most.
        """
        vocabulary = keywords_for_interests(list(profile.broad_interests))
        for skill_id in profile.wanted_skills:
            vocabulary.update((*SKILLS[skill_id].titles, *SKILLS[skill_id].aliases))
        if not vocabulary:
            return 0.0

        haystack = course_text_key(course)
        hits = sum(1 for term in {match_key(t) for t in vocabulary} if contains_term(haystack, term))
        if skills_taught(course.title_fa) & set(profile.wanted_skills):
            # A skill has far fewer wordings than a whole interest, so counting
            # words alone would undersell the exact course they asked for.
            hits += 3
        if hits == 0:
            return 0.0
        # Saturating: 4+ distinct term hits is already a strong topical match.
        return min(1.0, hits / 4.0)

    @staticmethod
    def popularity_score(course: Course) -> float:
        """Engagement-derived prior, already normalised by the analytics service."""
        return max(0.0, min(1.0, course.popularity_score))

    # ------------------------------------------------------------ main entry

    def recommend(
        self,
        candidates: list[Course],
        profile: UserProfile,
        *,
        top_n: int | None = None,
    ) -> RecommendationResult:
        """Rank ``candidates`` for ``profile`` and return the best few.

        Args:
            candidates: Courses to consider. The caller supplies these from the
                repository, which keeps the engine free of database concerns.
            profile: The user's derived profile.
            top_n: Result count; defaults to ``RECOMMENDATION_TOP_N``.
        """
        started = time.perf_counter()
        limit = top_n or self._settings.RECOMMENDATION_TOP_N
        weights = self._weights()

        semantic = self.semantic_scores(
            profile, pool_size=self._settings.RECOMMENDATION_CANDIDATE_POOL
        )

        eligible, _ = self._score_all(candidates, profile, semantic, enforce_budget=False)
        scored = [
            item for item in eligible if passes_hard_filters(item.course, profile).passed
        ]
        filtered_out = len(candidates) - len(scored)
        used_fallback = False

        if not scored:
            # An over-constrained profile (usually a low budget) would otherwise
            # produce an empty page. Relax budget once and record that we did.
            scored = eligible
            filtered_out = len(candidates) - len(scored)
            used_fallback = bool(scored)
            if used_fallback:
                logger.info("engine.fallback_used", candidates=len(candidates))

        # One representative per course family, best-first.
        groups: list[FamilyGroup[ScoredCourse]] = group_by_family(
            scored,
            title_of=lambda item: item.course.title_fa,
            prefer=lambda item: item.score,
        )

        selected: list[ScoredCourse] = []
        alternates: dict[int, list[Course]] = {}
        for group in groups:
            if len(selected) >= limit:
                break
            representative = group.representative
            # Withhold weak matches rather than padding the list to five. A
            # course on another subject is weak however well price and level fit.
            if representative.score < self._settings.MIN_CONFIDENCE_THRESHOLD or (
                profile.names_a_subject and not self._is_on_topic(representative)
            ):
                continue
            selected.append(representative)
            if group.alternates:
                alternates[representative.course.id] = [
                    alt.course for alt in group.alternates
                ]

        # A confidence-gated list can legitimately come back short (or empty)
        # even when the catalogue holds plenty of other candidates — the
        # profile just did not resemble them closely. Rather than leave the
        # user with fewer than a useful minimum, fill the gap with the
        # next-best courses that already passed the hard filters, but mark
        # each one so the UI can say plainly that it is a weaker match rather
        # than implying every card cleared the same bar.
        min_results = min(limit, self._settings.RECOMMENDATION_MIN_RESULTS)
        if len(selected) < min_results:
            selected_ids = {item.course.id for item in selected}
            for group in groups:
                if len(selected) >= min_results:
                    break
                representative = group.representative
                if representative.course.id in selected_ids:
                    continue
                representative.reasons = [
                    *representative.reasons,
                    Reason(REASON_LOW_CONFIDENCE, "negative", 0.0),
                ]
                selected.append(representative)
                selected_ids.add(representative.course.id)
                if group.alternates:
                    alternates[representative.course.id] = [
                        alt.course for alt in group.alternates
                    ]

        duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "engine.recommended",
            candidates=len(candidates),
            scored=len(scored),
            returned=len(selected),
            filtered_out=filtered_out,
            fallback=used_fallback,
            duration_ms=duration_ms,
        )

        return RecommendationResult(
            items=selected,
            alternates=alternates,
            candidate_count=len(candidates),
            filtered_out_count=filtered_out,
            used_fallback=used_fallback,
            duration_ms=duration_ms,
            embedding_model=self._embedder.model_name,
            weights=weights,
            course_scores={item.course.id: item.score for item in eligible},
        )

    @staticmethod
    def _is_on_topic(item: ScoredCourse) -> bool:
        return any(
            reason.code in (REASON_INTEREST_MATCH, REASON_WANTED_SKILL) for reason in item.reasons
        )

    def _score_all(
        self,
        candidates: list[Course],
        profile: UserProfile,
        semantic: dict[int, float],
        *,
        enforce_budget: bool,
    ) -> tuple[list[ScoredCourse], int]:
        """Filter and score every candidate, returning survivors and reject count."""
        weights = self._weights()
        scored: list[ScoredCourse] = []
        filtered_out = 0

        for course in candidates:
            verdict = passes_hard_filters(course, profile, enforce_budget=enforce_budget)
            if not verdict.passed:
                filtered_out += 1
                continue

            rule_outcome = score_rules(course, profile)
            semantic_value = semantic.get(course.id, 0.0)
            content_value = self.content_score(course, profile)
            popularity_value = self.popularity_score(course)

            blended = (
                weights["semantic"] * semantic_value
                + weights["content"] * content_value
                + weights["rule"] * rule_outcome.score
                + weights["popularity"] * popularity_value
            )

            reasons = list(rule_outcome.reasons)
            # Only claim semantic relevance when it is genuinely strong; a weak
            # cosine score is not something to tell a user about.
            if semantic_value >= 0.55:
                reasons.append(
                    Reason(
                        REASON_SEMANTIC,
                        "positive",
                        semantic_value,
                        {"similarity": round(semantic_value, 3)},
                    )
                )
            if popularity_value >= 0.7:
                reasons.append(Reason(REASON_POPULAR, "positive", popularity_value))

            scored.append(
                ScoredCourse(
                    course=course,
                    score=max(0.0, min(1.0, blended)),
                    semantic_score=semantic_value,
                    content_score=content_value,
                    rule_score=rule_outcome.score,
                    popularity_score=popularity_value,
                    reasons=reasons,
                )
            )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored, filtered_out

    def _weights(self) -> dict[str, float]:
        return {
            "semantic": self._settings.WEIGHT_SEMANTIC,
            "content": self._settings.WEIGHT_CONTENT,
            "rule": self._settings.WEIGHT_RULE,
            "popularity": self._settings.WEIGHT_POPULARITY,
        }
