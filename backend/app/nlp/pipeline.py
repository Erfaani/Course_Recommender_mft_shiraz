"""Course enrichment pipeline.

Takes a raw upstream payload plus the rendered page HTML and produces a fully
populated :class:`CourseDraft`: cleaned text, keywords, skills, difficulty,
prices, schedule and an embedding-ready document.

Runs entirely locally — hazm and sentence-transformers, no external service.
Every stage is pure and side-effect free, so the whole pipeline is testable on a
fixture without a database or network.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import structlog

from app.domain.enums import (
    CourseFormat,
    DeliveryMode,
    DifficultyLevel,
)
from app.nlp.persian import (
    PERSIAN_STOP_WORDS,
    contains_term,
    normalize,
    tokenize,
)
from app.recommender.taxonomy import INTEREST_KEYWORDS
from app.sync import extractors

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class CourseDraft:
    """Fully enriched course data, ready to be written to the database."""

    wp_post_id: int
    slug: str
    url: str
    title_fa: str
    summary: str | None = None
    description_html: str | None = None
    description_text: str | None = None

    learning_objectives: list[str] = field(default_factory=list)
    prerequisites: list[str] = field(default_factory=list)
    target_audience: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    skill_names: list[str] = field(default_factory=list)

    has_prerequisites: bool | None = None
    difficulty: DifficultyLevel = DifficultyLevel.BEGINNER
    difficulty_confidence: float = 0.0
    course_format: CourseFormat = CourseFormat.COURSE
    delivery_mode: DeliveryMode = DeliveryMode.UNKNOWN

    duration_hours: float | None = None
    duration_weeks: float | None = None
    sessions_count: int | None = None
    session_length_hours: float | None = None

    min_age: int | None = None
    max_age: int | None = None

    price_toman: Decimal | None = None
    sale_price_toman: Decimal | None = None
    is_free: bool = False

    instructor_name: str | None = None
    provides_certificate: bool | None = None
    certificate_name: str | None = None

    wp_category_ids: list[int] = field(default_factory=list)
    wp_tag_ids: list[int] = field(default_factory=list)
    featured_media_id: int | None = None

    schedules: list[dict[str, Any]] = field(default_factory=list)
    wp_modified_at: datetime | None = None
    upstream_status: str = "publish"
    raw_payload: dict[str, Any] = field(default_factory=dict)

    #: Field-level confidences, surfaced in the admin curation UI.
    confidences: dict[str, float] = field(default_factory=dict)
    #: Non-fatal problems noted while enriching this course.
    warnings: list[str] = field(default_factory=list)

    def content_hash(self) -> str:
        """Digest of the semantically meaningful fields.

        Used to skip database writes and re-embedding when a sync finds nothing
        changed. Deliberately excludes volatile presentation details (view
        counters, image CDN query strings) so cosmetic upstream churn does not
        trigger needless work.
        """
        material = "␟".join(
            [
                self.title_fa,
                self.summary or "",
                self.description_text or "",
                str(self.price_toman or ""),
                str(self.sale_price_toman or ""),
                self.difficulty.value,
                self.delivery_mode.value,
                str(self.duration_hours or ""),
                "|".join(sorted(self.learning_objectives)),
                "|".join(sorted(self.prerequisites)),
                "|".join(str(c) for c in sorted(self.wp_category_ids)),
                "|".join(str(t) for t in sorted(self.wp_tag_ids)),
            ]
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ keywords

# Inverse-document-frequency needs a corpus. Rather than maintain one, we rely on
# a curated stop list plus the domain vocabulary: terms that appear in the
# interest taxonomy are known to be discriminative for this catalogue, so a hit
# there is weighted far above raw frequency.
_DOMAIN_VOCABULARY: frozenset[str] = frozenset(
    normalize(term, keep_newlines=False)
    for terms in INTEREST_KEYWORDS.values()
    for term in terms
)

# Latin technology tokens worth keeping even when short ("SQL", "AI", "C#").
_LATIN_TOKEN_RE = re.compile(r"^[a-z][a-z0-9+#.]{1,19}$", re.IGNORECASE)


def extract_keywords(
    title: str, text: str, *, limit: int = 20
) -> list[str]:
    """Extract discriminative keywords from a course.

    Scoring, highest first:

    1. Terms in the domain vocabulary — known-discriminative for this catalogue.
    2. Terms appearing in the title, which is the most information-dense field.
    3. Frequency in the body, damped logarithmically so a repeated marketing
       phrase cannot dominate.
    """
    title_tokens = set(tokenize(title))
    body_tokens = tokenize(text)
    if not title_tokens and not body_tokens:
        return []

    frequencies = Counter(body_tokens)
    scores: dict[str, float] = {}

    for token, count in frequencies.items():
        if token in PERSIAN_STOP_WORDS:
            continue
        if len(token) < 3 and not _LATIN_TOKEN_RE.match(token):
            continue

        score = 1.0 + math.log1p(count)
        if token in _DOMAIN_VOCABULARY:
            score *= 3.0
        if token in title_tokens:
            score *= 2.5
        scores[token] = score

    # Title tokens absent from the body still matter.
    for token in title_tokens:
        if token not in scores and len(token) >= 3:
            scores[token] = 2.5 * (3.0 if token in _DOMAIN_VOCABULARY else 1.0)

    # Multi-word domain phrases ("هوش مصنوعی") are lost by unigram tokenisation,
    # so match them against the raw text directly.
    haystack = normalize(f"{title} {text}", keep_newlines=False)
    for phrase in _DOMAIN_VOCABULARY:
        if " " in phrase and contains_term(haystack, phrase):
            scores[phrase] = scores.get(phrase, 0.0) + 6.0

    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    return [token for token, _ in ranked[:limit]]


def extract_skills(title: str, text: str, keywords: list[str]) -> list[str]:
    """Identify teachable skills mentioned by a course.

    Restricted to the curated domain vocabulary. A generic noun-phrase extractor
    would produce plausible-looking noise ("مهارت ارتباطی مؤثر") that then
    pollutes similarity scoring and the admin's skill list.

    Matching is whole-word via :func:`contains_term`. A plain substring test
    tagged tax courses with "کالی" (Kali Linux) because the letters occur inside
    unrelated Persian words.
    """
    haystack = normalize(f"{title}\n{text}", keep_newlines=False)
    found: list[str] = []
    # Longest first, so a specific phrase claims the match before its head word.
    for phrase in sorted(_DOMAIN_VOCABULARY, key=len, reverse=True):
        if len(phrase) < 3:
            continue
        if not contains_term(haystack, phrase):
            continue
        # Skip a term already covered by a longer matched phrase, so
        # "یادگیری ماشین" does not also yield "یادگیری".
        if any(phrase != existing and phrase in existing for existing in found):
            continue
        found.append(phrase)

    # Keywords that are themselves vocabulary terms are skills too.
    for keyword in keywords:
        if keyword in _DOMAIN_VOCABULARY and keyword not in found:
            found.append(keyword)
    return found[:15]


# ------------------------------------------------------------------ schedule

# Persian weekday names -> ISO weekday numbers (Monday = 1).
_WEEKDAYS_FA: dict[str, int] = {
    "شنبه": 6, "یکشنبه": 7, "یک شنبه": 7, "دوشنبه": 1, "دو شنبه": 1,
    "سه شنبه": 2, "سه‌شنبه": 2, "چهارشنبه": 3, "چهار شنبه": 3,
    "پنجشنبه": 4, "پنج شنبه": 4, "پنج‌شنبه": 4, "جمعه": 5,
}

_TIME_RANGE_RE = re.compile(
    r"(?:ساعت\s*)?([\d]{1,2})(?::([\d]{2}))?\s*(?:تا|الی|-|–)\s*([\d]{1,2})(?::([\d]{2}))?"
)

# Jalali months, for parsing published start dates.
_JALALI_MONTHS: dict[str, int] = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5,
    "شهریور": 6, "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10,
    "بهمن": 11, "اسفند": 12,
}
# Day must be 1-31 (a leading zero is allowed, "0" alone is not) and the year,
# when present, must be a plausible Jalali year. Validation caught the looser
# form matching "0 دی" out of page furniture and producing a bogus start date.
_JALALI_DATE_RE = re.compile(
    r"\b(0?[1-9]|[12][0-9]|3[01])\s*"
    r"(" + "|".join(_JALALI_MONTHS) + r")"
    r"(?:\s*(1[34][0-9]{2}))?\b"
)


def extract_schedule(text: str) -> list[dict[str, Any]]:
    """Extract cohort schedule details from prose.

    Returns at most one schedule entry. The institute publishes a single upcoming
    cohort per product page, and each cohort is a separate product upstream, so
    multiple entries per course would be spurious.
    """
    haystack = normalize(text, keep_newlines=False)
    if not haystack:
        return []

    weekdays = sorted(
        {iso for name, iso in _WEEKDAYS_FA.items() if name in haystack}
    )
    start_time = end_time = None
    weekly_hours: float | None = None

    match = _TIME_RANGE_RE.search(haystack)
    if match:
        start_hour, start_min, end_hour, end_min = match.groups()
        try:
            sh, eh = int(start_hour), int(end_hour)
            sm, em = int(start_min or 0), int(end_min or 0)
            if 0 <= sh <= 23 and 0 <= eh <= 23 and 0 <= sm < 60 and 0 <= em < 60:
                start_time = f"{sh:02d}:{sm:02d}"
                end_time = f"{eh:02d}:{em:02d}"
                span = (eh + em / 60) - (sh + sm / 60)
                if 0 < span <= 12:
                    weekly_hours = round(span * max(1, len(weekdays)), 2)
        except ValueError:
            pass

    start_jalali = None
    start_gregorian: date | None = None
    date_match = _JALALI_DATE_RE.search(haystack)
    if date_match:
        day, month_name, year = date_match.groups()
        start_jalali = date_match.group(0)
        start_gregorian = _jalali_to_gregorian(
            int(year) if year else None, _JALALI_MONTHS[month_name], int(day)
        )

    if not (weekdays or start_time or start_jalali):
        return []

    return [
        {
            "weekdays": weekdays,
            "start_time": start_time,
            "end_time": end_time,
            "weekly_hours": weekly_hours,
            "start_date_jalali": start_jalali,
            "start_date": start_gregorian,
            "raw_text": haystack[:500],
        }
    ]


def _jalali_to_gregorian(year: int | None, month: int, day: int) -> date | None:
    """Convert a Jalali date to Gregorian, returning ``None`` when incomplete.

    Uses ``jdatetime`` when installed. The conversion is deliberately skipped
    rather than approximated when the year is absent — a start date wrong by a
    year is worse than no start date, and the original Jalali string is retained
    verbatim either way.
    """
    if year is None or not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    try:
        import jdatetime  # type: ignore[import-not-found]

        return jdatetime.date(year, month, day).togregorian()
    except Exception:  # pragma: no cover - optional dependency
        return None


# ------------------------------------------------------------------ pipeline


def build_draft(
    payload: dict[str, Any],
    *,
    page_html: str | None = None,
    base_url: str = "",
) -> CourseDraft:
    """Enrich one upstream product payload into a :class:`CourseDraft`.

    Args:
        payload: A ``wp/v2/product`` item.
        page_html: Rendered product page. Required for price extraction, since
            no REST endpoint on this site exposes prices.
        base_url: Site base, used to absolutise a relative permalink.

    Returns:
        A populated draft. Fields that could not be determined are left ``None``
        and recorded in ``warnings``, never guessed.
    """
    wp_post_id = int(payload.get("id") or 0)
    title = extractors.clean_rendered_field(
        (payload.get("title") or {}).get("rendered", "")
    )
    slug = payload.get("slug") or f"course-{wp_post_id}"
    url = payload.get("link") or f"{base_url.rstrip('/')}/product/{slug}/"

    description_html = (payload.get("content") or {}).get("rendered", "") or ""
    body_text = extractors.html_to_text(description_html)
    page_text = extractors.html_to_text(page_html) if page_html else ""

    # Prefer the API's content field: it is the authored course body, free of the
    # theme chrome that surrounds it on the rendered page. Fall back to the page
    # when the API body is too thin to extract from.
    text = body_text if len(body_text) >= 200 else (page_text or body_text)

    summary = extractors.clean_rendered_field(
        (payload.get("excerpt") or {}).get("rendered", "")
    ) or None

    draft = CourseDraft(
        wp_post_id=wp_post_id,
        slug=slug,
        url=url,
        title_fa=title or f"دوره {wp_post_id}",
        summary=summary,
        description_html=description_html or None,
        description_text=text or None,
        wp_category_ids=[int(c) for c in (payload.get("product_cat") or [])],
        wp_tag_ids=[int(t) for t in (payload.get("product_tag") or [])],
        featured_media_id=int(payload.get("featured_media") or 0) or None,
        upstream_status=payload.get("status") or "publish",
        wp_modified_at=_parse_iso(payload.get("modified_gmt")),
        raw_payload=payload,
    )

    # --- price (page HTML only) -------------------------------------------
    if page_html:
        price = extractors.extract_price(page_html, text_fallback=page_text)
        draft.price_toman = price.price_toman
        draft.sale_price_toman = price.sale_price_toman
        draft.is_free = price.is_free
        draft.confidences["price"] = price.confidence
        if price.price_toman is None and not price.is_free:
            draft.warnings.append("price_not_found")
    else:
        draft.warnings.append("price_unavailable_no_html")

    # --- prerequisites, then difficulty (which depends on them) -----------
    prerequisites = extractors.extract_prerequisites(text)
    draft.prerequisites = prerequisites.items
    draft.has_prerequisites = prerequisites.has_prerequisites
    draft.confidences["prerequisites"] = prerequisites.confidence

    difficulty = extractors.extract_difficulty(
        title, text, has_prerequisites=prerequisites.has_prerequisites
    )
    draft.difficulty = difficulty.value or DifficultyLevel.BEGINNER
    draft.difficulty_confidence = difficulty.confidence
    if difficulty.confidence == 0.0:
        draft.warnings.append("difficulty_defaulted")

    # --- duration --------------------------------------------------------
    duration = extractors.extract_duration(text)
    draft.duration_hours = duration.total_hours
    draft.duration_weeks = duration.weeks
    draft.sessions_count = duration.sessions
    draft.session_length_hours = duration.session_hours
    draft.confidences["duration"] = duration.confidence
    if duration.total_hours is None:
        # Expected for ~93% of this catalogue; recorded so the admin dashboard
        # can rank courses needing curation.
        draft.warnings.append("duration_unknown")

    # --- remaining attributes --------------------------------------------
    delivery = extractors.extract_delivery_mode(title, text)
    draft.delivery_mode = delivery.value or DeliveryMode.UNKNOWN
    draft.confidences["delivery_mode"] = delivery.confidence

    draft.learning_objectives = extractors.extract_learning_objectives(text)
    draft.target_audience = extractors.extract_target_audience(text)
    draft.min_age, draft.max_age = extractors.extract_age_range(text)

    certificate_flag, certificate_name = extractors.extract_certificate(text)
    draft.provides_certificate = certificate_flag
    draft.certificate_name = certificate_name

    instructor = extractors.extract_instructor(text)
    draft.instructor_name = instructor.value
    draft.confidences["instructor"] = instructor.confidence

    draft.keywords = extract_keywords(title, text)
    draft.skill_names = extract_skills(title, text, draft.keywords)
    draft.schedules = extract_schedule(text)

    return draft


def apply_category_context(
    draft: CourseDraft, category_names: list[str], *, archived: bool
) -> None:
    """Apply category-derived attributes that need the resolved category names.

    Runs after categories are resolved to local rows, because the offering format
    ("ورکشاپ", "سمینار") is signalled by category as well as title, and archived
    status is a property of the category, not the course text.
    """
    draft.course_format = extractors.extract_course_format(draft.title_fa, category_names)
    if archived:
        draft.warnings.append("archived_category")


def _parse_iso(value: str | None) -> datetime | None:
    """Parse a WordPress UTC timestamp (``modified_gmt``) into an aware datetime."""
    if not value:
        return None
    from datetime import UTC

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
