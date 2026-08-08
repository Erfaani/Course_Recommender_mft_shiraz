"""Public course catalogue endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/courses.py`.
"""

from __future__ import annotations

from django.db.models import Case, IntegerField, Q, Value, When
from django.db.models.functions import Coalesce
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Category, Course
from catalog.serializers import CategorySerializer, CourseCardSerializer, CourseDetailSerializer
from common.enums import CourseStatus
from common.pagination import PageNumberPagination
from engine.nlp.persian import normalize
from engine.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

SORT_ORDERINGS = {
    "newest": ("-first_seen_at",),
    "price_asc": ("_effective_price",),
    "price_desc": ("-_effective_price",),
    "popular": ("-popularity_score",),
}


def _visible_courses():
    """Base queryset for courses a public visitor may see."""
    return (
        Course.objects.filter(
            status=CourseStatus.ACTIVE, admin_hidden=False, deleted_at__isnull=True
        )
        .prefetch_related("categories", "skills", "media", "schedules", "tags")
        .annotate(_effective_price=Coalesce("sale_price_toman", "price_toman"))
    )


class CourseListView(ListAPIView):
    """Browse and search the catalogue.

    Search is applied to the normalised title/summary/description so a
    Persian query matches regardless of Arabic/Persian character variants or
    digit script — the reason `normalize()` is applied to the term.
    """

    permission_classes = [AllowAny]
    serializer_class = CourseCardSerializer
    pagination_class = PageNumberPagination

    def get_queryset(self):
        params = self.request.query_params
        qs = _visible_courses()

        q = params.get("q")
        if q:
            needle = normalize(q, keep_newlines=False)
            qs = qs.filter(
                Q(title_fa__icontains=needle)
                | Q(summary__icontains=needle)
                | Q(description_text__icontains=needle)
            )

        category = params.get("category")
        if category:
            qs = qs.filter(Q(categories__slug=category) | Q(categories__slug_decoded=category))

        difficulty = params.get("difficulty")
        if difficulty:
            qs = qs.filter(difficulty=difficulty)

        delivery_mode = params.get("delivery_mode")
        if delivery_mode:
            qs = qs.filter(delivery_mode=delivery_mode)

        max_price = params.get("max_price")
        if max_price is not None and max_price != "":
            # A NULL price must not be silently excluded by a budget filter;
            # an unpriced course is "unknown", not "too expensive".
            qs = qs.filter(Q(price_toman__isnull=True) | Q(_effective_price__lte=int(max_price)))

        sort = params.get("sort", "newest")
        ordering = SORT_ORDERINGS.get(sort, SORT_ORDERINGS["newest"])
        return qs.order_by(*ordering).distinct()


class FeaturedCoursesView(APIView):
    """Courses for the landing page's featured section.

    Ordered by popularity, then by completeness of extracted metadata: a
    course with a real duration and objectives presents far better on a card
    than one where most fields are unknown.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        limit = min(int(request.query_params.get("limit", 8)), 24)
        qs = (
            _visible_courses()
            .annotate(
                _has_certificate=Case(
                    When(provides_certificate=True, then=Value(1)),
                    default=Value(0),
                    output_field=IntegerField(),
                )
            )
            .order_by(
                "-popularity_score",
                "-_has_certificate",
                "-duration_hours",
                "-first_seen_at",
            )[:limit]
        )
        return Response(CourseCardSerializer(qs, many=True).data)


class CourseDetailView(RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = CourseDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return _visible_courses()

    def get_object(self):
        try:
            return self.get_queryset().get(slug=self.kwargs["slug"])
        except Course.DoesNotExist as exc:
            raise NotFound("دوره یافت نشد.") from exc


class CategoryListView(APIView):
    """Subject-bearing categories with at least one active course.

    Archive buckets and the catch-all «دوره ها» are excluded: they carry no
    subject meaning and would be meaningless choices in the UI.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        qs = (
            Category.objects.filter(is_visible=True, is_archive_bucket=False)
            .exclude(name_fa__in=NON_SUBJECT_CATEGORY_NAMES)
            .order_by("-upstream_count")
        )
        return Response(CategorySerializer(qs, many=True).data)
