"""Scheduled background worker.

Runs as its own container (the ``scheduler`` service in docker-compose.yml) rather
than inside the API process, for two reasons:

* A full synchronisation fetches 266 pages under a politeness delay and takes
  minutes. Running it in the API would have it competing with request handling.
* The API can then be scaled to multiple replicas without every replica
  duplicating the cron jobs.

Jobs
----
``sync``               Incremental catalogue synchronisation (default 03:00 daily).
``reindex``            Embed any course whose text changed since the last pass.
``popularity``         Recompute engagement priors used by the ranker.
``prune``              Drop expired refresh tokens and stale analytics events.

The process is single-instance by design: ``max_instances=1`` plus a
``coalesce`` policy means a job that overruns its interval is never started
concurrently with itself, which would race on the same course rows.
"""

from __future__ import annotations

import asyncio
import signal
from datetime import UTC, datetime, timedelta

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine, session_scope
from app.domain.enums import SyncRunStatus, SyncTrigger
from app.models.sync import CourseViewEvent, SyncItemLog, SyncRun
from app.models.user import RefreshToken
from app.services.indexing_service import index_courses
from app.services.recommendation_service import RecommendationService
from app.sync.synchronizer import CourseSynchronizer

logger = structlog.get_logger(__name__)

#: Retention windows. Analytics aggregates are computed over trailing 30-day
#: windows, so a year of raw events is ample and keeps the table bounded.
EVENT_RETENTION_DAYS = 365
SYNC_LOG_RETENTION_DAYS = 180
#: A run still marked RUNNING after this long is the residue of a crashed
#: container, not live work. Left alone it would block every future sync, because
#: the API refuses to start a second concurrent run.
STALE_RUN_TIMEOUT_MINUTES = 120


async def job_sync() -> None:
    """Incremental catalogue synchronisation, followed by an index refresh.

    Indexing runs in the same job rather than on its own schedule so that newly
    created courses are searchable immediately. A course present in the database
    but absent from the vector index is invisible to semantic retrieval.
    """
    logger.info("scheduler.sync.start")
    try:
        async with session_scope() as session:
            report = await CourseSynchronizer(session).run(trigger=SyncTrigger.SCHEDULED)

        logger.info(
            "scheduler.sync.finished",
            status=report.status.value,
            created=report.created,
            updated=report.updated,
            unchanged=report.unchanged,
            deleted=report.deleted,
            failed=report.failed,
        )

        # Only re-embed when something actually changed; embedding is the
        # expensive step and an unchanged catalogue needs none.
        if report.changed > 0:
            async with session_scope() as session:
                embedded = await index_courses(session)
            logger.info("scheduler.sync.reindexed", embedded=embedded)
    except Exception:  # noqa: BLE001 - a failed job must not kill the scheduler
        logger.exception("scheduler.sync.failed")


async def job_reindex() -> None:
    """Embed courses whose text changed but which the sync job did not cover.

    A safety net for two cases: a manual metadata edit through the admin UI, and
    a sync that failed after writing courses but before indexing them.
    """
    try:
        async with session_scope() as session:
            embedded = await index_courses(session)
        if embedded:
            logger.info("scheduler.reindex.finished", embedded=embedded)
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.reindex.failed")


async def job_refresh_popularity() -> None:
    """Recompute popularity priors from accumulated engagement data."""
    try:
        async with session_scope() as session:
            updated = await RecommendationService(session).refresh_popularity_scores()
        logger.info("scheduler.popularity.finished", updated=updated)
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.popularity.failed")


async def job_prune() -> None:
    """Housekeeping: expired tokens, old events, and crashed sync runs."""
    now = datetime.now(UTC)
    try:
        async with session_scope() as session:
            # Revoked or expired refresh tokens have no further use. Keeping them
            # would let the table grow without bound.
            tokens = await session.execute(
                delete(RefreshToken).where(RefreshToken.expires_at < now)
            )

            events = await session.execute(
                delete(CourseViewEvent).where(
                    CourseViewEvent.occurred_at < now - timedelta(days=EVENT_RETENTION_DAYS)
                )
            )

            item_logs = await session.execute(
                delete(SyncItemLog).where(
                    SyncItemLog.created_at < now - timedelta(days=SYNC_LOG_RETENTION_DAYS)
                )
            )

            # Release runs orphaned by a container crash, or the API's
            # concurrency guard would refuse every future sync.
            stale_cutoff = now - timedelta(minutes=STALE_RUN_TIMEOUT_MINUTES)
            stale_runs = (
                await session.scalars(
                    select(SyncRun).where(
                        SyncRun.status == SyncRunStatus.RUNNING,
                        SyncRun.started_at < stale_cutoff,
                    )
                )
            ).all()
            for run in stale_runs:
                run.status = SyncRunStatus.FAILED
                run.finished_at = now
                run.error_message = (
                    "Marked failed by the scheduler: the run exceeded "
                    f"{STALE_RUN_TIMEOUT_MINUTES} minutes and was most likely "
                    "interrupted by a container restart."
                )

        logger.info(
            "scheduler.prune.finished",
            tokens_deleted=tokens.rowcount,
            events_deleted=events.rowcount,
            item_logs_deleted=item_logs.rowcount,
            stale_runs_released=len(stale_runs),
        )
    except Exception:  # noqa: BLE001
        logger.exception("scheduler.prune.failed")


def build_scheduler() -> AsyncIOScheduler:
    """Construct the scheduler with every job registered."""
    scheduler = AsyncIOScheduler(
        timezone="Asia/Tehran",  # The institute's local time.
        job_defaults={
            # Never run a job concurrently with itself.
            "max_instances": 1,
            # If the process was down over several fire times, run once, not N times.
            "coalesce": True,
            # Tolerate a late start (slow startup, clock adjustment) rather than
            # skipping the run entirely.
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


async def main() -> None:
    """Run the scheduler until terminated."""
    configure_logging()
    settings.validate_runtime()

    scheduler = build_scheduler()
    scheduler.start()

    logger.info(
        "scheduler.started",
        jobs=[
            {"id": job.id, "next_run": str(job.next_run_time)}
            for job in scheduler.get_jobs()
        ],
    )

    # Wait on an event rather than sleeping in a loop, so shutdown is immediate.
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    for signal_name in ("SIGTERM", "SIGINT"):
        candidate = getattr(signal, signal_name, None)
        if candidate is None:
            continue
        try:
            loop.add_signal_handler(candidate, stop.set)
        except NotImplementedError:
            # Windows lacks add_signal_handler; the fallback below covers it.
            signal.signal(candidate, lambda *_: stop.set())

    await stop.wait()

    logger.info("scheduler.stopping")
    # wait=True lets an in-flight synchronisation finish rather than leaving a
    # run stuck in RUNNING and a half-written transaction behind.
    scheduler.shutdown(wait=True)
    await dispose_engine()
    logger.info("scheduler.stopped")


if __name__ == "__main__":
    asyncio.run(main())
