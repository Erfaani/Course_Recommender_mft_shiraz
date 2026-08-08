"""Scheduled background worker.

Ported from the previous FastAPI build's `app/worker/scheduler.py`. Runs as
its own container (the `scheduler` service in docker-compose.yml) rather
than inside the API process, for two reasons:

* A full synchronisation fetches every course under a politeness delay and
  takes minutes. Running it in the API would have it competing with request
  handling.
* The API can then be scaled to multiple replicas without every replica
  duplicating the cron jobs.

Jobs
----
`sync`         Incremental catalogue synchronisation (default 03:00 daily).
`reindex`      Embed any course whose text changed since the last pass.
`popularity`   Recompute engagement priors used by the ranker.
`prune`        Drop expired refresh tokens and stale analytics events.

Uses `apscheduler`'s `BlockingScheduler` rather than the old
`AsyncIOScheduler`: this project's Django backend is synchronous end to end
(see `config/settings.py`'s WSGI/gunicorn choice), so a blocking scheduler
running plain sync Django ORM job functions is the natural fit — no asyncio
event loop needs to live in this process at all. `sync/wordpress_client.py`
still uses httpx+asyncio internally, but it opens and closes its own event
loop per `CourseSynchronizer.run()` call, isolated from the scheduler.

The process is single-instance by design: `max_instances=1` plus a
`coalesce` policy means a job that overruns its interval is never started
concurrently with itself, which would race on the same course rows.
"""

from __future__ import annotations

import signal
from datetime import datetime, timedelta, timezone

import structlog
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import RefreshToken
from common.enums import SyncRunStatus, SyncTrigger
from sync.models import CourseViewEvent, SyncItemLog, SyncRun

logger = structlog.get_logger(__name__)

#: Retention windows. Analytics aggregates are computed over trailing 30-day
#: windows, so a year of raw events is ample and keeps the table bounded.
EVENT_RETENTION_DAYS = 365
SYNC_LOG_RETENTION_DAYS = 180
#: A run still marked RUNNING after this long is the residue of a crashed
#: container, not live work. Left alone it would block every future sync,
#: because the API refuses to start a second concurrent run.
STALE_RUN_TIMEOUT_MINUTES = 120


def job_sync() -> None:
    """Incremental catalogue synchronisation, followed by an index refresh.

    Indexing runs in the same job rather than on its own schedule so newly
    created courses are searchable immediately. A course present in the
    database but absent from the vector index is invisible to semantic
    retrieval.
    """
    from sync.indexing import index_courses
    from sync.synchronizer import CourseSynchronizer

    logger.info("scheduler.sync.start")
    try:
        report = CourseSynchronizer().run(trigger=SyncTrigger.SCHEDULED)

        logger.info(
            "scheduler.sync.finished",
            status=report.status,
            created=report.created,
            updated=report.updated,
            unchanged=report.unchanged,
            deleted=report.deleted,
            failed=report.failed,
        )

        # Only re-embed when something actually changed; embedding is the
        # expensive step and an unchanged catalogue needs none.
        if report.changed > 0:
            embedded = index_courses()
            logger.info("scheduler.sync.reindexed", embedded=embedded)
    except Exception:  # noqa: BLE001 - a failed job must not kill the scheduler
        logger.exception("scheduler.sync.failed")


def job_reindex() -> None:
    """Embed courses whose text changed but which the sync job did not cover.

    A safety net for two cases: a manual metadata edit through the admin UI,
    and a sync that failed after writing courses but before indexing them.
    """
    from sync.indexing import index_courses

    try:
        embedded = index_courses()
        if embedded:
            logger.info("scheduler.reindex.finished", embedded=embedded)
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.reindex.failed")


def job_refresh_popularity() -> None:
    """Recompute popularity priors from accumulated engagement data."""
    from recommendations.services import RecommendationService

    try:
        updated = RecommendationService().refresh_popularity_scores()
        logger.info("scheduler.popularity.finished", updated=updated)
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.popularity.failed")


