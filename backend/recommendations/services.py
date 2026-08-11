"""Recommendation orchestration.

Ported from the previous FastAPI build's `app/services/recommendation_service.py`.
Bridges the HTTP layer and the pure engine: loads candidates, runs scoring,
generates the learning path and explanations, and persists the run so every
recommendation stays auditable.

One structural change from the original: Django's ORM is synchronous (per the
project's decision to run plain sync Django behind gunicorn rather than
mixing async views with a mostly-sync ecosystem), so this service is a plain
sync class. The one inherently async piece — `LLMProvider.explain()`, kept
async for parity with the optional HTTP-based providers — is bridged with
`asyncio.run()` per call; the default `LocalTemplateProvider` does no I/O at
all, so this costs nothing in the common case.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import structlog
from django.conf import settings

from accounts.models import UserSession
from catalog.models import Course
from common.enums import CourseStatus
from engine.llm.provider import ExplanationRequest, get_llm_provider, render_reason_fa
from engine.recommender.engine import RecommendationEngine, RecommendationResult
from engine.recommender.learning_path import LearningPathBuilder, LearningPathPlan
from engine.recommender.profile import AnswerSet, UserProfile, build_profile
from questionnaire.models import QuestionnaireAnswer
from recommendations.models import LearningPath, LearningPathStep, RecommendationItem, RecommendationRun

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class RecommendationBundle:
    """Everything the API needs to render a result page."""

    run: RecommendationRun
    result: RecommendationResult
    plans: list[LearningPathPlan]
    profile: UserProfile
    #: Persian explanation bullets keyed by course id.
    explanations: dict[int, list[str]]


class RecommendationService:
    #: Beyond this many separate roadmaps, a results page stops being
    #: scannable and starts being a wall of timelines.
    MAX_LEARNING_PATHS = 4

    def __init__(
        self,
        *,
        engine: RecommendationEngine | None = None,
        path_builder: LearningPathBuilder | None = None,
    ) -> None:
        self._engine = engine or RecommendationEngine()
        self._paths = path_builder or LearningPathBuilder()

    def load_profile(self, session_id: uuid.UUID) -> UserProfile:
        """Rebuild a user's profile from their latest answer per question.

        Answers are append-only with a `revision` counter, so the newest
        revision of each question wins.
        """
        rows = QuestionnaireAnswer.objects.filter(session_id=session_id).order_by(
            "question_key", "-revision"
        )

        values: dict[str, list[str]] = {}
        free_text: dict[str, str] = {}
        for row in rows:
            if row.question_key in values:
                continue  # Already have the newest revision for this question.
            values[row.question_key] = list(row.selected_values or [])
            if row.free_text:
                free_text[row.question_key] = row.free_text

        return build_profile(AnswerSet(values=values, free_text=free_text))

    def load_candidates(self) -> list[Course]:
        """Load every recommendable course with its relations eagerly attached.

        A single query with prefetches rather than lazy access per course:
        the engine touches categories, skills and tags for every candidate,
        which would otherwise be several hundred round trips.
        """
        return list(
            Course.objects.filter(
                status=CourseStatus.ACTIVE, admin_hidden=False, deleted_at__isnull=True
            ).prefetch_related("categories", "skills", "tags", "media", "schedules")
        )

    def recommend(
        self,
        session: UserSession,
        *,
        top_n: int | None = None,
        include_learning_path: bool = True,
    ) -> RecommendationBundle:
        """Generate, persist and explain a set of recommendations."""
        profile = self.load_profile(session.id)
        candidates = self.load_candidates()

        result = self._engine.recommend(candidates, profile, top_n=top_n)

        run = RecommendationRun.objects.create(
            id=uuid.uuid4(),
            session=session,
            user_id=session.user_id,
            profile_snapshot=profile.to_snapshot(),
            weights_snapshot=result.weights,
            engine_version=result.engine_version,
            embedding_model=result.embedding_model,
            candidate_count=result.candidate_count,
            returned_count=len(result.items),
            filtered_out_count=result.filtered_out_count,
            duration_ms=result.duration_ms,
            used_fallback=result.used_fallback,
        )

        provider = get_llm_provider()
        explanations: dict[int, list[str]] = {}
        items_to_save: list[RecommendationItem] = []
        courses_to_update: list[Course] = []

        for rank, scored in enumerate(result.items, start=1):
            reason_dicts = [reason.to_dict() for reason in scored.reasons]

            explanation = asyncio.run(
                provider.explain(
                    ExplanationRequest(
                        course_title=scored.course.title_fa,
                        reasons=reason_dicts,
                        match_percent=scored.match_percent,
                        profile_summary=profile.to_snapshot(),
                    )
                )
            )
            explanations[scored.course.id] = explanation.bullets

            items_to_save.append(
                RecommendationItem(
                    run=run,
                    course_id=scored.course.id,
                    rank=rank,
                    score=scored.score,
                    semantic_score=scored.semantic_score,
                    content_score=scored.content_score,
                    rule_score=scored.rule_score,
                    popularity_score=scored.popularity_score,
                    reason_codes=reason_dicts,
                    explanation_fa=explanation.summary,
                    explanation_source=explanation.source,
                )
            )
            # Denormalised counter, used by the popularity signal.
            scored.course.recommend_count += 1
            courses_to_update.append(scored.course)

        RecommendationItem.objects.bulk_create(items_to_save)
        if courses_to_update:
            Course.objects.bulk_update(courses_to_update, ["recommend_count"])

        plans: list[LearningPathPlan] = []
        if include_learning_path and len(result.items) >= 2:
            plans = self._build_learning_paths(run, candidates, profile, result)

        session.last_activity_at = datetime.now(timezone.utc)
        session.save(update_fields=["last_activity_at"])

        logger.info(
            "recommendation.generated",
            run_id=str(run.id),
            returned=len(result.items),
            fallback=result.used_fallback,
        )
        return RecommendationBundle(
            run=run, result=result, plans=plans, profile=profile, explanations=explanations
        )

    def _build_learning_paths(
        self,
        run: RecommendationRun,
        candidates: list[Course],
        profile: UserProfile,
        result: RecommendationResult,
    ) -> list[LearningPathPlan]:
        """Build one roadmap per selected interest, never mixing subjects.

        A single path built from the overall top-N recommendations routinely
        threads unrelated subjects together — a user who picked "هوش مصنوعی",
        "برنامه‌نویسی" and "هنر" would see one "roadmap" alternating between
        them as if each step built on the last. Instead, every selected
        interest gets its own path, built from courses re-ranked for *that*
        interest alone — reusing the full engine (hard filters, scoring,
        dedup) with a profile narrowed to just this interest — so ordering
        only ever implies a real pedagogical relationship.
        """
        if not profile.interests:
            # No interest signal to split on (an incomplete session): fall
            # back to one mixed path from the overall top matches rather than
            # showing nothing.
            plan = self._paths.build([scored.course for scored in result.items], profile)
            if plan is None:
                return []
            self._persist_path(run, plan, interest=None, sort_order=0)
            return [plan]

        plans: list[LearningPathPlan] = []
        for order, interest in enumerate(profile.interests[: self.MAX_LEARNING_PATHS]):
            narrowed_profile = dataclasses.replace(profile, interests=(interest,))
            narrowed_result = self._engine.recommend(candidates, narrowed_profile)
            plan = self._paths.build(
                [scored.course for scored in narrowed_result.items], narrowed_profile
            )
            if plan is None:
                continue
            self._persist_path(run, plan, interest=interest.value, sort_order=order)
            plans.append(plan)
        return plans

    def _persist_path(
        self,
        run: RecommendationRun,
        plan: LearningPathPlan,
        *,
        interest: str | None,
        sort_order: int,
    ) -> None:
        path = LearningPath.objects.create(
            run=run,
            interest=interest,
            sort_order=sort_order,
            title_fa=plan.title_fa,
            summary_fa=plan.summary_fa,
            total_hours=plan.total_hours,
            total_cost_toman=float(plan.total_cost_toman) if plan.total_cost_toman else None,
            estimated_weeks=plan.estimated_weeks,
        )
        LearningPathStep.objects.bulk_create(
            [
                LearningPathStep(
                    path=path,
                    step_number=step.step_number,
                    course_id=step.course.id if step.course else None,
                    title_fa=step.title_fa,
                    rationale_fa=step.rationale_fa,
                    estimated_hours=step.estimated_hours,
                    is_optional=step.is_optional,
                )
                for step in plan.steps
            ]
        )

    @staticmethod
    def render_reasons(reason_dicts: list[dict]) -> list[dict]:
        """Attach rendered Persian text to each reason for the API response."""
        rendered: list[dict] = []
        for reason in reason_dicts:
            text = render_reason_fa(str(reason.get("code", "")), reason.get("detail") or {})
            if text is None:
                continue
            rendered.append(
                {
                    "code": reason.get("code"),
                    "polarity": reason.get("polarity", "positive"),
                    "text_fa": text,
                    "detail": reason.get("detail") or {},
                }
            )
        return rendered

    def refresh_popularity_scores(self) -> int:
        """Recompute the popularity prior for every course.

        Combines recommendation impressions, outbound clicks and net
        feedback into a 0..1 score, normalised against the catalogue maximum
        so the value stays comparable as traffic grows.

        Click-through is weighted above raw impressions because impressions
        are a consequence of ranking — letting them drive ranking directly
        would create a feedback loop that entrenches whatever was shown first.
        """
        courses = list(Course.objects.all())
        if not courses:
            return 0

        raw: dict[int, float] = {}
        for course in courses:
            clicks = course.click_count
            impressions = max(1, course.recommend_count)
            ctr = clicks / impressions
            net_feedback = course.positive_feedback_count - course.negative_feedback_count
            raw[course.id] = (
                3.0 * ctr + 1.0 * (net_feedback / impressions) + 0.2 * min(1.0, impressions / 100)
            )

        peak = max(raw.values()) or 1.0
        for course in courses:
            course.popularity_score = max(0.0, min(1.0, raw[course.id] / peak))

        Course.objects.bulk_update(courses, ["popularity_score"])
        return len(courses)


def count_active_courses() -> int:
    """Number of recommendable courses, used by the health endpoint."""
    return Course.objects.filter(status=CourseStatus.ACTIVE, deleted_at__isnull=True).count()
