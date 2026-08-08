"""Course synchronisation orchestrator.

Implements the create/update/delete detection the brief requires, with the
"avoid unnecessary requests" constraint taken seriously — this runs against a
live institute site.

Work avoidance, in layers:

1. **Conditional page fetches.** Stored ``ETag`` / ``Last-Modified`` validators
   turn an unchanged page into a 304 with no body.
2. **Content hashing.** A course whose normalised, enriched content hash is
   unchanged skips the database write *and* the embedding regeneration, which is
   the expensive part.
3. **Modified-since querying.** Incremental runs ask ``wp/v2`` only for products
   changed since the last successful sync. A full ID sweep still runs, because
   deletions are invisible to a ``modified_after`` query.

Curated fields are never overwritten: when staff correct a course's difficulty or
supply a missing duration, ``Course.curated_fields`` records which columns are
human-owned and the writer leaves them alone.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, settings as default_settings
from app.domain.enums import (
    CourseStatus,
    SyncRunStatus,
    SyncStrategy,
    SyncTrigger,
)
from app.models.course import Category, Course, CourseMedia, Schedule, Skill, Tag
from app.models.sync import SyncItemLog, SyncRun
from app.nlp.pipeline import CourseDraft, apply_category_context, build_draft
from app.nlp.persian import normalize
from app.sync.wordpress_client import WordPressClient, WordPressError

logger = structlog.get_logger(__name__)

#: Columns the writer may overwrite on an update. Anything absent here is either
#: immutable provenance or platform-owned state (counters, curation flags).
_SYNCED_COLUMNS: tuple[str, ...] = (
    "title_fa", "slug", "url", "summary", "description_html", "description_text",
    "learning_objectives", "prerequisites", "target_audience", "keywords",
    "has_prerequisites", "difficulty", "difficulty_confidence", "course_format",
    "delivery_mode", "duration_hours", "duration_weeks", "sessions_count",
    "session_length_hours", "min_age", "max_age", "price_toman",
    "sale_price_toman", "is_free", "instructor_name", "provides_certificate",
    "certificate_name",
)


@dataclass(slots=True)
class SyncReport:
    """Outcome of one synchronisation run."""

    run_id: int | None = None
    strategy: SyncStrategy = SyncStrategy.WP_REST
    status: SyncRunStatus = SyncRunStatus.RUNNING
    discovered: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    deleted: int = 0
    failed: int = 0
    embeddings_generated: int = 0
    http_requests: int = 0
    bytes_downloaded: int = 0
    duration_ms: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def changed(self) -> int:
        return self.created + self.updated + self.deleted


class CourseSynchronizer:
    """Synchronises the local catalogue with the institute's WordPress site."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        config: Settings | None = None,
        client: WordPressClient | None = None,
    ) -> None:
        self._session = session
        self._settings = config or default_settings
        self._client = client
        self._owns_client = client is None
        # Per-instance, never class-level: these hold ORM objects bound to
        # ``session``, and a shared class attribute would leak detached
        # instances between requests and across sessions.
        self._skill_cache: dict[str, Skill] = {}

    async def run(
        self,
        *,
        trigger: SyncTrigger = SyncTrigger.SCHEDULED,
        triggered_by_id: int | None = None,
        full: bool = False,
    ) -> SyncReport:
        """Execute a synchronisation run.

        Args:
            trigger: What initiated the run, recorded for the admin log.
            triggered_by_id: Administrator who pressed the button, if manual.
            full: Ignore the incremental watermark and re-examine every course.
                Use after an extraction improvement, when stored data is stale
                even though upstream has not changed.
        """
        started = datetime.now(UTC)
        report = SyncReport()
        run = SyncRun(
            strategy=SyncStrategy.WP_REST,
            trigger=trigger,
            status=SyncRunStatus.RUNNING,
            triggered_by_id=triggered_by_id,
            started_at=started,
        )
        self._session.add(run)
        await self._session.flush()
        report.run_id = run.id

        # Assigned to the instance, not just a local: `_sync_media` fetches the
        # featured image through `self._client`, so a purely local client left it
        # `None` and silently skipped every image.
        if self._client is None:
            self._client = WordPressClient(self._settings)
        client = self._client

        try:
            capabilities = await client.probe_capabilities()
            report.strategy = capabilities.preferred_strategy
            run.strategy = report.strategy
            report.warnings.extend(capabilities.notes)

            if not capabilities.wp_rest:
                raise WordPressError(
                    "wp/v2 product endpoint unavailable; cannot enumerate courses"
                )

            await self._sync_taxonomies(client)
            await self._preload_skills()

            watermark = None if full else await self._last_success_watermark()
            products = await client.iter_products(
                modified_after=watermark.isoformat() if watermark else None
            )
            report.discovered = len(products)

            await self._process_products(client, products, run, report)

            # Deletions require the full upstream ID set, which an incremental
            # fetch does not provide.
            upstream_ids = (
                {int(p["id"]) for p in products}
                if (full or watermark is None)
                else await self._fetch_all_upstream_ids(client)
            )
            report.deleted = await self._mark_missing_as_deleted(upstream_ids, run)

            report.http_requests = client.stats.requests
            report.bytes_downloaded = client.stats.bytes_downloaded
            report.status = (
                SyncRunStatus.PARTIAL if report.failed else SyncRunStatus.SUCCESS
            )

        except Exception as exc:  # noqa: BLE001 - recorded, then re-raised as report
            logger.exception("sync.failed", error=str(exc))
            report.status = SyncRunStatus.FAILED
            report.error = str(exc)
        finally:
            if self._owns_client:
                await client.aclose()
                # Cleared so a reused synchroniser does not hold a closed client.
                self._client = None

            finished = datetime.now(UTC)
            report.duration_ms = int((finished - started).total_seconds() * 1000)

            run.status = report.status
            run.finished_at = finished
            run.duration_ms = report.duration_ms
            run.courses_discovered = report.discovered
            run.courses_created = report.created
            run.courses_updated = report.updated
            run.courses_unchanged = report.unchanged
            run.courses_deleted = report.deleted
            run.courses_failed = report.failed
            run.embeddings_generated = report.embeddings_generated
            run.http_requests = report.http_requests
            run.bytes_downloaded = report.bytes_downloaded
            run.warnings = report.warnings[:50]
            run.error_message = report.error
            await self._session.commit()

        logger.info(
            "sync.completed",
            status=report.status.value,
            discovered=report.discovered,
            created=report.created,
            updated=report.updated,
            unchanged=report.unchanged,
            deleted=report.deleted,
            failed=report.failed,
            requests=report.http_requests,
            duration_ms=report.duration_ms,
        )
        return report

    # ------------------------------------------------------------ taxonomies

    async def _sync_taxonomies(self, client: WordPressClient) -> None:
        """Mirror categories and tags, flagging archive buckets."""
        archived_slugs = {
            normalize(s, keep_newlines=False)
            for s in self._settings.WP_ARCHIVED_CATEGORY_SLUGS
        }

        for term in await client.fetch_categories():
            wp_id = int(term["id"])
            existing = await self._session.scalar(
                select(Category).where(Category.wp_term_id == wp_id)
            )
            slug_decoded = term.get("slug_decoded") or unquote(term.get("slug", ""))
            name = normalize(term.get("name", ""), keep_newlines=False)
            # An archive bucket is identified by decoded slug or by name, since
            # WordPress percent-encodes Persian slugs inconsistently.
            is_archive = (
                normalize(slug_decoded, keep_newlines=False) in archived_slugs
                or "برگزار" in name
            )

            if existing is None:
                self._session.add(
                    Category(
                        wp_term_id=wp_id,
                        slug=term.get("slug") or f"cat-{wp_id}",
                        slug_decoded=slug_decoded,
                        name_fa=name,
                        description=term.get("description") or None,
                        upstream_count=term.get("count"),
                        is_archive_bucket=is_archive,
                    )
                )
            else:
                existing.name_fa = name
                existing.slug_decoded = slug_decoded
                existing.upstream_count = term.get("count")
                existing.is_archive_bucket = is_archive

        for term in await client.fetch_tags():
            wp_id = int(term["id"])
            existing = await self._session.scalar(
                select(Tag).where(Tag.wp_term_id == wp_id)
            )
            if existing is None:
                self._session.add(
                    Tag(
                        wp_term_id=wp_id,
                        slug=term.get("slug") or f"tag-{wp_id}",
                        name_fa=normalize(term.get("name", ""), keep_newlines=False),
                    )
                )
            else:
                existing.name_fa = normalize(term.get("name", ""), keep_newlines=False)

        await self._session.flush()

    # -------------------------------------------------------------- products

    async def _process_products(
        self,
        client: WordPressClient,
        products: list[dict[str, Any]],
        run: SyncRun,
        report: SyncReport,
    ) -> None:
        """Enrich and persist each product, bounded by the concurrency cap."""
        semaphore = asyncio.Semaphore(self._settings.WP_MAX_CONCURRENCY)
        # Category lookup, loaded once rather than per course.
        categories = {
            cat.wp_term_id: cat
            for cat in (await self._session.scalars(select(Category))).all()
            if cat.wp_term_id is not None
        }
        tags = {
            tag.wp_term_id: tag
            for tag in (await self._session.scalars(select(Tag))).all()
            if tag.wp_term_id is not None
        }

        async def fetch_one(payload: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
            """Fetch a product's page HTML, respecting the concurrency cap."""
            async with semaphore:
                try:
                    html, _ = await client.fetch_page_html(payload.get("link") or "")
                    return payload, html
                except WordPressError as exc:
                    logger.warning(
                        "sync.page_fetch_failed", wp_id=payload.get("id"), error=str(exc)
                    )
                    return payload, None

        # Fetch pages concurrently, then write serially: a single AsyncSession is
        # not safe for concurrent use, and serialising the writes costs nothing
        # at this catalogue size.
        fetched = await asyncio.gather(*(fetch_one(p) for p in products))

        for payload, html in fetched:
            try:
                await self._upsert_course(payload, html, categories, tags, run, report)
            except Exception as exc:  # noqa: BLE001 - one bad course must not
                # abort the whole run; it is logged and counted instead.
                report.failed += 1
                logger.warning(
                    "sync.course_failed",
                    wp_id=payload.get("id"),
                    error=str(exc),
                    error_type=type(exc).__name__,
                )
                self._session.add(
                    SyncItemLog(
                        run_id=run.id,
                        wp_post_id=payload.get("id"),
                        url=payload.get("link"),
                        action="failed",
                        error_message=str(exc)[:2000],
                    )
                )
        await self._session.flush()

    async def _upsert_course(
        self,
        payload: dict[str, Any],
        html: str | None,
        categories: dict[int, Category],
        tags: dict[int, Tag],
        run: SyncRun,
        report: SyncReport,
    ) -> None:
        """Create or update one course from its upstream payload."""
        draft = build_draft(
            payload, page_html=html, base_url=str(self._settings.WP_BASE_URL)
        )

        resolved_categories = [
            categories[cid] for cid in draft.wp_category_ids if cid in categories
        ]
        category_names = [c.name_fa for c in resolved_categories]
        is_archived = any(c.is_archive_bucket for c in resolved_categories)
        apply_category_context(draft, category_names, archived=is_archived)

        content_hash = draft.content_hash()
        now = datetime.now(UTC)

        course = await self._session.scalar(
            select(Course).where(Course.wp_post_id == draft.wp_post_id)
        )

        if course is None:
            course = Course(
                wp_post_id=draft.wp_post_id,
                slug=draft.slug,
                url=draft.url,
                title_fa=draft.title_fa,
                first_seen_at=now,
            )
            self._session.add(course)
            action = "created"
            report.created += 1
        else:
            # Cheap exit: nothing semantically changed, so skip the write and,
            # crucially, the re-embedding.
            if course.content_hash == content_hash and not is_archived_changed(
                course, is_archived
            ):
                course.last_seen_at = now
                report.unchanged += 1
                return
            action = "restored" if course.deleted_at is not None else "updated"
            if action == "updated":
                report.updated += 1
            course.deleted_at = None

        changed_fields = self._apply_draft(course, draft)

        course.content_hash = content_hash
        course.wp_modified_at = draft.wp_modified_at
        course.raw_payload = draft.raw_payload
        course.last_seen_at = now
        course.status = self._resolve_status(draft, is_archived)

        # Relationship collections are mutated *before* the flush, and this
        # ordering is load-bearing.
        #
        # Assigning to a collection on a **persistent** instance makes SQLAlchemy
        # load the current rows so it can diff them. That load is synchronous IO,
        # and issuing it from ordinary (non-awaited) attribute access under an
        # AsyncSession raises MissingGreenlet — which silently left every newly
        # created course with no categories, tags or skills.
        #
        # While the instance is still *pending* the collections are known-empty,
        # so no load is needed. Existing courses are safe either way: the query
        # above loads them through `lazy="selectin"`.
        self._sync_relations(course, resolved_categories, draft, tags)
        self._sync_schedules(course, draft)
        await self._sync_media(course, draft)

        # One flush covering the course and all of its associations.
        await self._session.flush()

        if draft.warnings:
            report.warnings.extend(
                f"{draft.wp_post_id}:{w}" for w in draft.warnings if w != "duration_unknown"
            )

        self._session.add(
            SyncItemLog(
                run_id=run.id,
                course_id=course.id,
                wp_post_id=draft.wp_post_id,
                url=draft.url,
                action=action,
                changed_fields=changed_fields,
                source=SyncStrategy.SCRAPE if html else SyncStrategy.WP_REST,
            )
        )

    def _apply_draft(self, course: Course, draft: CourseDraft) -> dict[str, Any]:
        """Copy draft values onto the course, respecting curated fields.

        Returns:
            A column-level diff for the sync log, so an administrator can see
            exactly what the institute changed upstream.
        """
        curated = set(course.curated_fields or [])
        diff: dict[str, Any] = {}

        for column in _SYNCED_COLUMNS:
            if column in curated:
                # Human-owned: staff corrected this, so upstream does not win.
                continue
            new_value = getattr(draft, column, None)
            if new_value is None and column in {"title_fa", "slug", "url"}:
                continue  # Never blank an identity field.
            old_value = getattr(course, column, None)
            if _values_differ(old_value, new_value):
                diff[column] = {
                    "old": _jsonable(old_value),
                    "new": _jsonable(new_value),
                }
                setattr(course, column, new_value)
        return diff

    @staticmethod
    def _resolve_status(draft: CourseDraft, is_archived: bool) -> CourseStatus:
        """Determine the local lifecycle status for a synced course."""
        if is_archived:
            # A finished offering: retained for analytics, never recommended.
            return CourseStatus.ARCHIVED
        if draft.upstream_status != "publish":
            return CourseStatus.DRAFT
        return CourseStatus.ACTIVE

    def _sync_relations(
        self,
        course: Course,
        resolved_categories: list[Category],
        draft: CourseDraft,
        tags: dict[int, Tag],
    ) -> None:
        """Replace category, tag and skill links."""
        course.categories = resolved_categories
        course.tags = [tags[tid] for tid in draft.wp_tag_ids if tid in tags]

        # Skills are matched by slug; unknown skills are created on the fly so
        # the vocabulary grows with the catalogue. The cache is populated from
        # the database once per run by `_preload_skills`.
        skills: list[Skill] = []
        seen_slugs: set[str] = set()
        for name in draft.skill_names:
            slug = _slugify(name)
            if slug in seen_slugs:
                continue  # A course must not link the same skill twice.
            seen_slugs.add(slug)
            skill = self._skill_cache.get(slug)
            if skill is None:
                skill = Skill(slug=slug, name_fa=name)
                self._session.add(skill)
                self._skill_cache[slug] = skill
            skills.append(skill)
        course.skills = skills

    async def _preload_skills(self) -> None:
        """Load the existing skill vocabulary into the per-run cache.

        Without this, every course would attempt to insert skills that already
        exist and trip the unique constraint on ``skills.slug``.
        """
        for skill in (await self._session.scalars(select(Skill))).all():
            self._skill_cache[skill.slug] = skill

    def _sync_schedules(self, course: Course, draft: CourseDraft) -> None:
        """Replace the course's schedule rows with the extracted ones.

        Synchronous: it performs no IO of its own. Must be called before the
        flush — see the note in :meth:`_upsert_course`.
        """
        if not draft.schedules:
            return
        course.schedules.clear()
        for entry in draft.schedules:
            course.schedules.append(
                Schedule(
                    weekdays=entry.get("weekdays") or [],
                    start_time=entry.get("start_time"),
                    end_time=entry.get("end_time"),
                    weekly_hours=entry.get("weekly_hours"),
                    start_date=entry.get("start_date"),
                    start_date_jalali=entry.get("start_date_jalali"),
                    raw_text=entry.get("raw_text"),
                )
            )

    async def _sync_media(self, course: Course, draft: CourseDraft) -> None:
        """Attach the featured image.

        Gallery and attachment discovery is intentionally omitted: this site
        exposes no gallery field, and probing every attachment id would multiply
        request volume against a live production server for no gain.
        """
        if not draft.featured_media_id:
            return
        existing_urls = {m.url for m in course.media}
        client = self._client
        if client is None:
            return
        media = await client.fetch_media(draft.featured_media_id)
        if not media:
            return
        url = media.get("source_url")
        if not url or url in existing_urls:
            return
        details = media.get("media_details") or {}
        course.media.append(
            CourseMedia(
                kind="featured",
                url=url,
                alt_text=media.get("alt_text") or None,
                mime_type=media.get("mime_type") or None,
                width=details.get("width"),
                height=details.get("height"),
            )
        )

    # ------------------------------------------------------------- deletions

    async def _fetch_all_upstream_ids(self, client: WordPressClient) -> set[int]:
        """Fetch the complete upstream ID set, for deletion detection.

        Requested with ``_fields=id`` so the payload stays tiny — this is the one
        full sweep an incremental run still performs.
        """
        products = await client.iter_products()
        return {int(p["id"]) for p in products}

    async def _mark_missing_as_deleted(
        self, upstream_ids: set[int], run: SyncRun
    ) -> int:
        """Soft-delete local courses no longer present upstream.

        Soft rather than hard: a course that disappears because of a temporary
        upstream fault must be recoverable, and historical recommendations must
        remain explainable.
        """
        if not upstream_ids:
            # An empty upstream set almost certainly means a fetch fault, not
            # that the institute deleted its entire catalogue. Refuse to act.
            logger.warning("sync.skip_deletion_empty_upstream")
            return 0

        stale = (
            await self._session.scalars(
                select(Course).where(
                    Course.wp_post_id.notin_(upstream_ids),
                    Course.deleted_at.is_(None),
                )
            )
        ).all()

        now = datetime.now(UTC)
        for course in stale:
            course.deleted_at = now
            course.status = CourseStatus.DELETED
            self._session.add(
                SyncItemLog(
                    run_id=run.id,
                    course_id=course.id,
                    wp_post_id=course.wp_post_id,
                    url=course.url,
                    action="deleted",
                )
            )
        if stale:
            await self._session.flush()
        return len(stale)

    async def _last_success_watermark(self) -> datetime | None:
        """Timestamp of the last successful run, for incremental fetching."""
        return await self._session.scalar(
            select(SyncRun.started_at)
            .where(SyncRun.status.in_([SyncRunStatus.SUCCESS, SyncRunStatus.PARTIAL]))
            .order_by(SyncRun.started_at.desc())
            .limit(1)
        )


def is_archived_changed(course: Course, is_archived: bool) -> bool:
    """Whether a course's archive state differs from what is stored.

    Checked alongside the content hash because archive status comes from the
    *category*, not the course body — a course moved into "دوره های برگزاره شده"
    has an unchanged hash but must stop being recommended.
    """
    currently_archived = course.status is CourseStatus.ARCHIVED
    return currently_archived != is_archived


def _values_differ(old: Any, new: Any) -> bool:
    """Compare two column values, tolerating Decimal/float/list representations."""
    if old is None and new is None:
        return False
    if isinstance(old, Decimal) or isinstance(new, Decimal):
        if old is None or new is None:
            return True
        return Decimal(str(old)) != Decimal(str(new))
    if isinstance(old, list) and isinstance(new, list):
        return old != new
    return old != new


def _jsonable(value: Any) -> Any:
    """Coerce a value into something JSONB can store, for the diff log."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "value"):  # Enum
        return value.value
    return value


def _slugify(name: str) -> str:
    """Build a stable ASCII-safe slug from a Persian or Latin skill name."""
    import hashlib
    import re

    cleaned = normalize(name, keep_newlines=False)
    ascii_part = re.sub(r"[^a-z0-9]+", "-", cleaned.lower()).strip("-")
    if ascii_part:
        return ascii_part[:120]
    # Persian-only names get a deterministic hashed slug, keeping the column
    # ASCII while remaining stable across runs.
    digest = hashlib.blake2b(cleaned.encode("utf-8"), digest_size=8).hexdigest()
    return f"fa-{digest}"
