"""Public course catalogue endpoints.

Ported from the previous FastAPI build's `app/api/v1/routers/courses.py`.
"""

from __future__ import annotations

from django.db.models import Case, ExpressionWrapper, F, FloatField, IntegerField, Min, Q, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from django.core.cache import cache

from catalog.models import Category, Course
from catalog.serializers import CategorySerializer, CourseCardSerializer, CourseDetailSerializer
from common.enums import CourseStatus
from common.pagination import PageNumberPagination
from common.params import int_param
from engine.nlp.persian import normalize
from engine.recommender.curriculum import SKILLS, TRACKS, is_course_product, is_for_minors, skills_taught
from engine.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

SORT_ORDERINGS = {
    "newest": ("-first_seen_at",),
    "price_asc": ("_effective_price",),
    "price_desc": ("-_effective_price",),
    "popular": ("-popularity_score",),
    "discount": ("-_discount_pct",),
    "starting_soon": ("_next_start",),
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

        max_price = int_param(self.request, "max_price", default=None, low=0, high=10**12)
        if max_price is not None:
            # A NULL price must not be silently excluded by a budget filter;
            # an unpriced course is "unknown", not "too expensive".
            qs = qs.filter(Q(price_toman__isnull=True) | Q(_effective_price__lte=max_price))

        sort = params.get("sort", "newest")

        if sort == "discount":
            # Only courses with a genuine, positive discount qualify - a null
            # sale price or one that isn't actually lower must not sort in.
            qs = qs.filter(
                price_toman__isnull=False,
                sale_price_toman__isnull=False,
                price_toman__gt=0,
                sale_price_toman__lt=F("price_toman"),
            ).annotate(
                _discount_pct=ExpressionWrapper(
                    (F("price_toman") - F("sale_price_toman")) * 100.0 / F("price_toman"),
                    output_field=FloatField(),
                )
            )
        elif sort == "starting_soon":
            # `_next_start` collapses each course's schedules to the earliest
            # one still in the future; courses with none drop out entirely.
            today = timezone.localdate()
            qs = qs.annotate(
                _next_start=Min("schedules__start_date", filter=Q(schedules__start_date__gte=today))
            ).filter(_next_start__isnull=False)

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
        limit = int_param(request, "limit", default=8, low=1, high=24)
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


class TrackListView(APIView):
    """Learning tracks the catalogue can actually support, for the homepage.

    Built from the same skill graph the roadmap planner uses
    (`engine/recommender/curriculum.py`) and counted against active courses,
    so a track only appears when the institute offers courses for most of it.
    No course is named here: a visitor's own roadmap does that.
    """

    permission_classes = [AllowAny]
    CACHE_KEY = "catalog.tracks.v1"

    def get(self, request):
        data = cache.get(self.CACHE_KEY)
        if data is None:
            data = _summarise_tracks()
            # An empty catalogue (a fresh install, before the first sync) is
            # cached briefly so the homepage fills in soon after the sync.
            cache.set(self.CACHE_KEY, data, 600 if data else 60)
        return Response(data)


def _summarise_tracks() -> list[dict]:
    titles = list(
        Course.objects.filter(
            status=CourseStatus.ACTIVE, admin_hidden=False, deleted_at__isnull=True
        ).values_list("title_fa", flat=True)
    )
    counts: dict[str, int] = {}
    for title in titles:
        if not is_course_product(title) or is_for_minors(title):
            continue
        for skill in skills_taught(title):
            counts[skill] = counts.get(skill, 0) + 1

    tracks = []
    for track in TRACKS:
        steps = [
            {
                "skill_fa": SKILLS[skill].name_fa,
                "aim_fa": SKILLS[skill].aim_fa,
                "course_count": counts.get(skill, 0),
            }
            for skill in track.targets
        ]
        covered = sum(1 for step in steps if step["course_count"])
        if covered < 2 or covered * 3 < len(steps) * 2:
            continue
        tracks.append(
            {
                "id": track.id,
                "interest": track.interest.value,
                "title_fa": track.title_fa,
                "steps": steps,
                "covered_steps": covered,
                "course_count": sum(step["course_count"] for step in steps),
            }
        )
    tracks.sort(key=lambda t: (t["covered_steps"] == len(t["steps"]), t["course_count"]), reverse=True)
    return tracks
