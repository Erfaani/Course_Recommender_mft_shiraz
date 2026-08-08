"""Public course catalogue endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession
from app.api.v1.schemas import CategoryOut, CourseCardOut, CourseDetailOut, Page
from app.api.v1.serializers import course_to_card, course_to_detail
from app.domain.enums import CourseStatus, DeliveryMode, DifficultyLevel
from app.models.course import Category, Course
from app.nlp.persian import normalize
from app.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

router = APIRouter(tags=["courses"])


def _visible_courses():
    """Base query for courses a public visitor may see."""
    return select(Course).where(
        Course.status == CourseStatus.ACTIVE,
        Course.admin_hidden.is_(False),
        Course.deleted_at.is_(None),
    )


def _with_relations(stmt):
    return stmt.options(
        selectinload(Course.categories),
        selectinload(Course.skills),
        selectinload(Course.media),
        selectinload(Course.schedules),
        selectinload(Course.tags),
    )


@router.get("/courses", response_model=Page[CourseCardOut])
async def list_courses(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=200)] = None,
    category: Annotated[str | None, Query(max_length=255)] = None,
    difficulty: DifficultyLevel | None = None,
    delivery_mode: DeliveryMode | None = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    sort: Annotated[str, Query(pattern="^(newest|price_asc|price_desc|popular)$")] = "newest",
) -> Page[CourseCardOut]:
    """Browse and search the catalogue.

    Search is applied to the normalised title and keywords so that a Persian
    query matches regardless of Arabic/Persian character variants or digit script
    — the reason ``normalize`` is applied to the term rather than passed through.
    """
    stmt = _visible_courses()

    if q:
        needle = f"%{normalize(q, keep_newlines=False)}%"
        stmt = stmt.where(
            or_(
                Course.title_fa.ilike(needle),
                Course.summary.ilike(needle),
                Course.description_text.ilike(needle),
            )
        )
    if category:
        stmt = stmt.join(Course.categories).where(
            or_(Category.slug == category, Category.slug_decoded == category)
        )
    if difficulty:
        stmt = stmt.where(Course.difficulty == difficulty)
    if delivery_mode:
        stmt = stmt.where(Course.delivery_mode == delivery_mode)
    if max_price is not None:
        # A NULL price must not be silently excluded by a budget filter; an
        # unpriced course is "unknown", not "too expensive".
        stmt = stmt.where(
            or_(
                Course.price_toman.is_(None),
                func.coalesce(Course.sale_price_toman, Course.price_toman) <= max_price,
            )
        )

    total = (
        await db.scalar(select(func.count()).select_from(stmt.subquery()))
    ) or 0

    order = {
        "newest": Course.first_seen_at.desc().nullslast(),
        "price_asc": func.coalesce(Course.sale_price_toman, Course.price_toman).asc().nullslast(),
        "price_desc": func.coalesce(Course.sale_price_toman, Course.price_toman).desc().nullslast(),
        "popular": Course.popularity_score.desc(),
    }[sort]

    rows = (
        await db.scalars(
            _with_relations(stmt.order_by(order))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).unique().all()

    return Page[CourseCardOut](
        items=[course_to_card(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/courses/featured", response_model=list[CourseCardOut])
async def featured_courses(
    db: DbSession, limit: Annotated[int, Query(ge=1, le=24)] = 8
) -> list[CourseCardOut]:
    """Courses for the landing page's featured section.

    Ordered by popularity, then by completeness of extracted metadata: a course
    with a real duration and objectives presents far better on a card than one
    where most fields are unknown.
    """
    rows = (
        await db.scalars(
            _with_relations(_visible_courses())
            .order_by(
                Course.popularity_score.desc(),
                Course.provides_certificate.desc().nullslast(),
                Course.duration_hours.desc().nullslast(),
                Course.first_seen_at.desc().nullslast(),
            )
            .limit(limit)
        )
    ).unique().all()
    return [course_to_card(c) for c in rows]


@router.get("/courses/{slug}", response_model=CourseDetailOut)
async def get_course(slug: str, db: DbSession) -> CourseDetailOut:
    """Fetch one course by slug."""
    course = await db.scalar(_with_relations(_visible_courses().where(Course.slug == slug)))
    if course is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="دوره یافت نشد."
        )
    return course_to_detail(course)


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(db: DbSession) -> list[CategoryOut]:
    """Subject-bearing categories with at least one active course.

    Archive buckets and the catch-all «دوره ها» are excluded: they carry no
    subject meaning and would be meaningless choices in the UI.
    """
    rows = (
        await db.scalars(
            select(Category)
            .where(
                Category.is_visible.is_(True),
                Category.is_archive_bucket.is_(False),
                Category.name_fa.notin_(NON_SUBJECT_CATEGORY_NAMES),
            )
            .order_by(Category.upstream_count.desc().nullslast())
        )
    ).all()
    return [CategoryOut(slug=c.slug, name_fa=c.name_fa, icon=c.icon) for c in rows]
