"""Synchronisation bookkeeping.

Two levels of granularity are recorded:

``SyncRun``    one invocation of the synchroniser — what strategy was used, how
               long it took, and the aggregate create/update/delete counts.
``SyncItemLog`` one course within a run, but **only** when something notable
               happened (created, updated, deleted, or failed). Unchanged
               courses are counted on the run and not logged individually, which
               keeps the table small enough to retain for years.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IntPKMixin, TimestampMixin, pg_enum
from app.domain.enums import SyncRunStatus, SyncStrategy, SyncTrigger


class SyncRun(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "sync_runs"
    __table_args__ = (Index("ix_sync_runs_status_started", "status", "started_at"),)

    strategy: Mapped[SyncStrategy] = mapped_column(
        pg_enum(SyncStrategy, "sync_strategy"), nullable=False
    )
    trigger: Mapped[SyncTrigger] = mapped_column(
        pg_enum(SyncTrigger, "sync_trigger"), nullable=False
    )
    status: Mapped[SyncRunStatus] = mapped_column(
        pg_enum(SyncRunStatus, "sync_run_status"),
        nullable=False,
        server_default=SyncRunStatus.RUNNING.value,
    )
    triggered_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    courses_discovered: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    courses_created: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    courses_updated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Skipped because the content hash was unchanged — the metric that proves
    # the "avoid unnecessary requests / work" requirement is being met.
    courses_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    courses_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    courses_failed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    embeddings_generated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    http_requests: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    bytes_downloaded: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    # Non-fatal problems worth an administrator's attention, e.g. price missing
    # for N courses because the Store API is returning HTTP 500 upstream.
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")

    items: Mapped[list["SyncItemLog"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )

    @property
    def is_finished(self) -> bool:
        return self.status is not SyncRunStatus.RUNNING


class SyncItemLog(Base, IntPKMixin, TimestampMixin):
    """Per-course record of a notable synchronisation outcome."""

    __tablename__ = "sync_item_logs"
    __table_args__ = (
        Index("ix_sync_item_logs_run_action", "run_id", "action"),
        Index("ix_sync_item_logs_wp_post_id", "wp_post_id"),
    )

    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sync_runs.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="SET NULL")
    )
    wp_post_id: Mapped[int | None] = mapped_column(Integer)
    url: Mapped[str | None] = mapped_column(Text)
    # "created" | "updated" | "deleted" | "failed" | "restored"
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    # Column-level diff for updates: {"price_toman": {"old": ..., "new": ...}}.
    # Lets an administrator see exactly what the institute changed upstream.
    changed_fields: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    error_message: Mapped[str | None] = mapped_column(Text)
    # Which acquisition path yielded this item, since a single run mixes REST
    # for structure with scraping for price.
    source: Mapped[SyncStrategy | None] = mapped_column(
        pg_enum(SyncStrategy, "sync_strategy", create_type=False)
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    run: Mapped["SyncRun"] = relationship(back_populates="items")


class SystemSetting(Base, IntPKMixin, TimestampMixin):
    """Runtime-editable configuration, overriding environment defaults.

    Used for values the institute's staff legitimately need to change without a
    deploy — synchronisation cadence, ranking weights, feature toggles. Secrets
    stay in the environment and are never stored here.
    """

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )


class CourseViewEvent(Base, IntPKMixin):
    """Lightweight append-only event stream for analytics.

    Deliberately not a full event-sourcing system: it exists so the AI Insights
    reports (trending interests, popular categories, click-through) can be
    computed from facts rather than from mutable counters alone.
    """

    __tablename__ = "course_view_events"
    __table_args__ = (Index("ix_course_view_events_occurred", "occurred_at"),)

    course_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="CASCADE")
    )
    session_id: Mapped[str | None] = mapped_column(String(64))
    # "impression" | "detail_view" | "outbound_click" | "wizard_start" | ...
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
