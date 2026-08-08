"""HTTP client for the institute's WordPress installation.

This talks to a **live production site belonging to a real educational
institute**, so politeness is a functional requirement rather than a nicety:

* concurrency is capped and a minimum interval is enforced between requests;
* retries use exponential backoff with jitter and honour ``Retry-After``;
* the ``User-Agent`` identifies the bot and links back to the site;
* conditional requests avoid re-downloading unchanged pages.

The client negotiates the best available acquisition strategy at runtime — see
``docs/wordpress-integration.md`` for the endpoint audit that motivates it.

Ported from the previous FastAPI build's `app/sync/wordpress_client.py`. This
module makes zero ORM/database calls — it is pure HTTP (httpx + asyncio) — so
the port is import-path fixes only; the politeness logic (concurrency cap,
rate limiting, retry/backoff, conditional requests) is unchanged. It stays
async internally and is invoked via ``asyncio.run()`` from the synchronous
``sync/synchronizer.py``, which is the appropriate pattern for a management
command context.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any, Self
from urllib.parse import unquote, urljoin

import httpx
import structlog
from django.conf import settings as default_settings

from common.enums import SyncStrategy

logger = structlog.get_logger(__name__)

# Retried transient conditions. 404/403 are permanent and must not be retried.
_RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


class WordPressError(RuntimeError):
    """Unrecoverable failure while talking to the upstream site."""


@dataclass(slots=True)
class RequestStats:
    """Per-run transfer accounting, surfaced on the sync log."""

    requests: int = 0
    bytes_downloaded: int = 0
    retries: int = 0
    not_modified: int = 0


@dataclass(slots=True)
class Capabilities:
    """Which upstream endpoints are usable, probed once per run."""

    wp_rest: bool = False
    wc_store: bool = False
    wc_rest: bool = False
    total_courses: int | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def preferred_strategy(self) -> SyncStrategy:
        """Best available strategy, in the priority order set by the brief.

        WooCommerce REST (authenticated, richest) > Store API > wp/v2 + scraping.
        """
        if self.wc_rest:
            return SyncStrategy.WC_REST
        if self.wp_rest:
            # wp/v2 supplies structure; price still requires the page HTML, so
            # the run is a REST/scrape hybrid recorded as WP_REST.
            return SyncStrategy.WP_REST
        return SyncStrategy.SCRAPE


class RateLimiter:
    """Serialises request starts to at most one per ``min_interval`` seconds."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_start = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_start)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_start = time.monotonic()


