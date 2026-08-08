"""Admin endpoints for feedback moderation, settings and system logs.

Split from ``admin.py`` to keep each router focused: that file owns
synchronisation, curation and analytics; this one owns the review and
configuration surfaces.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, RequireAdmin, RequireEditor
from app.api.v1.schemas import (
    FeedbackItemOut,
    FeedbackReviewIn,
    Page,
    SettingOut,
    SettingUpdateIn,
    SyncItemLogOut,
)
from app.domain.enums import FeedbackKind
from app.models.course import Course
from app.models.recommendation import Feedback
from app.models.sync import SyncItemLog, SystemSetting

router = APIRouter(prefix="/admin", tags=["admin"])


# -------------------------------------------------------------- feedback


@router.get("/feedback", response_model=Page[FeedbackItemOut])
async def list_feedback(
    db: DbSession,
    admin: RequireEditor,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    kind: FeedbackKind | None = None,
    unreviewed_only: Annotated[bool, Query()] = False,
    has_comment: Annotated[bool, Query()] = False,
) -> Page[FeedbackItemOut]:
    """Browse user feedback.

    Args:
        unreviewed_only: The moderation queue — feedback nobody has looked at.
        has_comment: Restrict to feedback carrying free text, which is the only
            kind that needs a human to read it. A bare thumbs-down is a metric,
            not a message.
    """
    stmt = select(Feedback).options(selectinload(Feedback.course))  # type: ignore[arg-type]

    if kind is not None:
        stmt = stmt.where(Feedback.kind == kind)
    if unreviewed_only:
        stmt = stmt.where(Feedback.is_reviewed.is_(False))
    if has_comment:
        stmt = stmt.where(Feedback.comment.is_not(None), Feedback.comment != "")

    total = (await db.scalar(select(func.count()).select_from(stmt.subquery()))) or 0

    rows = (
        await db.scalars(
            stmt.order_by(Feedback.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).unique().all()

    items: list[FeedbackItemOut] = []
    for row in rows:
        course = await db.get(Course, row.course_id) if row.course_id else None
        items.append(
            FeedbackItemOut(
                id=row.id,
                kind=row.kind,
                rating=row.rating,
                comment=row.comment,
                is_reviewed=row.is_reviewed,
                admin_note=row.admin_note,
                created_at=row.created_at,
                course_id=row.course_id,
                course_title_fa=course.title_fa if course else None,
                run_id=row.run_id,
            )
        )

    return Page[FeedbackItemOut](
        items=items, total=total, page=page, page_size=page_size
    )


@router.patch("/feedback/{feedback_id}", response_model=FeedbackItemOut)
async def review_feedback(
    feedback_id: int,
    payload: FeedbackReviewIn,
    db: DbSession,
    admin: RequireEditor,
) -> FeedbackItemOut:
    """Mark feedback reviewed and attach an internal note."""
    row = await db.get(Feedback, feedback_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="بازخورد یافت نشد."
        )

    row.is_reviewed = payload.is_reviewed
    row.reviewed_by_id = admin.id if payload.is_reviewed else None
    if payload.admin_note is not None:
        row.admin_note = payload.admin_note
    await db.flush()

    course = await db.get(Course, row.course_id) if row.course_id else None
    return FeedbackItemOut(
        id=row.id,
        kind=row.kind,
        rating=row.rating,
        comment=row.comment,
        is_reviewed=row.is_reviewed,
        admin_note=row.admin_note,
        created_at=row.created_at,
        course_id=row.course_id,
        course_title_fa=course.title_fa if course else None,
        run_id=row.run_id,
    )


# --------------------------------------------------------------- settings

#: Settings an administrator may change at runtime, with validation bounds.
#:
#: An allow-list rather than free-form key/value writes: without it the endpoint
#: would be an arbitrary-configuration-write primitive, and a typo could disable
#: recommendations silently. Secrets are absent by design — they stay in the
#: environment and are never readable through the API.
EDITABLE_SETTINGS: dict[str, dict[str, object]] = {
    "sync_schedule_cron": {
        "type": "string",
        "description": "زمان‌بندی همگام‌سازی خودکار (قالب cron)",
    },
    "sync_enabled": {"type": "boolean", "description": "فعال بودن همگام‌سازی خودکار"},
    "recommendation_top_n": {
        "type": "integer",
        "min": 1,
        "max": 20,
        "description": "تعداد دوره‌های پیشنهادی",
    },
    "min_confidence_threshold": {
        "type": "number",
        "min": 0.0,
        "max": 1.0,
        "description": "حد آستانه اطمینان برای نمایش یک دوره",
    },
    "weight_semantic": {"type": "number", "min": 0.0, "max": 1.0, "description": "وزن شباهت معنایی"},
    "weight_content": {"type": "number", "min": 0.0, "max": 1.0, "description": "وزن تطابق کلیدواژه"},
    "weight_rule": {"type": "number", "min": 0.0, "max": 1.0, "description": "وزن قواعد"},
    "weight_popularity": {"type": "number", "min": 0.0, "max": 1.0, "description": "وزن محبوبیت"},
}

#: The four ranking weights must always sum to 1.0, so they are validated as a
#: group rather than individually.
WEIGHT_KEYS = ("weight_semantic", "weight_content", "weight_rule", "weight_popularity")


@router.get("/settings", response_model=list[SettingOut])
async def list_settings(db: DbSession, admin: RequireAdmin) -> list[SettingOut]:
    """List editable settings, with the effective value for each.

    A setting absent from the database falls back to the environment default, so
    the response always shows what is actually in force rather than a blank.
    """
    stored = {
        row.key: row
        for row in (await db.scalars(select(SystemSetting))).all()
    }

    from app.core.config import settings as env_settings

    result: list[SettingOut] = []
    for key, spec in EDITABLE_SETTINGS.items():
        row = stored.get(key)
        env_value = getattr(env_settings, key.upper(), None)
        # Enums are not JSON-serialisable; expose their value.
        if hasattr(env_value, "value"):
            env_value = env_value.value

        result.append(
            SettingOut(
                key=key,
                value=row.value.get("value") if row else env_value,
                default_value=env_value,
                is_overridden=row is not None,
                value_type=str(spec["type"]),
                description=str(spec.get("description", "")),
                updated_at=row.updated_at if row else None,
            )
        )
    return result


@router.put("/settings", response_model=list[SettingOut])
async def update_settings(
    payload: list[SettingUpdateIn], db: DbSession, admin: RequireAdmin
) -> list[SettingOut]:
    """Update one or more settings.

    Applied as a batch so that the ranking weights can be validated together —
    changing them one at a time would necessarily pass through invalid
    intermediate states where they no longer sum to 1.0.
    """
    incoming = {item.key: item.value for item in payload}

    unknown = set(incoming) - set(EDITABLE_SETTINGS)
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"تنظیمات ناشناخته: {', '.join(sorted(unknown))}",
        )

    for key, value in incoming.items():
        _validate_setting(key, value)

    # If any weight is being changed, the full set must still sum to 1.0.
    if any(key in incoming for key in WEIGHT_KEYS):
        from app.core.config import settings as env_settings

        stored = {
            row.key: row.value.get("value")
            for row in (await db.scalars(select(SystemSetting))).all()
        }
        total = 0.0
        for key in WEIGHT_KEYS:
            if key in incoming:
                total += float(incoming[key])  # type: ignore[arg-type]
            elif stored.get(key) is not None:
                total += float(stored[key])  # type: ignore[arg-type]
            else:
                total += float(getattr(env_settings, key.upper()))
        if abs(total - 1.0) > 1e-6:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "مجموع وزن‌های موتور پیشنهاد باید دقیقاً ۱ باشد؛ "
                    f"مقدار فعلی: {total:.3f}"
                ),
            )

    for key, value in incoming.items():
        row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if row is None:
            row = SystemSetting(key=key, value={"value": value})
            db.add(row)
        else:
            row.value = {"value": value}
        row.description = str(EDITABLE_SETTINGS[key].get("description", ""))
        row.updated_by_id = admin.id

    await db.flush()
    return await list_settings(db, admin)


def _validate_setting(key: str, value: object) -> None:
    """Validate one setting against its declared type and bounds."""
    spec = EDITABLE_SETTINGS[key]
    expected = spec["type"]

    if expected == "boolean" and not isinstance(value, bool):
        _reject(key, "باید مقدار درست/غلط باشد")
    if expected == "integer":
        # `bool` is a subclass of `int`; accepting it here would let `true` pass
        # as a count.
        if not isinstance(value, int) or isinstance(value, bool):
            _reject(key, "باید عدد صحیح باشد")
    if expected == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            _reject(key, "باید عدد باشد")
    if expected == "string" and not isinstance(value, str):
        _reject(key, "باید متن باشد")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum, maximum = spec.get("min"), spec.get("max")
        if minimum is not None and value < float(minimum):  # type: ignore[arg-type]
            _reject(key, f"نباید کمتر از {minimum} باشد")
        if maximum is not None and value > float(maximum):  # type: ignore[arg-type]
            _reject(key, f"نباید بیشتر از {maximum} باشد")

    # A malformed cron expression would silently stop all synchronisation, so it
    # is parsed here rather than discovered at the next fire time.
    if key == "sync_schedule_cron" and isinstance(value, str):
        try:
            from apscheduler.triggers.cron import CronTrigger

            CronTrigger.from_crontab(value)
        except Exception:  # noqa: BLE001
            _reject(key, "قالب cron معتبر نیست")


def _reject(key: str, reason: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"مقدار «{key}» {reason}.",
    )


# ------------------------------------------------------------- system logs


@router.get("/sync/runs/{run_id}/items", response_model=Page[SyncItemLogOut])
async def list_sync_items(
    run_id: int,
    db: DbSession,
    admin: RequireEditor,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    action: Annotated[str | None, Query(max_length=32)] = None,
) -> Page[SyncItemLogOut]:
    """Per-course outcomes for one synchronisation run.

    Only notable outcomes are recorded — created, updated, deleted, failed — so
    this is the audit trail for what the institute actually changed upstream, not
    a log of every course examined.
    """
    stmt = select(SyncItemLog).where(SyncItemLog.run_id == run_id)
    if action:
        stmt = stmt.where(SyncItemLog.action == action)

    total = (await db.scalar(select(func.count()).select_from(stmt.subquery()))) or 0
    rows = (
        await db.scalars(
            stmt.order_by(SyncItemLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    return Page[SyncItemLogOut](
        items=[
            SyncItemLogOut(
                id=row.id,
                course_id=row.course_id,
                wp_post_id=row.wp_post_id,
                url=row.url,
                action=row.action,
                changed_fields=row.changed_fields,
                error_message=row.error_message,
                source=row.source.value if row.source else None,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
