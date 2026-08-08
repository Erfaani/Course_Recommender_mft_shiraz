"""Recommendation orchestration.

Bridges the HTTP layer and the pure engine: loads candidates, runs scoring,
generates the learning path and explanations, and persists the run so every
recommendation stays auditable.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.domain.enums import CourseStatus
from app.llm.provider import ExplanationRequest, get_llm_provider, render_reason_fa
from app.models.course import Course
from app.models.questionnaire import QuestionnaireAnswer
from app.models.recommendation import (
    LearningPath,
    LearningPathStep,
    RecommendationItem,
    RecommendationRun,
)
from app.models.user import UserSession
from app.recommender.engine import RecommendationEngine, RecommendationResult
from app.recommender.learning_path import LearningPathBuilder, LearningPathPlan
from app.recommender.profile import AnswerSet, UserProfile, build_profile

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class RecommendationBundle:
    """Everything the API needs to render a result page."""

    run: RecommendationRun
    result: RecommendationResult
    plan: LearningPathPlan | None
    profile: UserProfile
    #: Persian explanation bullets keyed by course id.
    explanations: dict[int, list[str]]


class RecommendationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        engine: RecommendationEngine | None = None,
        path_builder: LearningPathBuilder | None = None,
    ) -> None:
        self._session = session
        self._engine = engine or RecommendationEngine()
        self._paths = path_builder or LearningPathBuilder()

    async def load_profile(self, session_id: uuid.UUID) -> UserProfile:
        """Rebuild a user's profile from their latest answer per question.

        Answers are append-only with a ``revision`` counter, so the newest
        revision of each question wins.
        """
        rows = (
            await self._session.scalars(
                select(QuestionnaireAnswer)
                .where(QuestionnaireAnswer.session_id == session_id)
                .order_by(
                    QuestionnaireAnswer.question_key,
                    QuestionnaireAnswer.revision.desc(),
                )
            )
        ).all()

        values: dict[str, list[str]] = {}
        free_text: dict[str, str] = {}
        for row in rows:
            if row.question_key in values:
                continue  # Already have the newest revision for this question.
            values[row.question_key] = list(row.selected_values or [])
            if row.free_text:
                free_text[row.question_key] = row.free_text

        return build_profile(AnswerSet(values=values, free_text=free_text))

    async def load_candidates(self) -> list[Course]:
        """Load every recommendable course with its relations eagerly attached.

        A single query with eager loads rather than lazy access per course: the
        engine touches categories, skills and tags for all ~266 rows, which would
        otherwise be several hundred round trips.
        """
        stmt = (
            select(Course)
            .where(
                Course.status == CourseStatus.ACTIVE,
                Course.admin_hidden.is_(False),
                Course.deleted_at.is_(None),
            )
            .options(
                selectinload(Course.categories),
                selectinload(Course.skills),
                selectinload(Course.tags),
                selectinload(Course.media),
                selectinload(Course.schedules),
            )
        )
        return list((await self._session.scalars(stmt)).all())

    async def recommend(
        self,
        session: UserSession,
        *,
        top_n: int | None = None,
        include_learning_path: bool = True,
    ) -> RecommendationBundle:
        """Generate, persist and explain a set of recommendations."""
        profile = await self.load_profile(session.id)
        candidates = await self.load_candidates()

        result = self._engine.recommend(candidates, profile, top_n=top_n)

        run = RecommendationRun(
            id=uuid.uuid4(),
            session_id=session.id,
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
        self._session.add(run)
        await self._session.flush()

        provider = get_llm_provider()
        explanations: dict[int, list[str]] = {}

        for rank, scored in enumerate(result.items, start=1):
            reason_dicts = [reason.to_dict() for reason in scored.reasons]

            explanation = await provider.explain(
                ExplanationRequest(
                    course_title=scored.course.title_fa,
                    reasons=reason_dicts,
                    match_percent=scored.match_percent,
                    profile_summary=profile.to_snapshot(),
                )
            )
            explanations[scored.course.id] = explanation.bullets

            self._session.add(
                RecommendationItem(
                    run_id=run.id,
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

        plan: LearningPathPlan | None = None
        if include_learning_path and len(result.items) >= 2:
            plan = self._paths.build(
                [scored.course for scored in result.items], profile
            )
            if plan is not None:
                await self._persist_path(run, plan)

        session.last_activity_at = datetime.now(UTC)
        await self._session.flush()

        logger.info(
            "recommendation.generated",
            run_id=str(run.id),
            returned=len(result.items),
            fallback=result.used_fallback,
        )
        return RecommendationBundle(
            run=run,
            result=result,
            plan=plan,
            profile=profile,
            explanations=explanations,
        )

    async def _persist_path(self, run: RecommendationRun, plan: LearningPathPlan) -> None:
        path = LearningPath(
            run_id=run.id,
            title_fa=plan.title_fa,
            summary_fa=plan.summary_fa,
            total_hours=plan.total_hours,
            total_cost_toman=float(plan.total_cost_toman) if plan.total_cost_toman else None,
            estimated_weeks=plan.estimated_weeks,
        )
        self._session.add(path)
        await self._session.flush()

        for step in plan.steps:
            self._session.add(
                LearningPathStep(
                    path_id=path.id,
                    step_number=step.step_number,
                    course_id=step.course.id if step.course else None,
                    title_fa=step.title_fa,
                    rationale_fa=step.rationale_fa,
                    estimated_hours=step.estimated_hours,
                    is_optional=step.is_optional,
                )
            )

    @staticmethod
    def render_reasons(reason_dicts: list[dict]) -> list[dict]:
        """Attach rendered Persian text to each reason for the API response."""
        rendered: list[dict] = []
        for reason in reason_dicts:
            text = render_reason_fa(
                str(reason.get("code", "")), reason.get("detail") or {}
            )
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

    async def refresh_popularity_scores(self) -> int:
        """Recompute the popularity prior for every course.

        Combines recommendation impressions, outbound clicks and net feedback into
        a 0..1 score, normalised against the catalogue maximum so the value stays
        comparable as traffic grows.

        Click-through is weighted above raw impressions because impressions are a
        consequence of ranking — letting them drive ranking directly would create
        a feedback loop that entrenches whatever was shown first.
        """
        courses = list((await self._session.scalars(select(Course))).all())
        if not courses:
            return 0

        raw: dict[int, float] = {}
        for course in courses:
            clicks = course.click_count
            impressions = max(1, course.recommend_count)
            ctr = clicks / impressions
            net_feedback = course.positive_feedback_count - course.negative_feedback_count
            raw[course.id] = (
                3.0 * ctr
                + 1.0 * (net_feedback / impressions)
                + 0.2 * min(1.0, impressions / 100)
            )

        peak = max(raw.values()) or 1.0
        for course in courses:
            course.popularity_score = max(0.0, min(1.0, raw[course.id] / peak))

        await self._session.flush()
        return len(courses)


async def count_active_courses(session: AsyncSession) -> int:
    """Number of recommendable courses, used by the health endpoint."""
    return (
        await session.scalar(
            select(func.count())
            .select_from(Course)
            .where(
                Course.status == CourseStatus.ACTIVE,
                Course.deleted_at.is_(None),
            )
        )
    ) or 0
