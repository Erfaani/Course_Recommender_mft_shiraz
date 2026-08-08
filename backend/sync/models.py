"""Synchronisation bookkeeping.

Ported from the previous FastAPI build's `app/models/sync.py`. Two levels of
granularity are recorded:

``SyncRun``     one invocation of the synchroniser — what strategy was used,
                how long it took, and the aggregate create/update/delete counts.
``SyncItemLog`` one course within a run, but **only** when something notable
                happened (created, updated, deleted, or failed). Unchanged
                courses are counted on the run and not logged individually,
                which keeps the table small enough to retain for years.
"""

from __future__ import annotations

from django.db import models

from accounts.models import User
from catalog.models import Course
from common.enums import SyncRunStatus, SyncStrategy, SyncTrigger
from common.models import TimestampedModel


class SyncRun(TimestampedModel):
    strategy = models.CharField(max_length=16, choices=SyncStrategy.choices)
    trigger = models.CharField(max_length=16, choices=SyncTrigger.choices)
    status = models.CharField(
        max_length=16, choices=SyncRunStatus.choices, default=SyncRunStatus.RUNNING
    )
    triggered_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)

    courses_discovered = models.IntegerField(default=0)
    courses_created = models.IntegerField(default=0)
    courses_updated = models.IntegerField(default=0)
    # Skipped because the content hash was unchanged — the metric that proves
    # the "avoid unnecessary requests / work" requirement is being met.
    courses_unchanged = models.IntegerField(default=0)
    courses_deleted = models.IntegerField(default=0)
    courses_failed = models.IntegerField(default=0)
    embeddings_generated = models.IntegerField(default=0)

    http_requests = models.IntegerField(default=0)
    bytes_downloaded = models.BigIntegerField(default=0)
    error_message = models.TextField(null=True, blank=True)
    # Non-fatal problems worth an administrator's attention, e.g. price missing
    # for N courses because the Store API is returning HTTP 500 upstream.
    warnings = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "sync_runs"
        indexes = [models.Index(fields=["status", "started_at"], name="ix_sync_runs_status_started")]

    @property
    def is_finished(self) -> bool:
        return self.status != SyncRunStatus.RUNNING


class SyncItemLog(TimestampedModel):
    """Per-course record of a notable synchronisation outcome."""

    ACTION_CREATED = "created"
    ACTION_UPDATED = "updated"
    ACTION_DELETED = "deleted"
    ACTION_FAILED = "failed"
    ACTION_RESTORED = "restored"

    run = models.ForeignKey(SyncRun, on_delete=models.CASCADE, related_name="items")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL)
    wp_post_id = models.IntegerField(null=True, blank=True)
    url = models.TextField(null=True, blank=True)
    action = models.CharField(max_length=32)
    # Column-level diff for updates: {"price_toman": {"old": ..., "new": ...}}.
    # Lets an administrator see exactly what the institute changed upstream.
    changed_fields = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(null=True, blank=True)
    # Which acquisition path yielded this item, since a single run mixes REST
    # for structure with scraping for price.
    source = models.CharField(max_length=16, choices=SyncStrategy.choices, null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "sync_item_logs"
        indexes = [
            models.Index(fields=["run", "action"], name="ix_sync_item_logs_run_action"),
            models.Index(fields=["wp_post_id"], name="ix_sync_item_logs_wp_post_id"),
        ]


class SystemSetting(TimestampedModel):
    """Runtime-editable configuration, overriding environment defaults.

    Used for values institute staff legitimately need to change without a
    deploy — synchronisation cadence, ranking weights, feature toggles.
    Secrets stay in the environment and are never stored here.
    """

    key = models.CharField(max_length=120, unique=True)
    value = models.JSONField()
    description = models.TextField(null=True, blank=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        db_table = "system_settings"

    def __str__(self) -> str:  # pragma: no cover
        return self.key


class CourseViewEvent(models.Model):
    """Lightweight append-only event stream for analytics.

    Deliberately not a full event-sourcing system: it exists so the AI
    Insights reports (trending interests, popular categories, click-through)
    can be computed from facts rather than mutable counters alone. No
    `updated_at` — events are immutable once written.
    """

    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.CASCADE)
    session_id = models.CharField(max_length=64, null=True, blank=True)
    # "impression" | "detail_view" | "outbound_click" | "wizard_start" | ...
    event_type = models.CharField(max_length=32, db_index=True)
    occurred_at = models.DateTimeField()
    context = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "course_view_events"
        indexes = [models.Index(fields=["occurred_at"], name="ix_course_view_events_occurred")]
