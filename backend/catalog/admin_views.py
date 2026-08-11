"""Admin course-curation endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/admin.py`
(the curation section — sync/analytics/settings live in `sync/admin_views.py`,
feedback moderation in `recommendations/admin_views.py`).
"""

from __future__ import annotations

from decimal import Decimal

from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import IsEditor
from catalog.models import Course
from catalog.serializers import CourseDetailSerializer
from common.pagination import PageNumberPagination

#: Fields an administrator may PATCH. Anything set here is added to
#: `Course.curated_fields` and thereafter protected from being overwritten by
#: synchronisation — see `sync/synchronizer.py`.
EDITABLE_COURSE_FIELDS = {
    "title_fa",
    "summary",
    "difficulty",
    "delivery_mode",
    "duration_hours",
    "sessions_count",
    "price_toman",
    "has_prerequisites",
    "prerequisites",
    "learning_objectives",
    "instructor_name",
    "provides_certificate",
    "admin_hidden",
}


class AdminCourseListView(APIView):
    """Browse every course, including hidden and archived ones.

    `needs_curation=true` restricts to courses whose extraction is
    incomplete — missing price, missing duration, or a difficulty that was
    defaulted rather than evidenced. This is the admin's work queue.
    """

    permission_classes = [IsEditor]
    pagination_class = PageNumberPagination

    def get(self, request):
        qs = Course.objects.prefetch_related("categories", "skills", "media", "schedules")

        needs_curation = request.query_params.get("needs_curation") in ("true", "1", "True")
        if needs_curation:
            from django.db.models import Q

            qs = qs.filter(
                Q(price_toman__isnull=True)
                | Q(duration_hours__isnull=True)
                | Q(difficulty_confidence__lte=0.0)
            )

        qs = qs.order_by("difficulty_confidence", "title_fa")

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = CourseDetailSerializer(page, many=True).data
        return paginator.get_paginated_response(data)


class AdminCourseDetailView(APIView):
    """Edit extracted course metadata.

    Any field an administrator sets is added to `Course.curated_fields`,
    which permanently protects it from being overwritten by future
    synchronisation. That is what makes manual correction worthwhile:
    without it, the next sync would silently revert the staff member's work.
    """

    permission_classes = [IsEditor]

    def patch(self, request, course_id: int):
        try:
            course = Course.objects.prefetch_related(
                "categories", "skills", "media", "schedules"
            ).get(pk=course_id)
        except Course.DoesNotExist as exc:
            raise NotFound("دوره یافت نشد.") from exc

        updates = {
            field: value
            for field, value in request.data.items()
            if field in EDITABLE_COURSE_FIELDS and value is not None
        }
        curated = set(course.curated_fields or [])
        changed_fields = []

        for field, value in updates.items():
            if field == "admin_hidden":
                # A visibility toggle is platform state, not extracted data,
                # so it is not marked curated.
                course.admin_hidden = bool(value)
                continue
            if field == "price_toman":
                course.price_toman = Decimal(int(value))
            else:
                setattr(course, field, value)
            curated.add(field)
            changed_fields.append(field)

        course.curated_fields = sorted(curated)
        course.is_curated = bool(curated)
        # Extraction confidence no longer applies to a human-set difficulty.
        if "difficulty" in updates:
            course.difficulty_confidence = 1.0

        course.save(
            update_fields=list(set(changed_fields) | {"curated_fields", "is_curated", "admin_hidden", "difficulty_confidence"})
        )
        return Response(CourseDetailSerializer(course).data)
