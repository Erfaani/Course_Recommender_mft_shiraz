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
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import structlog
from django.db import transaction
from django.db.models import F

from rest_framework.exceptions import APIException

from accounts.models import UserSession
from catalog.models import Course
from common.enums import CourseStatus, InterestArea
from common.labels import label
from engine.llm.provider import ExplanationRequest, ExplanationResult, get_llm_provider, render_reason_fa
from engine.nlp.persian import normalize, to_persian_digits, tokenize
from engine.recommender.curriculum import SKILLS
from engine.recommender.engine import RecommendationEngine, RecommendationResult, ScoredCourse
from engine.recommender.learning_path import (
    LearningPathBuilder,
    LearningPathPlan,
    mark_shared_steps,
)
from engine.recommender.profile import AnswerSet, UserProfile, build_profile
from questionnaire.views import latest_answers
from recommendations.models import LearningPath, LearningPathStep, RecommendationItem, RecommendationRun

logger = structlog.get_logger(__name__)


class InsufficientInput(APIException):
    """The visitor gave nothing a recommendation could honestly be based on."""

    status_code = 422
    default_code = "insufficient_input"
    default_detail = (
        "از نوشته‌تان موضوعی پیدا نکردیم. لطفاً بنویسید دنبال یادگیری چه چیزی هستید، مثلاً «می‌خواهم "
        "پایتون یاد بگیرم»، یا به چند پرسش جواب بدهید."
    )


