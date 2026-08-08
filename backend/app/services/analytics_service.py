"""Analytics and AI-insight aggregation.

Every figure here is computed from stored facts — questionnaire answers,
recommendation runs, feedback, events. Nothing is estimated or extrapolated, so
an administrator can act on these numbers.

The most commercially useful output is ``unmet_demand``: interests users ask for
that the catalogue serves poorly. It names, in effect, the courses the institute
should consider creating.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.labels import label
from app.api.v1.schemas import AIInsightsOut, AnalyticsOverviewOut, NamedCountOut
from app.domain.enums import CourseStatus, FeedbackKind
from app.models.course import Category, Course
from app.models.questionnaire import QuestionnaireAnswer
from app.models.recommendation import Feedback, RecommendationItem, RecommendationRun
from app.models.sync import SyncRun
from app.models.user import UserSession
from app.recommender.profile import (
    QUESTION_BUDGET,
    QUESTION_GOAL,
    QUESTION_INTERESTS,
    QUESTION_LEVEL,
)


class AnalyticsService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def overview(self) -> AnalyticsOverviewOut:
        """Compute headline dashboard metrics."""
        total_courses = await self._count(select(func.count()).select_from(Course))
        active = await self._count(
            select(func.count())
            .select_from(Course)
            .where(Course.status == CourseStatus.ACTIVE, Course.deleted_at.is_(None))
        )
        archived = await self._count(
            select(func.count())
            .select_from(Course)
            .where(Course.status == CourseStatus.ARCHIVED)
        )
        # Data-quality counters. Surfaced prominently because the upstream site
        # publishes so little structured data: these numbers tell staff exactly
        # how much curation would improve recommendations.
        missing_price = await self._count(
            select(func.count())
            .select_from(Course)
            .where(Course.price_toman.is_(None), Course.is_free.is_(False))
        )
        missing_duration = await self._count(
            select(func.count()).select_from(Course).where(Course.duration_hours.is_(None))
        )
        needs_curation = await self._count(
            select(func.count())
            .select_from(Course)
            .where(
                Course.status == CourseStatus.ACTIVE,
                (Course.duration_hours.is_(None))
                | (Course.difficulty_confidence <= 0.0)
                | (Course.price_toman.is_(None)),
            )
        )

        total_sessions = await self._count(select(func.count()).select_from(UserSession))
        completed = await self._count(
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.is_completed.is_(True))
        )
        total_runs = await self._count(
            select(func.count()).select_from(RecommendationRun)
        )

        positive = await self._count(
            select(func.count())
            .select_from(Feedback)
            .where(Feedback.kind.in_([FeedbackKind.RELEVANT, FeedbackKind.ENROLLED]))
        )
        negative = await self._count(
            select(func.count())
            .select_from(Feedback)
            .where(Feedback.kind == FeedbackKind.NOT_RELEVANT)
        )

        last_sync = await self._session.scalar(
            select(SyncRun).order_by(SyncRun.started_at.desc()).limit(1)
        )

        vector_size = 0
        try:
            from app.nlp.vector_store import get_vector_store

            vector_size = get_vector_store().count()
        except Exception:  # noqa: BLE001 - analytics must not fail on this
            vector_size = 0

        rated = positive + negative
        return AnalyticsOverviewOut(
            total_courses=total_courses,
            active_courses=active,
            archived_courses=archived,
            courses_missing_price=missing_price,
            courses_missing_duration=missing_duration,
            courses_needing_curation=needs_curation,
            total_sessions=total_sessions,
            completed_sessions=completed,
            completion_rate=round(completed / total_sessions, 4) if total_sessions else 0.0,
            total_recommendations=total_runs,
            feedback_positive=positive,
            feedback_negative=negative,
            # None rather than 0 when nobody has rated anything: a 0% success
            # rate and "no data yet" are entirely different situations.
            recommendation_success_rate=round(positive / rated, 4) if rated else None,
            last_sync_at=last_sync.started_at if last_sync else None,
            last_sync_status=last_sync.status.value if last_sync else None,
            vector_index_size=vector_size,
        )

    async def insights(self, *, days: int = 30) -> AIInsightsOut:
        """Aggregate behavioural insights over a trailing window."""
        since = datetime.now(UTC) - timedelta(days=days)

        interests = await self._answer_distribution(QUESTION_INTERESTS, "interest", since)
        goals = await self._answer_distribution(QUESTION_GOAL, "goal", since)
        budgets = await self._answer_distribution(QUESTION_BUDGET, "budget", since)
        levels = await self._answer_distribution(QUESTION_LEVEL, "difficulty", since)

        # Trend: compare the recent half of the window against the older half.
        midpoint = datetime.now(UTC) - timedelta(days=days / 2)
        recent = await self._answer_distribution(QUESTION_INTERESTS, "interest", midpoint)
        older = await self._answer_distribution(
            QUESTION_INTERESTS, "interest", since, until=midpoint
        )
        trending = self._compute_trends(recent, older)

        return AIInsightsOut(
            most_requested_interests=interests,
            most_recommended_courses=await self._top_recommended(since),
            popular_goals=goals,
            popular_categories=await self._top_categories(since),
            trending_interests=trending,
            budget_distribution=budgets,
            level_distribution=levels,
            unmet_demand=await self._unmet_demand(interests),
            drop_off_by_step=await self._drop_off(),
        )

    # ------------------------------------------------------------- internals

    async def _count(self, stmt) -> int:
        return (await self._session.scalar(stmt)) or 0

    async def _answer_distribution(
        self,
        question_key: str,
        label_kind: str,
        since: datetime,
        *,
        until: datetime | None = None,
    ) -> list[NamedCountOut]:
        """Count selections per option for one question.

        Multi-select answers store a JSONB array, so the rows are unnested in
        Postgres rather than aggregated in Python — the alternative would pull
        every answer row into the API process.
        """
        # Multi-select answers are JSONB arrays. `jsonb_array_elements_text` is
        # joined LATERAL so each element becomes a row, keeping the aggregation in
        # Postgres instead of pulling every answer row into the API process.
        # The join predicate must be SQL `true()`, not a Python boolean.
        element = (
            func.jsonb_array_elements_text(QuestionnaireAnswer.selected_values)
            .table_valued("value")
            .lateral("selected")
        )

        stmt = (
            select(element.c.value, func.count().label("count"))
            .select_from(QuestionnaireAnswer)
            .join(element, true())
            .where(
                QuestionnaireAnswer.question_key == question_key,
                QuestionnaireAnswer.created_at >= since,
            )
            .group_by(element.c.value)
            .order_by(func.count().desc())
            .limit(20)
        )
        if until is not None:
            stmt = stmt.where(QuestionnaireAnswer.created_at < until)

        rows = (await self._session.execute(stmt)).all()
        total = sum(row.count for row in rows) or 1
        return [
            NamedCountOut(
                value=row.value,
                label=label(label_kind, row.value),
                count=row.count,
                percentage=round(row.count / total * 100, 1),
            )
            for row in rows
        ]

    async def _top_recommended(self, since: datetime) -> list[NamedCountOut]:
        """Courses appearing most often in recommendation results."""
        stmt = (
            select(
                Course.title_fa,
                Course.slug,
                func.count(RecommendationItem.id).label("count"),
            )
            .join(RecommendationItem, RecommendationItem.course_id == Course.id)
            .where(RecommendationItem.created_at >= since)
            .group_by(Course.id, Course.title_fa, Course.slug)
            .order_by(func.count(RecommendationItem.id).desc())
            .limit(10)
        )
        rows = (await self._session.execute(stmt)).all()
        total = sum(r.count for r in rows) or 1
        return [
            NamedCountOut(
                label=r.title_fa,
                value=r.slug,
                count=r.count,
                percentage=round(r.count / total * 100, 1),
            )
            for r in rows
        ]

    async def _top_categories(self, since: datetime) -> list[NamedCountOut]:
        """Categories of recommended courses, excluding non-subject buckets."""
        from app.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

        stmt = (
            select(Category.name_fa, Category.slug, func.count().label("count"))
            .select_from(RecommendationItem)
            .join(Course, Course.id == RecommendationItem.course_id)
            .join(Course.categories)
            .where(
                RecommendationItem.created_at >= since,
                Category.name_fa.notin_(NON_SUBJECT_CATEGORY_NAMES),
            )
            .group_by(Category.id, Category.name_fa, Category.slug)
            .order_by(func.count().desc())
            .limit(10)
        )
        rows = (await self._session.execute(stmt)).all()
        total = sum(r.count for r in rows) or 1
        return [
            NamedCountOut(
                label=r.name_fa,
                value=r.slug,
                count=r.count,
                percentage=round(r.count / total * 100, 1),
            )
            for r in rows
        ]

    @staticmethod
    def _compute_trends(
        recent: list[NamedCountOut], older: list[NamedCountOut]
    ) -> list[NamedCountOut]:
        """Rank interests by growth between two equal windows.

        Reports the *change* in count, and only rising interests, so the list
        answers "what is gaining attention" rather than repeating the all-time
        leaders that ``most_requested_interests`` already shows.
        """
        baseline = {item.value: item.count for item in older}
        trends: list[NamedCountOut] = []
        for item in recent:
            delta = item.count - baseline.get(item.value, 0)
            if delta > 0:
                trends.append(
                    NamedCountOut(
                        label=item.label,
                        value=item.value,
                        count=delta,
                        percentage=item.percentage,
                    )
                )
        trends.sort(key=lambda entry: entry.count, reverse=True)
        return trends[:8]

    async def _unmet_demand(
        self, interests: list[NamedCountOut]
    ) -> list[NamedCountOut]:
        """Interests in demand that the catalogue serves with few courses.

        Demand is measured from questionnaire answers; supply from how many active
        courses match that interest's keyword vocabulary. A high ratio of the two
        is a concrete gap in the catalogue.
        """
        from app.domain.enums import InterestArea
        from app.nlp.persian import contains_term, normalize
        from app.recommender.taxonomy import INTEREST_KEYWORDS

        courses = list(
            (
                await self._session.scalars(
                    select(Course).where(
                        Course.status == CourseStatus.ACTIVE,
                        Course.deleted_at.is_(None),
                    )
                )
            ).all()
        )
        haystacks = [
            normalize(f"{c.title_fa} {' '.join(c.keywords or [])}", keep_newlines=False)
            for c in courses
        ]

        gaps: list[NamedCountOut] = []
        for item in interests:
            try:
                interest = InterestArea(item.value)
            except ValueError:
                continue
            vocabulary = INTEREST_KEYWORDS.get(interest, ())
            supply = sum(
                1
                for haystack in haystacks
                if any(contains_term(haystack, term) for term in vocabulary)
            )
            # Only flag genuinely under-served interests with real demand.
            if item.count >= 3 and supply <= 2:
                gaps.append(
                    NamedCountOut(
                        label=item.label,
                        value=item.value,
                        count=item.count,
                        # Repurposed here as "courses available", which the
                        # dashboard renders as a supply column.
                        percentage=float(supply),
                    )
                )
        gaps.sort(key=lambda entry: entry.count, reverse=True)
        return gaps[:8]

    async def _drop_off(self) -> list[NamedCountOut]:
        """Where users abandon the wizard, by furthest step reached."""
        stmt = (
            select(UserSession.furthest_step, func.count().label("count"))
            .where(UserSession.is_completed.is_(False))
            .group_by(UserSession.furthest_step)
            .order_by(UserSession.furthest_step)
        )
        rows = (await self._session.execute(stmt)).all()
        total = sum(r.count for r in rows) or 1
        return [
            NamedCountOut(
                label=f"مرحله {r.furthest_step}",
                value=str(r.furthest_step),
                count=r.count,
                percentage=round(r.count / total * 100, 1),
            )
            for r in rows
        ]
