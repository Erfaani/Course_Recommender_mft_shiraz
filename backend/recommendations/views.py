"""Recommendation, feedback and event-tracking endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/wizard.py`
(the recommendation-generation parts — questionnaire/session/answer
endpoints live in `questionnaire/views.py`).
"""

from __future__ import annotations

from datetime import datetime, timezone

from django.db import transaction
from django.db.models import F
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Course
from catalog.serializers import CourseCardSerializer
from common.enums import FeedbackKind
from common.session import resolve_session
from recommendations.models import Feedback, RecommendationRun
from recommendations.serializers import (
    EventSerializer,
    FeedbackSerializer,
    RecommendationRequestSerializer,
    serialize_path,
)
from recommendations.services import RecommendationService, describe_interpretation
from sync.models import CourseViewEvent


def _bump(course_id: int | None, column: str | None) -> None:
    """Add one to a course counter, in the database so no update is lost."""
    if course_id and column:
        Course.objects.filter(pk=course_id).update(**{column: F(column) + 1})


def _existing(model, pk):
    """The id if the row exists, else ``None``: a stale id must not cause a 500."""
    return pk if pk and model.objects.filter(pk=pk).exists() else None


class RecommendationsView(APIView):
    """Generate recommendations for a completed (or partial) questionnaire."""

    permission_classes = [AllowAny]
    throttle_scope = "recommend"

    # Not wrapped in a transaction: embedding and scoring take most of the time
    # and would hold a database connection open for nothing. The service opens
    # one around its writes.
    def post(self, request):
        payload = RecommendationRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        session = resolve_session(request)
        if data["session_id"] != session.id:
            # Guard against a client sending someone else's session id in the body.
            raise PermissionDenied("شناسه نشست مطابقت ندارد.")

        service = RecommendationService()
        bundle = service.recommend(
            session,
            top_n=data.get("top_n"),
            include_learning_path=data.get("include_learning_path", True),
        )

        items = []
        for rank, scored in enumerate(bundle.result.items, start=1):
            reasons = RecommendationService.render_reasons(
                [reason.to_dict() for reason in scored.reasons]
            )
            bullets = bundle.explanations.get(scored.course.id, [])
            items.append(
                {
                    "rank": rank,
                    "match_percent": scored.match_percent,
                    "course": CourseCardSerializer(scored.course).data,
                    "reasons": reasons,
                    "explanation_fa": "\n".join(bullets) if bullets else None,
                    "signals": {
                        "semantic": round(scored.semantic_score, 3),
                        "content": round(scored.content_score, 3),
                        "rule": round(scored.rule_score, 3),
                        "popularity": round(scored.popularity_score, 3),
                    },
                    "other_cohorts": [
                        CourseCardSerializer(alt).data
                        for alt in bundle.result.alternates.get(scored.course.id, [])[:3]
                    ],
                }
            )

        return Response(
            {
                "run_id": str(bundle.run.id),
                "items": items,
                "learning_paths": [serialize_path(plan) for plan in bundle.plans],
                "interpretation": describe_interpretation(bundle.profile),
                "profile_completeness": bundle.profile.completeness,
                "used_fallback": bundle.result.used_fallback,
                "filtered_out_count": bundle.result.filtered_out_count,
                "total_candidates": bundle.result.candidate_count,
                "generated_at": bundle.run.created_at,
            }
        )


class FeedbackView(APIView):
    """Record feedback on a recommendation.

    This is the platform's only ground-truth signal, so it also updates the
    course's denormalised counters that feed the popularity component.
    """

    permission_classes = [AllowAny]
    throttle_scope = "write"

    @transaction.atomic
    def post(self, request):
        payload = FeedbackSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        session = resolve_session(request)
        user = request.user if request.user.is_authenticated else None

        Feedback.objects.create(
            session=session,
            user=user,
            run_id=_existing(RecommendationRun, data.get("run_id")),
            course_id=_existing(Course, data.get("course_id")),
            kind=data["kind"],
            rating=data.get("rating"),
            comment=data.get("comment"),
        )

        column = {
            FeedbackKind.RELEVANT: "positive_feedback_count",
            FeedbackKind.ENROLLED: "positive_feedback_count",
            FeedbackKind.NOT_RELEVANT: "negative_feedback_count",
        }.get(data["kind"])
        _bump(data.get("course_id"), column)

        return Response(status=204)


class EventsView(APIView):
    """Record a lightweight engagement event for analytics."""

    permission_classes = [AllowAny]
    throttle_scope = "write"

    @transaction.atomic
    def post(self, request):
        payload = EventSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        session = resolve_session(request)

        CourseViewEvent.objects.create(
            course_id=_existing(Course, data.get("course_id")),
            session_id=str(session.id),
            event_type=data["event_type"][:32],
            occurred_at=datetime.now(timezone.utc),
            context=data.get("context", {}),
        )

        column = {"outbound_click": "click_count", "detail_view": "view_count"}.get(
            data["event_type"]
        )
        _bump(data.get("course_id"), column)

        return Response(status=204)
