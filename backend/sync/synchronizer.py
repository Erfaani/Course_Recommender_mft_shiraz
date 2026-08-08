"""Course synchronisation orchestrator.

Implements the create/update/delete detection the brief requires, with the
"avoid unnecessary requests" constraint taken seriously — this runs against a
live institute site.

Work avoidance, in layers:

1. **Conditional page fetches.** Stored ``ETag`` / ``Last-Modified`` validators
   (handled inside ``WordPressClient``) turn an unchanged page into a 304 with
   no body.
2. **Content hashing.** A course whose normalised, enriched content hash is
   unchanged skips the database write *and* the embedding regeneration, which is
   the expensive part.
3. **Modified-since querying.** Incremental runs ask ``wp/v2`` only for products
   changed since the last successful sync. A full ID sweep still runs, because
   deletions are invisible to a ``modified_after`` query.

Curated fields are never overwritten: when staff correct a course's difficulty or
supply a missing duration, ``Course.curated_fields`` records which columns are
human-owned and the writer leaves them alone.

Django port notes
------------------
This is a rewrite, not a line-for-line port: the previous FastAPI build used an
``AsyncSession`` and had to work around lazy-load-ordering / ``MissingGreenlet``
gotchas that don't exist here. Django's ORM is synchronous by default, so this
module keeps a firm boundary between the two concerns:

* All *network* I/O (``WordPressClient``, still httpx+asyncio internally) is
  performed inside a single ``asyncio.run()`` call in :meth:`CourseSynchronizer.run`,
  which gathers every upstream payload — categories, tags, products, rendered
  pages and featured-image metadata — into plain Python data structures.
* All *database* I/O uses the ordinary synchronous Django ORM afterwards, with
  no async/await in sight. Each course upsert runs inside its own
  ``transaction.atomic()`` block so one bad course cannot roll back the run.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from urllib.parse import unquote

from django.conf import settings as default_settings
from django.db import transaction
from django.utils import timezone

from catalog.models import (
    Category,
    Course,
    CourseCategory,
    CourseMedia,
    CourseSkill,
    CourseTag,
    Schedule,
    Skill,
    Tag,
)
from common.enums import CourseStatus, SyncRunStatus, SyncStrategy, SyncTrigger
from engine.nlp.persian import normalize
from engine.nlp.pipeline import CourseDraft, apply_category_context, build_draft
from sync.models import SyncItemLog, SyncRun
from sync.wordpress_client import Capabilities, RequestStats, WordPressClient, WordPressError

logger = logging.getLogger(__name__)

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


@dataclass(slots=True)
class _FetchedProduct:
    """One upstream product plus everything network-fetched about it."""

    payload: dict[str, Any]
    html: str | None
    media: dict[str, Any] | None


@dataclass(slots=True)
class _FetchResult:
    """Everything gathered from the WordPress site in the single async phase."""

    capabilities: Capabilities
    categories_payload: list[dict[str, Any]]
    tags_payload: list[dict[str, Any]]
    products: list[_FetchedProduct]
    #: Complete upstream ID set, only populated when a full sweep was needed
    #: (incremental run with a watermark); ``None`` otherwise, in which case
    #: ``products`` itself already covers every upstream course.
    upstream_ids: set[int] | None
    stats: RequestStats


class CourseSynchronizer:
    """Synchronises the local catalogue with the institute's WordPress site."""

    def __init__(
        self,
        *,
        config: Any | None = None,
        client: WordPressClient | None = None,
    ) -> None:
        self._settings = config or default_settings
        self._client = client
        self._owns_client = client is None
        # Per-instance, never class-level: this holds ORM objects, and a shared
        # class attribute would leak rows between unrelated runs.
        self._skill_cache: dict[str, Skill] = {}

    def run(
        self,
        *,
        trigger: str = SyncTrigger.SCHEDULED,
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
        started = timezone.now()
        report = SyncReport()
        run = SyncRun.objects.create(
            strategy=SyncStrategy.WP_REST,
            trigger=trigger,
            status=SyncRunStatus.RUNNING,
            triggered_by_id=triggered_by_id,
            started_at=started,
        )
        report.run_id = run.id

        try:
            watermark = None if full else self._last_success_watermark()
            # A full ID sweep is only needed when the product fetch itself was
            # filtered by `modified_after` — otherwise `products` already is
            # the complete upstream set.
            need_full_sweep = not full and watermark is not None

            result = asyncio.run(
                self._fetch_upstream(
                    modified_after=watermark.isoformat() if watermark else None,
                    need_full_sweep=need_full_sweep,
                )
            )

            report.strategy = result.capabilities.preferred_strategy
            run.strategy = report.strategy
            report.warnings.extend(result.capabilities.notes)
            report.discovered = len(result.products)
            report.http_requests = result.stats.requests
            report.bytes_downloaded = result.stats.bytes_downloaded

            self._sync_taxonomies(result.categories_payload, result.tags_payload)
            categories = {
                cat.wp_term_id: cat
                for cat in Category.objects.exclude(wp_term_id__isnull=True)
            }
            tags = {tag.wp_term_id: tag for tag in Tag.objects.exclude(wp_term_id__isnull=True)}
            self._preload_skills()

            for item in result.products:
                try:
                    with transaction.atomic():
                        self._upsert_course(item, categories, tags, run, report)
                except Exception as exc:  # noqa: BLE001 - one bad course must not
                    # abort the whole run; it is logged and counted instead.
                    report.failed += 1
                    logger.warning(
                        "sync.course_failed wp_id=%s error=%s error_type=%s",
                        item.payload.get("id"), exc, type(exc).__name__,
                    )
                    SyncItemLog.objects.create(
                        run=run,
                        wp_post_id=item.payload.get("id"),
                        url=item.payload.get("link"),
                        action="failed",
                        error_message=str(exc)[:2000],
                    )

            # Deletions require the full upstream ID set, which an incremental
            # fetch does not provide by itself.
            if result.upstream_ids is not None:
                upstream_ids = result.upstream_ids
            else:
                upstream_ids = {int(item.payload["id"]) for item in result.products}
            report.deleted = self._mark_missing_as_deleted(upstream_ids, run)

            report.status = SyncRunStatus.PARTIAL if report.failed else SyncRunStatus.SUCCESS

        except Exception as exc:  # noqa: BLE001 - recorded, then re-raised as report
            logger.exception("sync.failed error=%s", exc)
            report.status = SyncRunStatus.FAILED
            report.error = str(exc)
        finally:
            finished = timezone.now()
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
            run.save()

        logger.info(
            "sync.completed status=%s discovered=%s created=%s updated=%s "
            "unchanged=%s deleted=%s failed=%s requests=%s duration_ms=%s",
            report.status, report.discovered, report.created, report.updated,
            report.unchanged, report.deleted, report.failed, report.http_requests,
            report.duration_ms,
        )
        return report

    # ------------------------------------------------------------ network I/O

    async def _fetch_upstream(
        self, *, modified_after: str | None, need_full_sweep: bool
    ) -> _FetchResult:
        """Gather every upstream payload the run needs, in one async pass.

        This is the *only* place ``asyncio.run`` is invoked from
        :meth:`run`: creating an ``httpx.AsyncClient`` and then re-entering
        ``asyncio.run`` a second time on the same instance would bind its
        internal locks to a since-closed event loop, so all network I/O for a
        run happens inside this single coroutine.
        """
        client = self._client or WordPressClient(self._settings)
        self._client = client
        try:
            capabilities = await client.probe_capabilities()
            if not capabilities.wp_rest:
                raise WordPressError(
                    "wp/v2 product endpoint unavailable; cannot enumerate courses"
                )

            categories_payload = await client.fetch_categories()
            tags_payload = await client.fetch_tags()
            products = await client.iter_products(modified_after=modified_after)

            semaphore = asyncio.Semaphore(self._settings.WP_MAX_CONCURRENCY)

            async def fetch_one(payload: dict[str, Any]) -> _FetchedProduct:
                async with semaphore:
                    try:
                        html, _ = await client.fetch_page_html(payload.get("link") or "")
                    except WordPressError as exc:
                        logger.warning(
                            "sync.page_fetch_failed wp_id=%s error=%s",
                            payload.get("id"), exc,
                        )
                        html = None

                    media: dict[str, Any] | None = None
                    media_id = int(payload.get("featured_media") or 0) or None
                    if media_id:
                        try:
                            media = await client.fetch_media(media_id)
                        except WordPressError as exc:
                            logger.warning(
                                "sync.media_fetch_failed wp_id=%s media_id=%s error=%s",
                                payload.get("id"), media_id, exc,
                            )
                    return _FetchedProduct(payload=payload, html=html, media=media)

            fetched = list(await asyncio.gather(*(fetch_one(p) for p in products)))

            upstream_ids: set[int] | None = None
            if need_full_sweep:
                # `_fields=id` keeps this the one cheap full sweep an
                # incremental run still performs, purely for deletion detection.
                all_products = await client.iter_products()
                upstream_ids = {int(p["id"]) for p in all_products}

            return _FetchResult(
                capabilities=capabilities,
                categories_payload=categories_payload,
                tags_payload=tags_payload,
                products=fetched,
                upstream_ids=upstream_ids,
                stats=client.stats,
            )
        finally:
            if self._owns_client:
                await client.aclose()
                # Cleared so a reused synchroniser does not hold a closed client.
                self._client = None

    # ------------------------------------------------------------ taxonomies

    def _sync_taxonomies(
        self, categories_payload: list[dict[str, Any]], tags_payload: list[dict[str, Any]]
    ) -> None:
        """Mirror categories and tags, flagging archive buckets."""
        archived_slugs = {
            normalize(s, keep_newlines=False) for s in self._settings.WP_ARCHIVED_CATEGORY_SLUGS
        }

        for term in categories_payload:
            wp_id = int(term["id"])
            slug_decoded = term.get("slug_decoded") or unquote(term.get("slug", ""))
            name = normalize(term.get("name", ""), keep_newlines=False)
            # An archive bucket is identified by decoded slug or by name, since
            # WordPress percent-encodes Persian slugs inconsistently.
            is_archive = (
                normalize(slug_decoded, keep_newlines=False) in archived_slugs
                or "برگزار" in name
            )

            category, created = Category.objects.get_or_create(
                wp_term_id=wp_id,
                defaults={
                    "slug": term.get("slug") or f"cat-{wp_id}",
                    "slug_decoded": slug_decoded,
                    "name_fa": name,
                    "description": term.get("description") or None,
                    "upstream_count": term.get("count"),
                    "is_archive_bucket": is_archive,
                },
            )
            if not created:
                category.name_fa = name
                category.slug_decoded = slug_decoded
                category.upstream_count = term.get("count")
                category.is_archive_bucket = is_archive
                category.save(
                    update_fields=[
                        "name_fa", "slug_decoded", "upstream_count",
                        "is_archive_bucket", "updated_at",
                    ]
                )

        for term in tags_payload:
            wp_id = int(term["id"])
            name = normalize(term.get("name", ""), keep_newlines=False)
            tag, created = Tag.objects.get_or_create(
                wp_term_id=wp_id,
                defaults={"slug": term.get("slug") or f"tag-{wp_id}", "name_fa": name},
            )
            if not created:
                tag.name_fa = name
                tag.save(update_fields=["name_fa", "updated_at"])

    def _preload_skills(self) -> None:
        """Load the existing skill vocabulary into the per-run cache.

        Without this, every course would attempt to insert skills that already
        exist and trip the unique constraint on ``skills.slug``.
        """
        for skill in Skill.objects.all():
            self._skill_cache[skill.slug] = skill

    # -------------------------------------------------------------- products

    def _upsert_course(
        self,
        item: _FetchedProduct,
        categories: dict[int, Category],
        tags: dict[int, Tag],
        run: SyncRun,
        report: SyncReport,
    ) -> None:
        """Create or update one course from its upstream payload."""
        draft = build_draft(
            item.payload, page_html=item.html, base_url=str(self._settings.WP_BASE_URL)
        )

        resolved_categories = [
            categories[cid] for cid in draft.wp_category_ids if cid in categories
        ]
        category_names = [c.name_fa for c in resolved_categories]
        is_archived = any(c.is_archive_bucket for c in resolved_categories)
        apply_category_context(draft, category_names, archived=is_archived)

        content_hash = draft.content_hash()
        now = timezone.now()

        course = Course.objects.filter(wp_post_id=draft.wp_post_id).first()

        if course is None:
            course = Course(
                wp_post_id=draft.wp_post_id,
                slug=draft.slug,
                url=draft.url,
                title_fa=draft.title_fa,
                first_seen_at=now,
            )
            action = "created"
            report.created += 1
        else:
            # Cheap exit: nothing semantically changed, so skip the write and,
            # crucially, the re-embedding.
            if course.content_hash == content_hash and not _is_archived_changed(
                course, is_archived
            ):
                course.last_seen_at = now
                course.save(update_fields=["last_seen_at", "updated_at"])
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
        course.save()

        # Relationship rows are plain Django ORM writes here — no lazy-load
        # ordering to worry about, unlike the old AsyncSession version.
        self._sync_relations(course, resolved_categories, draft, tags)
        self._sync_schedules(course, draft)
        self._sync_media(course, item.media)

        if draft.warnings:
            report.warnings.extend(
                f"{draft.wp_post_id}:{w}" for w in draft.warnings if w != "duration_unknown"
            )

        SyncItemLog.objects.create(
            run=run,
            course=course,
            wp_post_id=draft.wp_post_id,
            url=draft.url,
            action=action,
            changed_fields=changed_fields,
            source=SyncStrategy.SCRAPE if item.html else SyncStrategy.WP_REST,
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
    def _resolve_status(draft: CourseDraft, is_archived: bool) -> str:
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
        """Replace category, tag and skill links via the through models.

        `Course.categories` / `.tags` / `.skills` go through models with extra
        columns (`is_primary`, `confidence`, `is_curated`), so Django refuses
        plain `.set()` / `.add()` here — the through rows are managed directly.
        """
        # --- categories: the first resolved category (upstream order) is
        # treated as primary, giving the UI a stable label to show on a card.
        category_ids = [c.id for c in resolved_categories]
        CourseCategory.objects.filter(course=course).exclude(
            category_id__in=category_ids
        ).delete()
        for index, category in enumerate(resolved_categories):
            CourseCategory.objects.update_or_create(
                course=course, category=category, defaults={"is_primary": index == 0}
            )

        # --- tags: no extra columns beyond the pair, but still a through model.
        resolved_tags = [tags[tid] for tid in draft.wp_tag_ids if tid in tags]
        tag_ids = [t.id for t in resolved_tags]
        CourseTag.objects.filter(course=course).exclude(tag_id__in=tag_ids).delete()
        for tag in resolved_tags:
            CourseTag.objects.get_or_create(course=course, tag=tag)

        # --- skills: matched by slug; unknown skills are created on the fly so
        # the vocabulary grows with the catalogue. The cache is populated from
        # the database once per run by `_preload_skills`. A skill a human has
        # curated (`is_curated=True`) is never dropped by this pass, even if
        # extraction no longer finds it.
        skills: list[Skill] = []
        seen_slugs: set[str] = set()
        for name in draft.skill_names:
            slug = _slugify(name)
            if slug in seen_slugs:
                continue  # A course must not link the same skill twice.
            seen_slugs.add(slug)
            skill = self._skill_cache.get(slug)
            if skill is None:
                skill, _ = Skill.objects.get_or_create(slug=slug, defaults={"name_fa": name})
                self._skill_cache[slug] = skill
            skills.append(skill)

        skill_ids = {s.id for s in skills}
        curated_skill_ids = set(
            CourseSkill.objects.filter(course=course, is_curated=True).values_list(
                "skill_id", flat=True
            )
        )
        CourseSkill.objects.filter(course=course).exclude(
            skill_id__in=skill_ids | curated_skill_ids
        ).delete()
        for skill in skills:
            link, created = CourseSkill.objects.get_or_create(
                course=course, skill=skill, defaults={"confidence": 1.0}
            )
            if not created and not link.is_curated:
                link.confidence = 1.0
                link.save(update_fields=["confidence"])

    def _sync_schedules(self, course: Course, draft: CourseDraft) -> None:
        """Replace the course's schedule rows with the extracted ones.

        Mirrors the previous behaviour: when extraction finds nothing this run
        (`draft.schedules` is empty), existing schedule rows are left alone
        rather than wiped, since an empty result usually means "page text
        didn't change enough to re-detect it", not "no more schedule".
        """
        if not draft.schedules:
            return
        course.schedules.all().delete()
        Schedule.objects.bulk_create(
            [
                Schedule(
                    course=course,
                    weekdays=entry.get("weekdays") or [],
                    start_time=entry.get("start_time"),
                    end_time=entry.get("end_time"),
                    weekly_hours=entry.get("weekly_hours"),
                    start_date=entry.get("start_date"),
                    start_date_jalali=entry.get("start_date_jalali"),
                    raw_text=entry.get("raw_text"),
                )
                for entry in draft.schedules
            ]
        )

    def _sync_media(self, course: Course, media_payload: dict[str, Any] | None) -> None:
        """Attach the featured image, if one was fetched and is new.

        Gallery and attachment discovery is intentionally omitted: this site
        exposes no gallery field, and probing every attachment id would multiply
        request volume against a live production server for no gain. The
        metadata itself was already fetched in the async phase; this method is
        pure database bookkeeping.
        """
        if not media_payload:
            return
        url = media_payload.get("source_url")
        if not url:
            return
        if CourseMedia.objects.filter(course=course, url=url).exists():
            return
        details = media_payload.get("media_details") or {}
        CourseMedia.objects.create(
            course=course,
            kind=CourseMedia.KIND_FEATURED,
            url=url,
            alt_text=media_payload.get("alt_text") or None,
            mime_type=media_payload.get("mime_type") or None,
            width=details.get("width"),
            height=details.get("height"),
        )

    # ------------------------------------------------------------- deletions

    def _mark_missing_as_deleted(self, upstream_ids: set[int], run: SyncRun) -> int:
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

        with transaction.atomic():
            stale = list(
                Course.objects.filter(deleted_at__isnull=True).exclude(
                    wp_post_id__in=upstream_ids
                )
            )
            now = timezone.now()
            logs = []
            for course in stale:
                course.deleted_at = now
                course.status = CourseStatus.DELETED
                course.save(update_fields=["deleted_at", "status", "updated_at"])
                logs.append(
                    SyncItemLog(
                        run=run,
                        course=course,
                        wp_post_id=course.wp_post_id,
                        url=course.url,
                        action="deleted",
                    )
                )
            if logs:
                SyncItemLog.objects.bulk_create(logs)
        return len(stale)

    def _last_success_watermark(self) -> datetime | None:
        """Timestamp of the last successful run, for incremental fetching."""
        run = (
            SyncRun.objects.filter(status__in=[SyncRunStatus.SUCCESS, SyncRunStatus.PARTIAL])
            .order_by("-started_at")
            .first()
        )
        return run.started_at if run else None


def _is_archived_changed(course: Course, is_archived: bool) -> bool:
    """Whether a course's archive state differs from what is stored.

    Checked alongside the content hash because archive status comes from the
    *category*, not the course body — a course moved into "دوره های برگزاره شده"
    has an unchanged hash but must stop being recommended.
    """
    currently_archived = course.status == CourseStatus.ARCHIVED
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
    cleaned = normalize(name, keep_newlines=False)
    ascii_part = re.sub(r"[^a-z0-9]+", "-", cleaned.lower()).strip("-")
    if ascii_part:
        return ascii_part[:120]
    # Persian-only names get a deterministic hashed slug, keeping the column
    # ASCII while remaining stable across runs.
    digest = hashlib.blake2b(cleaned.encode("utf-8"), digest_size=8).hexdigest()
    return f"fa-{digest}"