class WordPressClient:
    """Async client exposing the endpoints the synchroniser needs.

    Use as an async context manager so the underlying connection pool is closed
    deterministically::

        async with WordPressClient() as client:
            caps = await client.probe_capabilities()
    """

    def __init__(
        self,
        config: Any | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = config or default_settings
        self._base = str(self._settings.WP_BASE_URL).rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=self._base,
            timeout=httpx.Timeout(self._settings.WP_REQUEST_TIMEOUT_SECONDS),
            headers={
                "User-Agent": self._settings.WP_USER_AGENT,
                "Accept-Encoding": "gzip, deflate",
            },
            follow_redirects=True,
            # Keep the pool no larger than our own concurrency cap.
            limits=httpx.Limits(
                max_connections=self._settings.WP_MAX_CONCURRENCY,
                max_keepalive_connections=self._settings.WP_MAX_CONCURRENCY,
            ),
        )
        self._semaphore = asyncio.Semaphore(self._settings.WP_MAX_CONCURRENCY)
        self._limiter = RateLimiter(self._settings.WP_MIN_REQUEST_INTERVAL_SECONDS)
        self.stats = RequestStats()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    # ------------------------------------------------------------- transport

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        allow_status: frozenset[int] = frozenset(),
    ) -> httpx.Response:
        """Perform one request with rate limiting, retries and accounting.

        Args:
            allow_status: Non-2xx codes to return rather than raise, letting a
                caller treat e.g. 404 or 500 as a probe result.

        Raises:
            WordPressError: After exhausting retries, or on a permanent error.
        """
        last_error: Exception | None = None

        for attempt in range(self._settings.WP_MAX_RETRIES + 1):
            async with self._semaphore:
                await self._limiter.acquire()
                try:
                    response = await self._client.request(
                        method, url, params=params, headers=headers, auth=auth
                    )
                except (httpx.TransportError, httpx.StreamError) as exc:
                    last_error = exc
                    logger.warning(
                        "wp.request.transport_error",
                        url=url,
                        attempt=attempt + 1,
                        error=str(exc),
                    )
                else:
                    self.stats.requests += 1
                    self.stats.bytes_downloaded += len(response.content)

                    if response.status_code == 304:
                        self.stats.not_modified += 1
                        return response
                    if response.is_success or response.status_code in allow_status:
                        return response
                    if response.status_code not in _RETRY_STATUS:
                        raise WordPressError(
                            f"{method} {url} failed permanently: HTTP {response.status_code}"
                        )
                    last_error = WordPressError(
                        f"{method} {url}: HTTP {response.status_code}"
                    )
                    # Respect an explicit Retry-After before our own backoff.
                    retry_after = _parse_retry_after(response)
                    if retry_after is not None:
                        await asyncio.sleep(min(retry_after, 60.0))
                        self.stats.retries += 1
                        continue

            if attempt < self._settings.WP_MAX_RETRIES:
                # Exponential backoff with full jitter, so parallel workers that
                # hit a 503 together do not retry in lockstep.
                delay = min(2.0**attempt, 30.0) * (0.5 + random.random())
                await asyncio.sleep(delay)
                self.stats.retries += 1

        raise WordPressError(f"{method} {url} failed after retries") from last_error

    # -------------------------------------------------------------- probing

    async def probe_capabilities(self) -> Capabilities:
        """Detect which endpoints are usable right now.

        Called once per synchronisation run. Endpoint availability on this site
        has proven unstable — the Store API returns HTTP 500 — so capability is
        measured rather than assumed.
        """
        caps = Capabilities()

        # wp/v2 products: the baseline path.
        try:
            response = await self._request(
                "GET",
                "/wp-json/wp/v2/" + self._settings.WP_PRODUCT_REST_BASE,
                params={"per_page": 1, "_fields": "id"},
            )
            caps.wp_rest = True
            total = response.headers.get("X-WP-Total")
            if total and total.isdigit():
                caps.total_courses = int(total)
        except WordPressError as exc:
            caps.notes.append(f"wp/v2 unavailable: {exc}")

        # Store API: would provide structured prices.
        try:
            response = await self._request(
                "GET",
                "/wp-json/wc/store/v1/products",
                params={"per_page": 1},
                allow_status=frozenset({400, 401, 403, 404, 500, 501, 503}),
            )
            caps.wc_store = response.is_success
            if not response.is_success:
                caps.notes.append(
                    f"wc/store/v1/products returned HTTP {response.status_code}; "
                    "prices will be scraped from rendered pages"
                )
        except WordPressError as exc:
            caps.notes.append(f"wc/store probe failed: {exc}")

        # WooCommerce REST: only when credentials are configured.
        if self._settings.WC_CONSUMER_KEY and self._settings.WC_CONSUMER_SECRET:
            try:
                response = await self._request(
                    "GET",
                    "/wp-json/wc/v3/products",
                    params={"per_page": 1},
                    auth=(
                        self._settings.WC_CONSUMER_KEY,
                        self._settings.WC_CONSUMER_SECRET,
                    ),
                    allow_status=frozenset({401, 403, 404}),
                )
                caps.wc_rest = response.is_success
                if not response.is_success:
                    caps.notes.append(
                        f"wc/v3 credentials rejected (HTTP {response.status_code})"
                    )
            except WordPressError as exc:
                caps.notes.append(f"wc/v3 probe failed: {exc}")

        logger.info(
            "wp.capabilities",
            wp_rest=caps.wp_rest,
            wc_store=caps.wc_store,
            wc_rest=caps.wc_rest,
            total=caps.total_courses,
            strategy=caps.preferred_strategy.value,
        )
        return caps

    # ------------------------------------------------------------- fetching

    async def iter_products(
        self, *, modified_after: str | None = None
    ) -> list[dict[str, Any]]:
        """Fetch every course from ``wp/v2``, following pagination.

        Args:
            modified_after: ISO-8601 timestamp. When given, only courses modified
                since then are requested — the cheap path for incremental syncs.
                Deletions are still detected separately, by comparing the full ID
                set (see ``synchronizer.py``).

        Returns:
            Raw product payloads in upstream order.
        """
        collected: list[dict[str, Any]] = []
        page = 1
        per_page = min(self._settings.WP_PAGE_SIZE, 100)  # WP caps at 100.

        while True:
            params: dict[str, Any] = {
                "per_page": per_page,
                "page": page,
                "orderby": "id",
                "order": "asc",
                # Explicit field list keeps payloads small; `meta` is empty
                # upstream so it is not requested.
                "_fields": (
                    "id,date_gmt,modified_gmt,slug,status,link,title,content,"
                    "excerpt,featured_media,product_cat,product_tag,class_list"
                ),
            }
            if modified_after:
                params["modified_after"] = modified_after

            response = await self._request(
                "GET",
                "/wp-json/wp/v2/" + self._settings.WP_PRODUCT_REST_BASE,
                params=params,
                # A page past the end returns 400 with code rest_post_invalid_page.
                allow_status=frozenset({400}),
            )
            if response.status_code == 400:
                break

            batch = response.json()
            if not isinstance(batch, list) or not batch:
                break
            collected.extend(batch)

            total_pages = response.headers.get("X-WP-TotalPages")
            if total_pages and total_pages.isdigit() and page >= int(total_pages):
                break
            if len(batch) < per_page:
                break
            page += 1

        logger.info("wp.products.fetched", count=len(collected), pages=page)
        return collected

    async def fetch_categories(self) -> list[dict[str, Any]]:
        """Fetch the full ``product_cat`` term list."""
        collected: list[dict[str, Any]] = []
        page = 1

        while True:
            response = await self._request(
                "GET",
                "/wp-json/wp/v2/" + self._settings.WP_CATEGORY_REST_BASE,
                params={
                    "per_page": 100,
                    "page": page,
                    "_fields": "id,count,description,name,slug,parent",
                },
                allow_status=frozenset({400}),
            )
            if response.status_code == 400:
                break
            batch = response.json()
            if not isinstance(batch, list) or not batch:
                break
            collected.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        # WordPress percent-encodes Persian slugs; keep a decoded copy so the
        # admin UI and archived-category matching can work with readable text.
        for term in collected:
            term["slug_decoded"] = unquote(term.get("slug", ""))

        logger.info("wp.categories.fetched", count=len(collected))
        return collected

    async def fetch_tags(self) -> list[dict[str, Any]]:
        """Fetch the full ``product_tag`` term list."""
        response = await self._request(
            "GET",
            "/wp-json/wp/v2/product_tag",
            params={"per_page": 100, "_fields": "id,name,slug,count"},
            allow_status=frozenset({400, 404}),
        )
        if not response.is_success:
            return []
        payload = response.json()
        return payload if isinstance(payload, list) else []

    async def fetch_media(self, media_id: int) -> dict[str, Any] | None:
        """Fetch one attachment's metadata, or ``None`` when unavailable."""
        if not media_id:
            return None
        response = await self._request(
            "GET",
            f"/wp-json/wp/v2/media/{media_id}",
            params={"_fields": "id,source_url,alt_text,mime_type,media_details,title"},
            allow_status=frozenset({404, 401, 403}),
        )
        if not response.is_success:
            return None
        return response.json()

    async def fetch_page_html(
        self, url: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> tuple[str | None, dict[str, str]]:
        """Fetch a rendered course page, the only source of price data.

        Conditional headers are sent when known so that an unchanged page costs a
        304 rather than a full download.

        Returns:
            ``(html, validators)``. ``html`` is ``None`` on 304 Not Modified;
            ``validators`` carries the ``ETag`` / ``Last-Modified`` to store for
            next time.
        """
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        # Product URLs from the API are absolute; make relative ones absolute.
        target = url if url.startswith("http") else urljoin(self._base + "/", url)
        response = await self._request(
            "GET", target, headers=headers or None, allow_status=frozenset({404, 410})
        )

        validators = {
            key: response.headers[key]
            for key in ("ETag", "Last-Modified")
            if key in response.headers
        }
        if response.status_code == 304:
            return None, validators
        if not response.is_success:
            return None, validators
        return response.text, validators


def _parse_retry_after(response: httpx.Response) -> float | None:
    """Parse a ``Retry-After`` header expressed in seconds."""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        # The HTTP-date form is rare here and safely handled by our own backoff.
        return None
