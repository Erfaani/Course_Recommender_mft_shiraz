"""Admin endpoints: synchronisation control, analytics, and runtime settings.

Ported from the previous FastAPI build's `app/api/v1/routers/admin.py`
(sync/analytics/reindex) and the settings section of
`app/api/v1/routers/admin_content.py`. Course curation lives in
`catalog/admin_views.py`; feedback moderation in
`recommendations/admin_views.py`.

Background execution: the old FastAPI build used `BackgroundTasks`, which
runs after the HTTP response is sent but still inside the same async event
loop. Django has no equivalent primitive for a plain WSGI app, so a
synchronisation or reindex run is kicked off on a plain daemon thread
instead — same effect (202 returned immediately, work continues in-process),
without pulling in Celery/a broker for what is, in production, mostly
handled by the scheduled `run_scheduler` management command anyway; this
endpoint is for an admin's manual "sync now" click.
"""

from __future__ import annotations

import threading

from django.db import close_old_connections
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import IsAdmin, IsEditor
from common.enums import SyncRunStatus, SyncTrigger
from common.pagination import PageNumberPagination
from common.params import int_param
from recommendations.services import RecommendationService
from sync.analytics import AnalyticsService
from sync.models import SyncItemLog, SyncRun, SystemSetting

# --------------------------------------------------------------------- sync


def _run_sync(*, full: bool, triggered_by_id: int) -> None:
    """Background synchronisation task, run on its own thread/connection."""
    from sync.synchronizer import CourseSynchronizer

    try:
        CourseSynchronizer().run(
            trigger=SyncTrigger.MANUAL, triggered_by_id=triggered_by_id, full=full
        )
    finally:
        close_old_connections()


class TriggerSyncView(APIView):
    """Start a synchronisation run.

    Returns 202 immediately: a full sync fetches every course under a
    politeness delay and takes minutes, far longer than an HTTP request
    should be held open. A run already in progress is refused rather than
    duplicated, since two concurrent syncs would race on the same rows.
    """

    permission_classes = [IsAdmin]

    def post(self, request):
        if SyncRun.objects.filter(status=SyncRunStatus.RUNNING).exists():
            return Response({"detail": "یک همگام‌سازی در حال اجرا است."}, status=409)

        full = bool(request.data.get("full", False))
        thread = threading.Thread(
            target=_run_sync, kwargs={"full": full, "triggered_by_id": request.user.id}, daemon=True
        )
        thread.start()

        return Response(
            {
                "status": "accepted",
                "message": "همگام‌سازی آغاز شد. وضعیت را از تاریخچه پیگیری کنید.",
                "full": full,
            },
            status=202,
        )


def _serialize_run(run: SyncRun) -> dict:
    return {
        "id": run.id,
        "strategy": run.strategy,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duration_ms": run.duration_ms,
        "courses_discovered": run.courses_discovered,
        "courses_created": run.courses_created,
        "courses_updated": run.courses_updated,
        "courses_unchanged": run.courses_unchanged,
        "courses_deleted": run.courses_deleted,
        "courses_failed": run.courses_failed,
        "http_requests": run.http_requests,
        "warnings": run.warnings,
    }


class SyncRunListView(APIView):
    """Synchronisation history, newest first."""

    permission_classes = [IsEditor]
    pagination_class = PageNumberPagination

    def get(self, request):
        qs = SyncRun.objects.order_by("-started_at")
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_serialize_run(r) for r in page])


class SyncRunDetailView(APIView):
    """Detail of one synchronisation run."""

    permission_classes = [IsEditor]

    def get(self, request, run_id: int):
        try:
            run = SyncRun.objects.get(pk=run_id)
        except SyncRun.DoesNotExist as exc:
            raise NotFound("یافت نشد.") from exc
        return Response(_serialize_run(run))


class SyncRunItemsView(APIView):
    """Per-course outcomes for one synchronisation run.

    Only notable outcomes are recorded — created, updated, deleted, failed —
    so this is the audit trail for what the institute actually changed
    upstream, not a log of every course examined.
    """

    permission_classes = [IsEditor]
    pagination_class = PageNumberPagination

    def get(self, request, run_id: int):
        qs = SyncItemLog.objects.filter(run_id=run_id).order_by("-id")
        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = [
            {
                "id": row.id,
                "course_id": row.course_id,
                "wp_post_id": row.wp_post_id,
                "url": row.url,
                "action": row.action,
                "changed_fields": row.changed_fields,
                "error_message": row.error_message,
                "source": row.source,
                "created_at": row.created_at,
            }
            for row in page
        ]
        return paginator.get_paginated_response(data)


# ---------------------------------------------------------------- analytics


class AnalyticsOverviewView(APIView):
    """Headline metrics, including data-quality counters."""

    permission_classes = [IsEditor]

    def get(self, request):
        return Response(AnalyticsService().overview())


class AIInsightsView(APIView):
    """Behavioural insights derived from real questionnaire and feedback data."""

    permission_classes = [IsEditor]

    def get(self, request):
        days = int_param(request, "days", default=30, low=1, high=365)
        return Response(AnalyticsService().insights(days=days))


class RefreshPopularityView(APIView):
    """Recompute popularity priors from engagement data."""

    permission_classes = [IsAdmin]

    def post(self, request):
        updated = RecommendationService().refresh_popularity_scores()
        return Response({"updated": updated})


