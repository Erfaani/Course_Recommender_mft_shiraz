"""Analytics and AI-insight aggregation.

Ported from the previous FastAPI build's `app/services/analytics_service.py`.
Every figure here is computed from stored facts — questionnaire answers,
recommendation runs, feedback, events. Nothing is estimated or extrapolated,
so an administrator can act on these numbers.

The most commercially useful output is `unmet_demand`: interests users ask
for that the catalogue serves poorly. It names, in effect, the courses the
institute should consider creating.

One deliberate carry-over of Postgres-specific SQL: `_answer_distribution()`
still unnests the `selected_values` JSONB array with `jsonb_array_elements_text`
via a raw query, exactly as the SQLAlchemy version did — Django's ORM has no
portable equivalent for a LATERAL join, and pulling every answer row into
Python to count in-process would be the actual regression here, not a
simplification.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from django.db import connection
from django.db.models import Count, Q

from common.enums import CourseStatus, FeedbackKind
from common.labels import label
from questionnaire.models import QuestionnaireAnswer


class AnalyticsService:
    def overview(self) -> dict:
        """Compute headline dashboard metrics."""
        from accounts.models import UserSession
        from catalog.models import Course
        from recommendations.models import Feedback, RecommendationRun
        from sync.models import SyncRun

        total_courses = Course.objects.count()
        active = Course.objects.filter(status=CourseStatus.ACTIVE, deleted_at__isnull=True).count()
        archived = Course.objects.filter(status=CourseStatus.ARCHIVED).count()

        # Data-quality counters. Surfaced prominently because the upstream
        # site publishes so little structured data: these numbers tell staff
        # exactly how much curation would improve recommendations.
        missing_price = Course.objects.filter(price_toman__isnull=True, is_free=False).count()
        missing_duration = Course.objects.filter(duration_hours__isnull=True).count()
        needs_curation = (
            Course.objects.filter(status=CourseStatus.ACTIVE)
            .filter(
                _needs_curation_q()
            )
            .count()
        )

        total_sessions = UserSession.objects.count()
        completed = UserSession.objects.filter(is_completed=True).count()
        total_runs = RecommendationRun.objects.count()

        positive = Feedback.objects.filter(
            kind__in=[FeedbackKind.RELEVANT, FeedbackKind.ENROLLED]
        ).count()
        negative = Feedback.objects.filter(kind=FeedbackKind.NOT_RELEVANT).count()

        last_sync = SyncRun.objects.order_by("-started_at").first()

        vector_size = 0
        try:
            from engine.nlp.vector_store import get_vector_store

            vector_size = get_vector_store().count()
        except Exception:  # noqa: BLE001 - analytics must not fail on this
            vector_size = 0

        rated = positive + negative
        return {
            "total_courses": total_courses,
            "active_courses": active,
            "archived_courses": archived,
            "courses_missing_price": missing_price,
            "courses_missing_duration": missing_duration,
            "courses_needing_curation": needs_curation,
            "total_sessions": total_sessions,
            "completed_sessions": completed,
            "completion_rate": round(completed / total_sessions, 4) if total_sessions else 0.0,
            "total_recommendations": total_runs,
            "feedback_positive": positive,
            "feedback_negative": negative,
            # None rather than 0 when nobody has rated anything: a 0% success
            # rate and "no data yet" are entirely different situations.
            "recommendation_success_rate": round(positive / rated, 4) if rated else None,
            "last_sync_at": last_sync.started_at if last_sync else None,
            "last_sync_status": last_sync.status if last_sync else None,
            "vector_index_size": vector_size,
        }

    def insights(self, *, days: int = 30) -> dict:
        """Aggregate behavioural insights over a trailing window."""
        from engine.recommender.profile import (
            QUESTION_BUDGET,
            QUESTION_GOAL,
            QUESTION_INTERESTS,
            QUESTION_LEVEL,
        )

        since = datetime.now(timezone.utc) - timedelta(days=days)

        interests = self._answer_distribution(QUESTION_INTERESTS, "interest", since)
        goals = self._answer_distribution(QUESTION_GOAL, "goal", since)
        budgets = self._answer_distribution(QUESTION_BUDGET, "budget", since)
        levels = self._answer_distribution(QUESTION_LEVEL, "difficulty", since)

        # Trend: compare the recent half of the window against the older half.
        midpoint = datetime.now(timezone.utc) - timedelta(days=days / 2)
        recent = self._answer_distribution(QUESTION_INTERESTS, "interest", midpoint)
        older = self._answer_distribution(QUESTION_INTERESTS, "interest", since, until=midpoint)
        trending = self._compute_trends(recent, older)

        return {
            "most_requested_interests": interests,
            "most_recommended_courses": self._top_recommended(since),
            "popular_goals": goals,
            "popular_categories": self._top_categories(since),
            "trending_interests": trending,
            "budget_distribution": budgets,
            "level_distribution": levels,
            "unmet_demand": self._unmet_demand(interests),
            "drop_off_by_step": self._drop_off(),
        }

    # ------------------------------------------------------------- internals

    def _answer_distribution(
        self,
        question_key: str,
        label_kind: str,
        since: datetime,
        *,
        until: datetime | None = None,
    ) -> list[dict]:
        """Count selections per option for one question.

        Multi-select answers store a JSONB array, so the rows are unnested
        in Postgres rather than aggregated in Python.
        """
        sql = """
            SELECT selected.value, COUNT(*) AS cnt
            FROM questionnaire_answers,
                 LATERAL jsonb_array_elements_text(questionnaire_answers.selected_values) AS selected(value)
            WHERE questionnaire_answers.question_key = %s
              AND questionnaire_answers.created_at >= %s
        """
        params: list = [question_key, since]
        if until is not None:
            sql += " AND questionnaire_answers.created_at < %s"
            params.append(until)
        sql += " GROUP BY selected.value ORDER BY cnt DESC LIMIT 20"

        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()

        total = sum(count for _, count in rows) or 1
        return [
            {
                "value": value,
                "label": label(label_kind, value),
                "count": count,
                "percentage": round(count / total * 100, 1),
            }
            for value, count in rows
        ]

    def _top_recommended(self, since: datetime) -> list[dict]:
        """Courses appearing most often in recommendation results."""
        from catalog.models import Course

        rows = (
            Course.objects.filter(recommendationitem__created_at__gte=since)
            .values("title_fa", "slug")
            .annotate(count=Count("recommendationitem"))
            .order_by("-count")[:10]
        )
        rows = list(rows)
        total = sum(r["count"] for r in rows) or 1
        return [
            {
                "label": r["title_fa"],
                "value": r["slug"],
                "count": r["count"],
                "percentage": round(r["count"] / total * 100, 1),
            }
            for r in rows
        ]

    def _top_categories(self, since: datetime) -> list[dict]:
        """Categories of recommended courses, excluding non-subject buckets."""
        from catalog.models import Category
        from engine.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

        rows = (
            # `courses`, not `course`: Course.categories declares
            # related_name="courses", so that is the reverse accessor from
            # Category. The singular form raised FieldError on every request,
            # which surfaced as "loading analytics failed" in the admin UI.
            Category.objects.filter(courses__recommendationitem__created_at__gte=since)
            .exclude(name_fa__in=NON_SUBJECT_CATEGORY_NAMES)
            .values("name_fa", "slug")
            .annotate(count=Count("courses__recommendationitem"))
            .order_by("-count")[:10]
        )
        rows = list(rows)
        total = sum(r["count"] for r in rows) or 1
        return [
            {
                "label": r["name_fa"],
                "value": r["slug"],
                "count": r["count"],
                "percentage": round(r["count"] / total * 100, 1),
            }
            for r in rows
        ]

    @staticmethod
    def _compute_trends(recent: list[dict], older: list[dict]) -> list[dict]:
        """Rank interests by growth between two equal windows.

        Reports the *change* in count, and only rising interests, so the
        list answers "what is gaining attention" rather than repeating the
        all-time leaders that `most_requested_interests` already shows.
        """
        baseline = {item["value"]: item["count"] for item in older}
        trends: list[dict] = []
        for item in recent:
            delta = item["count"] - baseline.get(item["value"], 0)
            if delta > 0:
                trends.append(
                    {
                        "label": item["label"],
                        "value": item["value"],
                        "count": delta,
                        "percentage": item["percentage"],
                    }
                )
        trends.sort(key=lambda entry: entry["count"], reverse=True)
        return trends[:8]

    def _unmet_demand(self, interests: list[dict]) -> list[dict]:
        """Interests in demand that the catalogue serves with few courses.

        Demand is measured from questionnaire answers; supply from how many
        active courses match that interest's keyword vocabulary. A high
        ratio of the two is a concrete gap in the catalogue.
        """
        from catalog.models import Course
        from common.enums import InterestArea
        from engine.nlp.persian import contains_term, normalize
        from engine.recommender.taxonomy import INTEREST_KEYWORDS

        courses = list(
            Course.objects.filter(status=CourseStatus.ACTIVE, deleted_at__isnull=True)
        )
        haystacks = [
            normalize(f"{c.title_fa} {' '.join(c.keywords or [])}", keep_newlines=False)
            for c in courses
        ]

        gaps: list[dict] = []
        for item in interests:
            try:
                interest = InterestArea(item["value"])
            except ValueError:
                continue
            vocabulary = INTEREST_KEYWORDS.get(interest, ())
            supply = sum(
                1
                for haystack in haystacks
                if any(contains_term(haystack, term) for term in vocabulary)
            )
            # Only flag genuinely under-served interests with real demand.
            if item["count"] >= 3 and supply <= 2:
                gaps.append(
                    {
                        "label": item["label"],
                        "value": item["value"],
                        "count": item["count"],
                        # Repurposed here as "courses available", which the
                        # dashboard renders as a supply column.
                        "percentage": float(supply),
                    }
                )
        gaps.sort(key=lambda entry: entry["count"], reverse=True)
        return gaps[:8]

    def _drop_off(self) -> list[dict]:
        """Where users abandon the wizard, by furthest step reached."""
        from accounts.models import UserSession

        rows = list(
            UserSession.objects.filter(is_completed=False)
            .values("furthest_step")
            .annotate(count=Count("id"))
            .order_by("furthest_step")
        )
        total = sum(r["count"] for r in rows) or 1
        return [
            {
                "label": f"مرحله {r['furthest_step']}",
                "value": str(r["furthest_step"]),
                "count": r["count"],
                "percentage": round(r["count"] / total * 100, 1),
            }
            for r in rows
        ]


def _needs_curation_q():
    return (
        Q(duration_hours__isnull=True)
        | Q(difficulty_confidence__lte=0.0)
        | Q(price_toman__isnull=True)
    )
