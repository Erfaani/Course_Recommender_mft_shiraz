"""Admin feedback-moderation endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/admin_content.py`
(the feedback section — settings/sync logs live in `sync/admin_views.py`).
"""

from __future__ import annotations

from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import IsEditor
from common.pagination import PageNumberPagination
from recommendations.models import Feedback


def _serialize(row: Feedback) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "rating": row.rating,
        "comment": row.comment,
        "is_reviewed": row.is_reviewed,
        "admin_note": row.admin_note,
        "created_at": row.created_at,
        "course_id": row.course_id,
        # Denormalised so the list needs no per-row lookup client-side.
        "course_title_fa": row.course.title_fa if row.course_id else None,
        "run_id": row.run_id,
    }


class AdminFeedbackListView(APIView):
    """Browse user feedback.

    `unreviewed_only` is the moderation queue; `has_comment` restricts to
    feedback carrying free text, the only kind that needs a human to read
    it — a bare thumbs-down is a metric, not a message.
    """

    permission_classes = [IsEditor]
    pagination_class = PageNumberPagination

    def get(self, request):
        qs = Feedback.objects.select_related("course").order_by("-created_at")

        kind = request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        if request.query_params.get("unreviewed_only") in ("true", "1", "True"):
            qs = qs.filter(is_reviewed=False)
        if request.query_params.get("has_comment") in ("true", "1", "True"):
            qs = qs.exclude(comment__isnull=True).exclude(comment="")

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_serialize(r) for r in page])


class AdminFeedbackDetailView(APIView):
    """Mark feedback reviewed and attach an internal note."""

    permission_classes = [IsEditor]

    def patch(self, request, feedback_id: int):
        try:
            row = Feedback.objects.select_related("course").get(pk=feedback_id)
        except Feedback.DoesNotExist as exc:
            raise NotFound("بازخورد یافت نشد.") from exc

        is_reviewed = request.data.get("is_reviewed", True)
        row.is_reviewed = is_reviewed
        row.reviewed_by = request.user if is_reviewed else None
        admin_note = request.data.get("admin_note")
        if admin_note is not None:
            row.admin_note = admin_note
        row.save(update_fields=["is_reviewed", "reviewed_by", "admin_note"])

        return Response(_serialize(row))