class ReindexView(APIView):
    """Rebuild the vector index for every active course.

    Needed after changing `EMBEDDING_MODEL`: vectors from different models
    are not comparable, so a stale index silently degrades every
    recommendation.
    """

    permission_classes = [IsAdmin]

    def post(self, request):
        from sync.indexing import reindex_all

        def _run():
            try:
                reindex_all()
            finally:
                close_old_connections()

        threading.Thread(target=_run, daemon=True).start()
        return Response({"status": "accepted", "message": "بازسازی نمایه آغاز شد."}, status=202)


# ----------------------------------------------------------------- settings

#: Settings an administrator may change at runtime, with validation bounds.
#:
#: An allow-list rather than free-form key/value writes: without it the
#: endpoint would be an arbitrary-configuration-write primitive, and a typo
#: could disable recommendations silently. Secrets are absent by design —
#: they stay in the environment and are never readable through the API.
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

#: The four ranking weights must always sum to 1.0, so they are validated as
#: a group rather than individually.
WEIGHT_KEYS = ("weight_semantic", "weight_content", "weight_rule", "weight_popularity")


def _list_settings() -> list[dict]:
    from django.conf import settings as env_settings

    stored = {row.key: row for row in SystemSetting.objects.all()}

    result: list[dict] = []
    for key, spec in EDITABLE_SETTINGS.items():
        row = stored.get(key)
        env_value = getattr(env_settings, key.upper(), None)
        result.append(
            {
                "key": key,
                "value": row.value.get("value") if row else env_value,
                "default_value": env_value,
                "is_overridden": row is not None,
                "value_type": str(spec["type"]),
                "description": str(spec.get("description", "")),
                "updated_at": row.updated_at if row else None,
            }
        )
    return result


class SettingsView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        """List editable settings, with the effective value for each.

        A setting absent from the database falls back to the environment
        default, so the response always shows what is actually in force
        rather than a blank.
        """
        return Response(_list_settings())

    def put(self, request):
        """Update one or more settings.

        Applied as a batch so the ranking weights can be validated together
        — changing them one at a time would necessarily pass through invalid
        intermediate states where they no longer sum to 1.0.
        """
        from django.conf import settings as env_settings

        payload = request.data if isinstance(request.data, list) else [request.data]
        incoming = {item["key"]: item["value"] for item in payload}

        unknown = set(incoming) - set(EDITABLE_SETTINGS)
        if unknown:
            raise ValidationError(f"تنظیمات ناشناخته: {', '.join(sorted(unknown))}")

        for key, value in incoming.items():
            _validate_setting(key, value)

        # If any weight is being changed, the full set must still sum to 1.0.
        if any(key in incoming for key in WEIGHT_KEYS):
            stored = {
                row.key: row.value.get("value")
                for row in SystemSetting.objects.filter(key__in=WEIGHT_KEYS)
            }
            total = 0.0
            for key in WEIGHT_KEYS:
                if key in incoming:
                    total += float(incoming[key])
                elif stored.get(key) is not None:
                    total += float(stored[key])
                else:
                    total += float(getattr(env_settings, key.upper()))
            if abs(total - 1.0) > 1e-6:
                raise ValidationError(
                    f"مجموع وزن‌های موتور پیشنهاد باید دقیقاً ۱ باشد؛ مقدار فعلی: {total:.3f}"
                )

        for key, value in incoming.items():
            row, _ = SystemSetting.objects.get_or_create(key=key, defaults={"value": {"value": value}})
            row.value = {"value": value}
            row.description = str(EDITABLE_SETTINGS[key].get("description", ""))
            row.updated_by = request.user
            row.save(update_fields=["value", "description", "updated_by"])

        return Response(_list_settings())


def _validate_setting(key: str, value: object) -> None:
    """Validate one setting against its declared type and bounds."""
    spec = EDITABLE_SETTINGS[key]
    expected = spec["type"]

    if expected == "boolean" and not isinstance(value, bool):
        _reject(key, "باید مقدار درست/غلط باشد")
    if expected == "integer":
        # `bool` is a subclass of `int`; accepting it here would let `true`
        # pass as a count.
        if not isinstance(value, int) or isinstance(value, bool):
            _reject(key, "باید عدد صحیح باشد")
    if expected == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            _reject(key, "باید عدد باشد")
    if expected == "string" and not isinstance(value, str):
        _reject(key, "باید متن باشد")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum, maximum = spec.get("min"), spec.get("max")
        if minimum is not None and value < float(minimum):
            _reject(key, f"نباید کمتر از {minimum} باشد")
        if maximum is not None and value > float(maximum):
            _reject(key, f"نباید بیشتر از {maximum} باشد")

    # A malformed cron expression would silently stop all synchronisation, so
    # it is parsed here rather than discovered at the next fire time.
    if key == "sync_schedule_cron" and isinstance(value, str):
        try:
            from apscheduler.triggers.cron import CronTrigger

            CronTrigger.from_crontab(value)
        except Exception:  # noqa: BLE001
            _reject(key, "قالب cron معتبر نیست")


def _reject(key: str, reason: str) -> None:
    raise ValidationError(f"مقدار «{key}» {reason}.")