def job_prune() -> None:
    """Housekeeping: expired tokens, old events, and crashed sync runs."""
    now = datetime.now(timezone.utc)
    try:
        with transaction.atomic():
            # Revoked or expired refresh tokens have no further use. Keeping
            # them would let the table grow without bound.
            tokens_deleted, _ = RefreshToken.objects.filter(expires_at__lt=now).delete()

            events_deleted, _ = CourseViewEvent.objects.filter(
                occurred_at__lt=now - timedelta(days=EVENT_RETENTION_DAYS)
            ).delete()

            item_logs_deleted, _ = SyncItemLog.objects.filter(
                created_at__lt=now - timedelta(days=SYNC_LOG_RETENTION_DAYS)
            ).delete()

            # Release runs orphaned by a container crash, or the API's
            # concurrency guard would refuse every future sync.
            stale_cutoff = now - timedelta(minutes=STALE_RUN_TIMEOUT_MINUTES)
            stale_runs = list(
                SyncRun.objects.filter(status=SyncRunStatus.RUNNING, started_at__lt=stale_cutoff)
            )
            for run in stale_runs:
                run.status = SyncRunStatus.FAILED
                run.finished_at = now
                run.error_message = (
                    "Marked failed by the scheduler: the run exceeded "
                    f"{STALE_RUN_TIMEOUT_MINUTES} minutes and was most likely "
                    "interrupted by a container restart."
                )
            SyncRun.objects.bulk_update(stale_runs, ["status", "finished_at", "error_message"])

        logger.info(
            "scheduler.prune.finished",
            tokens_deleted=tokens_deleted,
            events_deleted=events_deleted,
            item_logs_deleted=item_logs_deleted,
            stale_runs_released=len(stale_runs),
        )
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.prune.failed")


def build_scheduler() -> BlockingScheduler:
    """Construct the scheduler with every job registered."""
    scheduler = BlockingScheduler(
        timezone="Asia/Tehran",  # The institute's local time.
        job_defaults={
            # Never run a job concurrently with itself.
            "max_instances": 1,
            # If the process was down over several fire times, run once, not N times.
            "coalesce": True,
            # Tolerate a late start (slow startup, clock adjustment) rather
            # than skipping the run entirely.
            "misfire_grace_time": 3600,
        },
    )

    if settings.SYNC_ENABLED:
        scheduler.add_job(
            job_sync,
            CronTrigger.from_crontab(settings.SYNC_SCHEDULE_CRON, timezone="Asia/Tehran"),
            id="sync",
            name="Catalogue synchronisation",
            replace_existing=True,
        )
    else:
        logger.warning("scheduler.sync.disabled", hint="SYNC_ENABLED is false")

    scheduler.add_job(
        job_reindex,
        IntervalTrigger(hours=6),
        id="reindex",
        name="Embedding index refresh",
        replace_existing=True,
    )
    scheduler.add_job(
        job_refresh_popularity,
        CronTrigger(hour=4, minute=30, timezone="Asia/Tehran"),
        id="popularity",
        name="Popularity recomputation",
        replace_existing=True,
    )
    scheduler.add_job(
        job_prune,
        CronTrigger(hour=5, minute=0, timezone="Asia/Tehran"),
        id="prune",
        name="Data retention housekeeping",
        replace_existing=True,
    )
    return scheduler


class Command(BaseCommand):
    help = "Run the scheduled synchronisation/reindex/popularity/prune jobs until terminated."

    def handle(self, *args, **options):
        settings_module = __import__("config.settings", fromlist=["validate_runtime"])
        settings_module.validate_runtime()

        scheduler = build_scheduler()

        def _stop(signum, frame):
            logger.info("scheduler.stopping")
            # wait=True lets an in-flight synchronisation finish rather than
            # leaving a run stuck in RUNNING and a half-written transaction
            # behind.
            scheduler.shutdown(wait=True)

        for signal_name in ("SIGTERM", "SIGINT"):
            candidate = getattr(signal, signal_name, None)
            if candidate is not None:
                signal.signal(candidate, _stop)

        logger.info(
            "scheduler.started",
            jobs=[{"id": job.id, "next_run": str(job.next_run_time)} for job in scheduler.get_jobs()],
        )
        # `start()` blocks until `shutdown()` is called from the signal handler.
        scheduler.start()
        logger.info("scheduler.stopped")