def has_enough_input(profile: UserProfile) -> bool:
    """Whether the profile says anything about what the visitor wants.

    One answered question is enough, and so is text that names a subject. Text
    without a recognised subject still counts when it is long enough for the
    semantic search to work with («دوست دارم با پارچه و رنگ کار کنم»).
    """
    if profile.names_a_subject or profile.goal or profile.current_level:
        return True
    return bool(profile.free_text) and len(tokenize(normalize(profile.free_text))) >= 4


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

    @property
    def engine(self) -> RecommendationEngine:
        return self._engine

    def load_profile(self, session_id: uuid.UUID) -> UserProfile:
        """Rebuild a user's profile from their latest answer per question.

        Answers are append-only with a `revision` counter, so the newest
        revision of each question wins.
        """
        values, free_text = latest_answers(session_id)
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
            )
            # The raw upstream payload and page HTML are several times larger
            # than everything the engine reads, for every course, every request.
            .defer("raw_payload", "description_html", "description_text", "instructor_bio")
            .prefetch_related("categories", "skills", "tags", "media", "schedules")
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
        if not has_enough_input(profile):
            raise InsufficientInput()
        candidates = self.load_candidates()

        result = self._engine.recommend(candidates, profile, top_n=top_n)
        plans = self.plan_paths(candidates, profile, result) if include_learning_path else []

        # Explanations first: with an HTTP provider configured this is network
        # I/O, and nothing slow may run while a transaction is open.
        snapshot = profile.to_snapshot()
        explained = [self._explain(scored, snapshot) for scored in result.items]
        explanations = {
            scored.course.id: explanation.bullets
            for scored, (_, explanation) in zip(result.items, explained, strict=True)
        }

        with transaction.atomic():
            run = RecommendationRun.objects.create(
                id=uuid.uuid4(),
                session=session,
                user_id=session.user_id,
                profile_snapshot=snapshot,
                weights_snapshot=result.weights,
                engine_version=result.engine_version,
                embedding_model=result.embedding_model,
                candidate_count=result.candidate_count,
                returned_count=len(result.items),
                filtered_out_count=result.filtered_out_count,
                duration_ms=result.duration_ms,
                used_fallback=result.used_fallback,
            )
            RecommendationItem.objects.bulk_create(
                [
                    RecommendationItem(
                        run=run,
                        course_id=scored.course.id,
                        rank=rank,
                        score=scored.score,
                        semantic_score=scored.semantic_score,
                        content_score=scored.content_score,
                        rule_score=scored.rule_score,
                        popularity_score=scored.popularity_score,
                        reason_codes=reasons,
                        explanation_fa=explanation.summary,
                        explanation_source=explanation.source,
                    )
                    for rank, (scored, (reasons, explanation)) in enumerate(
                        zip(result.items, explained, strict=True), start=1
                    )
                ]
            )
            # Incremented in the database, so simultaneous visitors cannot
            # overwrite each other's count.
            Course.objects.filter(id__in=[s.course.id for s in result.items]).update(
                recommend_count=F("recommend_count") + 1
            )
            for order, plan in enumerate(plans):
                self._persist_path(run, plan, sort_order=order)

            now = datetime.now(timezone.utc)
            session.last_activity_at = now
            session.is_completed = True
            session.completed_at = now
            session.save(update_fields=["last_activity_at", "is_completed", "completed_at"])

        logger.info(
            "recommendation.generated",
            run_id=str(run.id),
            returned=len(result.items),
            fallback=result.used_fallback,
        )
        return RecommendationBundle(
            run=run, result=result, plans=plans, profile=profile, explanations=explanations
        )

    @staticmethod
    def _explain(scored: ScoredCourse, snapshot: dict) -> tuple[list[dict], ExplanationResult]:
        reasons = [reason.to_dict() for reason in scored.reasons]
        explanation = asyncio.run(
            get_llm_provider().explain(
                ExplanationRequest(
                    course_title=scored.course.title_fa,
                    reasons=reasons,
                    match_percent=scored.match_percent,
                    profile_summary=snapshot,
                )
            )
        )
        return reasons, explanation

    def plan_paths(
        self,
        candidates: list[Course],
        profile: UserProfile,
        result: RecommendationResult,
    ) -> list[LearningPathPlan]:
        """Build one roadmap per interest, never mixing subjects.

        Planned from the whole catalogue rather than from the ranked list, so a
        foundation that ranks low for the visitor's query is still put first.
        The scores of the ranking pass are reused; nothing is embedded twice.
        """
        interests = list(profile.interests[: self.MAX_LEARNING_PATHS])
        guessed = False
        if not interests:
            inferred = self._paths.infer_interest(item.course for item in result.items)
            # A profile with neither a goal nor a word of text gives nothing to
            # infer from; the ranking would only reflect price and level.
            if inferred is None or not (profile.goal or profile.free_text):
                return []
            interests, guessed = [inferred], True

        plans = []
        for interest in interests:
            plan = self._paths.plan(candidates, profile, InterestArea(interest), result.course_scores)
            if plan is None:
                continue
            if guessed:
                plan.notes_fa.insert(
                    0,
                    "حوزه‌ای انتخاب نکرده بودید؛ این مسیر از روی نزدیک‌ترین دوره‌ها به پاسخ‌های "
                    "شما حدس زده شده است.",
                )
            plans.append(plan)
        mark_shared_steps(plans)
        return plans

    def _persist_path(self, run: RecommendationRun, plan: LearningPathPlan, *, sort_order: int) -> None:
        path = LearningPath.objects.create(
            run=run,
            interest=plan.interest,
            sort_order=sort_order,
            title_fa=plan.title_fa,
            summary_fa=plan.summary_fa,
            total_hours=plan.total_hours,
            # Zero is a real total (free courses); only None means unknown.
            total_cost_toman=(
                float(plan.total_cost_toman) if plan.total_cost_toman is not None else None
            ),
            estimated_weeks=plan.estimated_weeks,
            details=plan_details(plan),
        )
        LearningPathStep.objects.bulk_create(
            [
                LearningPathStep(
                    path=path,
                    step_number=step.step_number,
                    phase_number=step.phase_number,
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
        courses = list(
            Course.objects.only(
                "id", "click_count", "recommend_count", "positive_feedback_count",
                "negative_feedback_count", "popularity_score",
            )
        )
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

        # Net-negative feedback can push every score below zero.
        peak = max(raw.values())
        if peak <= 0:
            peak = 1.0
        for course in courses:
            course.popularity_score = max(0.0, min(1.0, raw[course.id] / peak))

        Course.objects.bulk_update(courses, ["popularity_score"])
        return len(courses)


_FIELD_LABELS_FA = {
    "goal": "هدف",
    "current_level": "سطح فعلی",
    "interests": "حوزه",
    "budget": "بودجه هر دوره",
    "weekly_time": "زمان هفتگی",
    "delivery_preference": "شیوه برگزاری",
    "certificate_importance": "گواهی",
    "known_skills": "بلدید",
    "unknown_skills": "بلد نیستید",
    "wanted_skills": "دنبالش هستید",
    "language": "زبان",
    "language_level": "سطح زبان",
}
_LABEL_KINDS = {
    "goal": "goal",
    "current_level": "difficulty",
    "interests": "interest",
    "delivery_preference": "delivery_preference",
    "certificate_importance": "certificate_importance",
    "budget": "budget",
    "weekly_time": "weekly_time",
}


def describe_interpretation(profile: UserProfile) -> list[dict]:
    """What was read from the free text, in Persian, for the visitor to check."""

    def show(name: str, value) -> str:
        if name.endswith("_skills"):
            return SKILLS[value].name_fa if value in SKILLS else str(value)
        if isinstance(value, (int, float)):
            number = to_persian_digits(f"{value:,.0f}" if name == "budget" else f"{value:g}")
            return f"{number} تومان" if name == "budget" else f"{number.replace('.', '٫')} ساعت"
        return label(_LABEL_KINDS.get(name, ""), value)

    described = []
    for entry in profile.interpretation:
        name, other = entry["field"], entry["conflicts_with"]
        note = None
        if name == "interests" and not entry["applied"]:
            note = "نوشته‌اید علاقه ندارید، ولی در پرسش‌نامه انتخابش کرده‌اید؛ انتخاب شما حفظ شد."
        elif other and entry["applied"]:
            note = f"چون نوشته بودید اصلاحش می‌کنید، جای پاسخ «{show(name, other)}» را گرفت."
        elif other:
            note = f"با پاسخ «{show(name, other)}» نمی‌خواند؛ پاسخ پرسش‌نامه ملاک شد."
        described.append(
            {
                "field": name,
                "label_fa": _FIELD_LABELS_FA.get(name, name),
                "value_fa": show(name, entry["value"]),
                "applied": entry["applied"],
                "evidence": entry["evidence"],
                "note_fa": note,
            }
        )
    return described


def plan_details(plan: LearningPathPlan) -> dict:
    """The parts of a roadmap that are not columns, as plain JSON.

    Courses are stored by id so an old run never shows a stale copy of a course.
    """
    return {
        "start_level_fa": plan.start_level_fa,
        "target_fa": plan.target_fa,
        "progression_fa": plan.progression_fa,
        "weekly_plan_fa": plan.weekly_plan_fa,
        "notes_fa": plan.notes_fa,
        "hours_known_steps": plan.hours_known_steps,
        "phases": [asdict(phase) for phase in plan.phases],
        "gaps": [asdict(gap) for gap in plan.gaps],
        "assumed": [
            {"name_fa": a.name_fa, "basis": a.basis, "course_id": a.course.id if a.course else None}
            for a in plan.assumed
        ],
        "next_course_ids": [c.id for c in plan.next_courses],
        "bundle_course_ids": [c.id for c in plan.bundles],
        "steps": [
            {
                "step_number": step.step_number,
                "skill_fa": step.skill_fa,
                "over_budget": step.over_budget,
                "requirements": [asdict(r) for r in step.requirements],
                "alternative_course_ids": [c.id for c in step.alternatives],
            }
            for step in plan.steps
        ],
    }


def count_active_courses() -> int:
    """Number of recommendable courses in the database."""
    return Course.objects.filter(status=CourseStatus.ACTIVE, deleted_at__isnull=True).count()
