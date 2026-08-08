"""ORM to schema conversion.

Centralised so that the "unknown means omit, never zero" rule is applied
identically everywhere a course is serialised.
"""

from __future__ import annotations

from app.api.v1.labels import label
from app.api.v1.schemas import (
    CategoryOut,
    CourseCardOut,
    CourseDetailOut,
    ScheduleOut,
    SkillOut,
)
from app.domain.enums import DeliveryMode
from app.models.course import Course
from app.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES


def _featured_image(course: Course) -> str | None:
    """Featured image URL, falling back to the first gallery entry."""
    for media in course.media:
        if media.kind == "featured":
            return media.url
    return next((m.url for m in course.media), None)


def _primary_category(course: Course) -> CategoryOut | None:
    """Best category to display on a card.

    Prefers a subject-bearing category: the site assigns every course to the
    catch-all «دوره ها», which is useless as a card label.
    """
    subject = [c for c in course.categories if c.name_fa not in NON_SUBJECT_CATEGORY_NAMES]
    chosen = subject[0] if subject else (course.categories[0] if course.categories else None)
    if chosen is None:
        return None
    return CategoryOut(slug=chosen.slug, name_fa=chosen.name_fa, icon=chosen.icon)


def course_to_card(course: Course) -> CourseCardOut:
    """Serialise a course for a list or recommendation card."""
    return CourseCardOut(
        id=course.id,
        slug=course.slug,
        title_fa=course.title_fa,
        summary=course.summary,
        url=course.url,
        image_url=_featured_image(course),
        price_toman=int(course.price_toman) if course.price_toman is not None else None,
        sale_price_toman=(
            int(course.sale_price_toman) if course.sale_price_toman is not None else None
        ),
        is_free=course.is_free,
        duration_hours=course.duration_hours,
        difficulty=course.difficulty,
        difficulty_label_fa=label("difficulty", course.difficulty.value),
        delivery_mode=course.delivery_mode,
        delivery_label_fa=label("delivery_mode", course.delivery_mode.value),
        course_format=course.course_format,
        provides_certificate=course.provides_certificate,
        primary_category=_primary_category(course),
    )


def course_to_detail(course: Course) -> CourseDetailOut:
    """Serialise a course for the detail view."""
    card = course_to_card(course)
    return CourseDetailOut(
        **card.model_dump(),
        description_text=course.description_text,
        learning_objectives=course.learning_objectives or [],
        prerequisites=course.prerequisites or [],
        target_audience=course.target_audience or [],
        has_prerequisites=course.has_prerequisites,
        instructor_name=course.instructor_name,
        certificate_name=course.certificate_name,
        min_age=course.min_age,
        max_age=course.max_age,
        sessions_count=course.sessions_count,
        categories=[
            CategoryOut(slug=c.slug, name_fa=c.name_fa, icon=c.icon)
            for c in course.categories
        ],
        skills=[SkillOut(slug=s.slug, name_fa=s.name_fa) for s in course.skills],
        schedules=[
            ScheduleOut(
                label=s.label,
                start_date=s.start_date,
                start_date_jalali=s.start_date_jalali,
                weekdays=s.weekdays or [],
                start_time=s.start_time,
                end_time=s.end_time,
                is_open_for_registration=s.is_open_for_registration,
            )
            for s in course.schedules
        ],
        gallery=[m.url for m in course.media if m.kind == "gallery"],
        status=course.status,
    )
