"""Admin dashboard endpoints: sync control, curation, analytics, insights."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, RequireAdmin, RequireEditor
from app.api.v1.schemas import (
    AIInsightsOut,
    AnalyticsOverviewOut,
    CourseDetailOut,
    CourseUpdateIn,
    Page,
    SyncRunOut,
    SyncTriggerIn,
)
from app.api.v1.serializers import course_to_detail
from app.db.session import session_scope
from app.domain.enums import SyncRunStatus, SyncTrigger
from app.models.course import Course
from app.models.sync import SyncRun
from app.services.analytics_service import AnalyticsService
from app.services.recommendation_service import RecommendationService
from app.sync.synchronizer import CourseSynchronizer

router = APIRouter(prefix="/admin", tags=["admin"])


# --------------------------------------------------------------------- sync


async def _run_sync(full: bool, triggered_by_id: int) -> None:
    """Background synchronisation task.

    Opens its own session: the request's session is closed as soon as the HTTP
    response is returned, so reusing it here would fail.
    """
    async with session_scope() as session:
        synchronizer = CourseSynchronizer(session)
        await synchronizer.run(
            trigger=SyncTrigger.MANUAL, triggered_by_id=triggered_by_id, full=full
        )


@router.post("/sync", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
async def trigger_sync(
    payload: SyncTriggerIn,
    background: BackgroundTasks,
    db: DbSession,
    admin: RequireAdmin,
) -> dict:
    """Start a synchronisation run.

    Returns 202 immediately: a full sync fetches 266 pages under a politeness
    delay and takes minutes, far longer than an HTTP request should be held open.
    A run already in progress is refused rather than duplicated, since two
    concurrent syncs would race on the same rows.
    """
    running = await db.scalar(
        select(func.count())
        .select_from(SyncRun)
        .where(SyncRun.status == SyncRunStatus.RUNNING)
    )
    if running:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="یک همگام‌سازی در حال اجرا است.",
        )

    background.add_task(_run_sync, payload.full, admin.id)
    return {
        "status": "accepted",
        "message": "همگام‌سازی آغاز شد. وضعیت را از تاریخچه پیگیری کنید.",
        "full": payload.full,
    }


@router.get("/sync/runs", response_model=Page[SyncRunOut])
async def list_sync_runs(
    db: DbSession,
    admin: RequireEditor,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[SyncRunOut]:
    """Synchronisation history, newest first."""
    total = (await db.scalar(select(func.count()).select_from(SyncRun))) or 0
    rows = (
        await db.scalars(
            select(SyncRun)
            .order_by(SyncRun.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return Page[SyncRunOut](
        items=[SyncRunOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/sync/runs/{run_id}", response_model=SyncRunOut)
async def get_sync_run(run_id: int, db: DbSession, admin: RequireEditor) -> SyncRunOut:
    """Detail of one synchronisation run."""
    run = await db.get(SyncRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="یافت نشد.")
    return SyncRunOut.model_validate(run)


# ----------------------------------------------------------------- curation


@router.get("/courses", response_model=Page[CourseDetailOut])
async def list_all_courses(
    db: DbSession,
    admin: RequireEditor,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    needs_curation: Annotated[bool, Query()] = False,
) -> Page[CourseDetailOut]:
    """Browse every course, including hidden and archived ones.

    Args:
        needs_curation: Restrict to courses whose extraction is incomplete —
            missing price, missing duration, or a difficulty that was defaulted
            rather than evidenced. This is the admin's work queue.
    """
    stmt = select(Course)
    if needs_curation:
        stmt = stmt.where(
            (Course.price_toman.is_(None))
            | (Course.duration_hours.is_(None))
            | (Course.difficulty_confidence <= 0.0)
        )

    total = (await db.scalar(select(func.count()).select_from(stmt.subquery()))) or 0
    rows = (
        await db.scalars(
            stmt.options(
                selectinload(Course.categories),
                selectinload(Course.skills),
                selectinload(Course.media),
                selectinload(Course.schedules),
            )
            .order_by(Course.difficulty_confidence.asc(), Course.title_fa)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).unique().all()

    return Page[CourseDetailOut](
        items=[course_to_detail(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.patch("/courses/{course_id}", response_model=CourseDetailOut)
async def update_course(
    course_id: int, payload: CourseUpdateIn, db: DbSession, admin: RequireEditor
) -> CourseDetailOut:
    """Edit extracted course metadata.

    Any field an administrator sets is added to ``Course.curated_fields``, which
    permanently protects it from being overwritten by future synchronisation.
    That is what makes manual correction worthwhile: without it, the next sync
    would silently revert the staff member's work.
    """
    course = await db.get(
        Course,
        course_id,
        options=[
            selectinload(Course.categories),
            selectinload(Course.skills),
            selectinload(Course.media),
            selectinload(Course.schedules),
        ],
    )
    if course is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="دوره یافت نشد.")

    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    curated = set(course.curated_fields or [])

    for field, value in updates.items():
        if field == "admin_hidden":
            # A visibility toggle is platform state, not extracted data, so it is
            # not marked curated.
            course.admin_hidden = bool(value)
            continue
        if field == "price_toman":
            from decimal import Decimal

            course.price_toman = Decimal(int(value))
        else:
            setattr(course, field, value)
        curated.add(field)

    course.curated_fields = sorted(curated)
    course.is_curated = bool(curated)
    # Extraction confidence no longer applies to a human-set difficulty.
    if "difficulty" in updates:
        course.difficulty_confidence = 1.0

    await db.flush()
    return course_to_detail(course)


# ---------------------------------------------------------------- analytics


@router.get("/analytics/overview", response_model=AnalyticsOverviewOut)
async def analytics_overview(db: DbSession, admin: RequireEditor) -> AnalyticsOverviewOut:
    """Headline metrics, including data-quality counters."""
    return await AnalyticsService(db).overview()


@router.get("/analytics/insights", response_model=AIInsightsOut)
async def ai_insights(
    db: DbSession,
    admin: RequireEditor,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> AIInsightsOut:
    """Behavioural insights derived from real questionnaire and feedback data."""
    return await AnalyticsService(db).insights(days=days)


@router.post("/analytics/refresh-popularity", response_model=dict)
async def refresh_popularity(db: DbSession, admin: RequireAdmin) -> dict:
    """Recompute popularity priors from engagement data."""
    updated = await RecommendationService(db).refresh_popularity_scores()
    return {"updated": updated}


@router.post("/reindex", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
async def reindex_embeddings(
    background: BackgroundTasks, admin: RequireAdmin
) -> dict:
    """Rebuild the vector index for every active course.

    Needed after changing ``EMBEDDING_MODEL``: vectors from different models are
    not comparable, so a stale index silently degrades every recommendation.
    """
    from app.services.indexing_service import reindex_all

    background.add_task(reindex_all)
    return {"status": "accepted", "message": "بازسازی نمایه آغاز شد."}
