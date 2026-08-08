"""Course/category wire contracts.

Ported from the previous FastAPI build's `app/api/v1/schemas.py` (course
section) and `app/api/v1/serializers.py`. Centralised here so the "unknown
means omit, never zero" price rule and the primary-category selection logic
are applied identically everywhere a course is serialised — including from
`recommendations/serializers.py`, which reuses `CourseCardSerializer`.
"""

from __future__ import annotations

from rest_framework import serializers

from common.labels import label
from engine.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES


class CategorySerializer(serializers.Serializer):
    slug = serializers.CharField()
    name_fa = serializers.CharField()
    icon = serializers.CharField(allow_null=True)


class SkillSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name_fa = serializers.CharField()


class ScheduleSerializer(serializers.Serializer):
    label = serializers.CharField(allow_null=True)
    start_date = serializers.DateField(allow_null=True)
    start_date_jalali = serializers.CharField(allow_null=True)
    weekdays = serializers.ListField(child=serializers.IntegerField())
    start_time = serializers.CharField(allow_null=True)
    end_time = serializers.CharField(allow_null=True)
    is_open_for_registration = serializers.BooleanField()


def _featured_image(course) -> str | None:
    """Featured image URL, falling back to the first gallery entry."""
    media = list(course.media.all())
    for m in media:
        if m.kind == "featured":
            return m.url
    return media[0].url if media else None


def _primary_category(course) -> dict | None:
    """Best category to display on a card.

    Prefers a subject-bearing category: the site assigns every course to the
    catch-all «دوره ها», which is useless as a card label.
    """
    categories = list(course.categories.all())
    subject = [c for c in categories if c.name_fa not in NON_SUBJECT_CATEGORY_NAMES]
    chosen = subject[0] if subject else (categories[0] if categories else None)
    if chosen is None:
        return None
    return {"slug": chosen.slug, "name_fa": chosen.name_fa, "icon": chosen.icon}


class CourseCardSerializer(serializers.Serializer):
    """Serialises a course for a list or recommendation card."""

    id = serializers.IntegerField()
    slug = serializers.CharField()
    title_fa = serializers.CharField()
    summary = serializers.CharField(allow_null=True)
    url = serializers.CharField()
    image_url = serializers.SerializerMethodField()
    price_toman = serializers.SerializerMethodField()
    sale_price_toman = serializers.SerializerMethodField()
    is_free = serializers.BooleanField()
    duration_hours = serializers.FloatField(allow_null=True)
    difficulty = serializers.CharField()
    difficulty_label_fa = serializers.SerializerMethodField()
    delivery_mode = serializers.CharField()
    delivery_label_fa = serializers.SerializerMethodField()
    course_format = serializers.CharField()
    provides_certificate = serializers.BooleanField(allow_null=True)
    primary_category = serializers.SerializerMethodField()

    def get_image_url(self, course) -> str | None:
        return _featured_image(course)

    def get_price_toman(self, course) -> int | None:
        return int(course.price_toman) if course.price_toman is not None else None

    def get_sale_price_toman(self, course) -> int | None:
        return int(course.sale_price_toman) if course.sale_price_toman is not None else None

    def get_difficulty_label_fa(self, course) -> str:
        return label("difficulty", course.difficulty)

    def get_delivery_label_fa(self, course) -> str:
        return label("delivery_mode", course.delivery_mode)

    def get_primary_category(self, course) -> dict | None:
        return _primary_category(course)


class CourseDetailSerializer(CourseCardSerializer):
    description_text = serializers.CharField(allow_null=True)
    learning_objectives = serializers.ListField(child=serializers.CharField())
    prerequisites = serializers.ListField(child=serializers.CharField())
    target_audience = serializers.ListField(child=serializers.CharField())
    has_prerequisites = serializers.BooleanField(allow_null=True)
    instructor_name = serializers.CharField(allow_null=True)
    certificate_name = serializers.CharField(allow_null=True)
    min_age = serializers.IntegerField(allow_null=True)
    max_age = serializers.IntegerField(allow_null=True)
    sessions_count = serializers.IntegerField(allow_null=True)
    categories = serializers.SerializerMethodField()
    skills = serializers.SerializerMethodField()
    schedules = serializers.SerializerMethodField()
    gallery = serializers.SerializerMethodField()
    status = serializers.CharField()

    def get_categories(self, course):
        return [
            {"slug": c.slug, "name_fa": c.name_fa, "icon": c.icon}
            for c in course.categories.all()
        ]

    def get_skills(self, course):
        return [{"slug": s.slug, "name_fa": s.name_fa} for s in course.skills.all()]

    def get_schedules(self, course):
        return ScheduleSerializer(course.schedules.all(), many=True).data

    def get_gallery(self, course):
        return [m.url for m in course.media.all() if m.kind == "gallery"]
