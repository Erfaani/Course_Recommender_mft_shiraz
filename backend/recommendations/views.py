"""Recommendation, feedback and event-tracking endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/wizard.py`
(the recommendation-generation parts — questionnaire/session/answer
endpoints live in `questionnaire/views.py`).
"""

from __future__ import annotations

from datetime import datetime, timezone

from django.db import transaction
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Course
from catalog.serializers import CourseCardSerializer
from common.enums import FeedbackKind
from common.session import resolve_session
from recommendations.models import Feedback
from recommendations.serializers import (
    EventSerializer,
    FeedbackSerializer,
    RecommendationRequestSerializer,
)
from recommendations.services import RecommendationService
from sync.models import CourseViewEvent


class RecommendationsView(APIView):
    """Generate recommendations for a completed (or partial) questionnaire."""

    permission_classes = [AllowAny]

    @transaction.atomic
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

        now = datetime.now(timezone.utc)

        if not bundle.result.items:
            # An honest empty state beats padding the list with poor matches.
            session.is_completed = True
            session.completed_at = now
            session.save(update_fields=["is_completed", "completed_at"])
            return Response(
                {
                    "run_id": str(bundle.run.id),
                    "items": [],
                    "learning_path": None,
                    "profile_completeness": bundle.profile.completeness,
                    "used_fallback": bundle.result.used_fallback,
                    "filtered_out_count": bundle.result.filtered_out_count,
                    "total_candidates": bundle.result.candidate_count,
                    "generated_at": bundle.run.created_at or now,
                }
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

        path_out = None
        if bundle.plan is not None:
            path_out = {
                "title_fa": bundle.plan.title_fa,
                "summary_fa": bundle.plan.summary_fa,
                "total_hours": bundle.plan.total_hours,
                "total_cost_toman": (
                    int(bundle.plan.total_cost_toman)
                    if bundle.plan.total_cost_toman is not None
                    else None
                ),
                "estimated_weeks": bundle.plan.estimated_weeks,
                "steps": [
                    {
                        "step_number": step.step_number,
                        "title_fa": step.title_fa,
                        "rationale_fa": step.rationale_fa,
                        "estimated_hours": step.estimated_hours,
                        "is_optional": step.is_optional,
                        "course": CourseCardSerializer(step.course).data if step.course else None,
                    }
                    for step in bundle.plan.steps
                ],
            }

        session.is_completed = True
        session.completed_at = now
        session.save(update_fields=["is_completed", "completed_at"])

        return Response(
            {
                "run_id": str(bundle.run.id),
                "items": items,
                "learning_path": path_out,
                "profile_completeness": bundle.profile.completeness,
                "used_fallback": bundle.result.used_fallback,
                "filtered_out_count": bundle.result.filtered_out_count,
                "total_candidates": bundle.result.candidate_count,
                "generated_at": bundle.run.created_at or now,
            }
        )


class FeedbackView(APIView):
    """Record feedback on a recommendation.

    This is the platform's only ground-truth signal, so it also updates the
    course's denormalised counters that feed the popularity component.
    """

    permission_classes = [AllowAny]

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
            run_id=data.get("run_id"),
            course_id=data.get("course_id"),
            kind=data["kind"],
            rating=data.get("rating"),
            comment=data.get("comment"),
        )

        course_id = data.get("course_id")
        if course_id:
            course = Course.objects.filter(pk=course_id).first()
            if course is not None:
                if data["kind"] in (FeedbackKind.RELEVANT, FeedbackKind.ENROLLED):
                    course.positive_feedback_count += 1
                    course.save(update_fields=["positive_feedback_count"])
                elif data["kind"] == FeedbackKind.NOT_RELEVANT:
                    course.negative_feedback_count += 1
                    course.save(update_fields=["negative_feedback_count"])

        return Response(status=204)


class EventsView(APIView):
    """Record a lightweight engagement event for analytics."""

    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        payload = EventSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        session = resolve_session(request)

        CourseViewEvent.objects.create(
            course_id=data.get("course_id"),
            session_id=str(session.id),
            event_type=data["event_type"][:32],
            occurred_at=datetime.now(timezone.utc),
            context=data.get("context", {}),
        )

        course_id = data.get("course_id")
        event_type = data["event_type"]
        if course_id and event_type in ("outbound_click", "detail_view"):
            course = Course.objects.filter(pk=course_id).first()
            if course is not None:
                if event_type == "outbound_click":
                    course.click_count += 1
                    course.save(update_fields=["click_count"])
                else:
                    course.view_count += 1
                    course.save(update_fields=["view_count"])

        return Response(status=204)
