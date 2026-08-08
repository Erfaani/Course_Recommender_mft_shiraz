"""Recover structured course metadata from Persian HTML and prose.

Why this module carries so much weight
--------------------------------------
An audit of the institute's WordPress install (see
``docs/wordpress-integration.md``) established that courses are WooCommerce
``product`` posts and that **almost nothing is structurally available**:

* ``wp/v2/product`` exposes title, slug, categories, tags and content — and no
  price, duration, prerequisite or instructor fields.
* ``wc/store/v1/products`` — which would carry prices — currently returns
  HTTP 500 on the live site.
* Course pages contain no JSON-LD ``Course`` block.

So price comes from the rendered page's WooCommerce markup, and everything else
is recovered from Persian prose. Each extractor therefore returns a *confidence*
alongside its value, and returns ``None`` rather than guessing. A ``NULL`` in the
database is a truthful "unknown" that the recommender handles explicitly; a
fabricated number would silently corrupt budget and schedule filtering.

Ported from the previous FastAPI build's `app/sync/extractors.py`. This module
makes zero ORM/database calls — it is pure regex + HTML parsing — so the port
is import-path fixes only. Every regex and heuristic here is a fix for a
specific, documented defect found against the live catalogue (see the module
docstrings below); none of them are stylistic choices, and none have been
altered.
"""

from __future__ import annotations

import html as html_module
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Generic, TypeVar

from selectolax.parser import HTMLParser

from common.enums import CourseFormat, DeliveryMode, DifficultyLevel
from engine.nlp.persian import ZWNJ, normalize, parse_persian_decimal, parse_persian_number

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Extracted(Generic[T]):
    """An extracted value with provenance, so low-confidence data is reviewable."""

    value: T | None
    confidence: float = 0.0
    #: Verbatim source snippet, shown to administrators in the curation UI.
    evidence: str | None = None

    @property
    def is_present(self) -> bool:
        return self.value is not None

    @classmethod
    def missing(cls) -> "Extracted[T]":
        return cls(value=None, confidence=0.0)


# ---------------------------------------------------------------------- HTML

# Structural elements that never contain course information; removing them
# before text extraction prevents navigation menus and related-product widgets
# from polluting keywords and embeddings.
_BOILERPLATE_SELECTORS = (
    "script", "style", "noscript", "template", "svg", "iframe",
    "nav", "header", "footer", "form",
    # Related/upsell blocks. Validation found these leaking *other courses'*
    # titles into the text, which then produced keywords like "حسابداری" and
    # "دوخت" on an English-language course. Selectors are broad on purpose
    # because Elementor and WooCommerce each render them differently.
    ".related", ".related-posts", ".related-products",
    ".upsells", ".up-sells", ".cross-sells", ".products",
    "[class*='related']", "[class*='upsell']", "[class*='crosssell']",
    ".woocommerce-tabs .comments", "#comments", ".comment-respond", ".comments-area",
    ".breadcrumb", ".woocommerce-breadcrumb", ".woocommerce-product-rating",
    ".elementor-location-header", ".elementor-location-footer",
    ".elementor-widget-woocommerce-product-related",
    ".menu", ".sidebar", ".widget", ".share", ".social",
    # Countdown/announcement bars that repeat on every product page.
    "[class*='countdown']", "[class*='announcement']", "[class*='notice-bar']",
)

# Text markers that begin trailing page furniture. Selector-based stripping is
# theme-dependent, so text-level truncation is the backstop: everything from the
# first marker onward is discarded.
_TRAILING_SECTION_MARKERS = (
    "موارد مرتبط",
    "محصولات مرتبط",
    "دوره های مرتبط",
    "دوره‌های مرتبط",
    "نقد و بررسی",
    "دیدگاه",
    "نظرات کاربران",
    "اطلاعیه مجتمع فنی",
)


def _truncate_at_trailing_sections(text: str) -> str:
    """Cut text at the earliest trailing-section marker, if any."""
    cut = len(text)
    for marker in _TRAILING_SECTION_MARKERS:
        position = text.find(marker)
        # Require some real content first; a marker at the very start means the
        # page layout put furniture above the description.
        if position > 80:
            cut = min(cut, position)
    return text[:cut]

_BLOCK_TAGS = frozenset(
    {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "td"}
)


def clean_rendered_field(value: str | None) -> str:
    """Decode a WordPress ``*.rendered`` string into display-ready text.

    WordPress returns titles with HTML entities intact — the live catalogue
    yields ``ورکشاپ مانتو دوزی &#8211; ورکشاپ`` — so entities must be decoded
    before the value is stored, or every UI surface shows the raw escape.
    Applied twice because WordPress double-encodes some fields (``&amp;#8211;``).
    """
    if not value:
        return ""
    decoded = html_module.unescape(html_module.unescape(value))
    # Any residual markup (themes inject <span> into titles) is dropped.
    if "<" in decoded:
        decoded = HTMLParser(decoded).text() or decoded
    return normalize(decoded, keep_newlines=False)


def html_to_text(html: str | None) -> str:
    """Convert course HTML into normalised plain text, preserving line structure.

    Block-level boundaries become newlines because the Persian bullet lists that
    encode objectives and prerequisites are only recoverable line-by-line;
    naive tag stripping would merge them into one unparseable paragraph.
    """
    if not html:
        return ""

    tree = HTMLParser(html)
    for selector in _BOILERPLATE_SELECTORS:
        for node in tree.css(selector):
            node.decompose()

    body = tree.body or tree.root
    if body is None:
        return ""

    chunks: list[str] = []
    for node in body.traverse(include_text=True):
        if node.tag == "-text":
            text = node.text(deep=False)
            if text and text.strip():
                chunks.append(text.strip())
        elif node.tag in _BLOCK_TAGS:
            chunks.append("\n")

    text = normalize("".join(f"{c} " if c != "\n" else "\n" for c in chunks))
    return _truncate_at_trailing_sections(text)


def extract_lines(text: str) -> list[str]:
    """Split prose into candidate list items.

    Persian course pages mark bullets with a wide variety of glyphs; each is
    treated as a line boundary so that a single ``<p>`` holding several
    bullet-separated objectives is split correctly.
    """
    bullet_split = re.split(r"[\n•·▪◾▶►✓✔✅❖◆‣⁃−–—]\s*|(?:^|\s)-\s+", text)
    lines: list[str] = []
    for raw in bullet_split:
        line = raw.strip(" \t:;،,.…" + ZWNJ)
        if 2 <= len(line) <= 400:
            lines.append(line)
    return lines


# --------------------------------------------------------------------- price

# WooCommerce renders prices inside .woocommerce-Price-amount, with <del> and
# <ins> wrapping the original and sale price respectively.
_PRICE_AMOUNT_SELECTOR = ".woocommerce-Price-amount, .amount"
_CURRENCY_WORDS = ("تومان", "ريال", "ریال", "تومن")
# Iranian pricing sanity bounds. Below 10,000 the figure is almost always an
# instalment count or a stray number; above 5e9 it is a formatting artefact.
_MIN_PLAUSIBLE_PRICE = 10_000
_MAX_PLAUSIBLE_PRICE = 5_000_000_000


@dataclass(slots=True)
class PriceResult:
    """Regular and sale price in Toman, with the free-course flag."""

    price_toman: Decimal | None = None
    sale_price_toman: Decimal | None = None
    is_free: bool = False
    confidence: float = 0.0
    evidence: str | None = None


def _to_toman(amount: int, unit_text: str) -> int:
    """Convert a figure to Toman, honouring a Rial-denominated page.

    Iranian sites quote either unit; 1 Toman = 10 Rial. Getting this wrong
    inflates every price tenfold and breaks budget filtering entirely.
    """
    if any(rial in unit_text for rial in ("ريال", "ریال")):
        return amount // 10
    return amount


def extract_price(html: str | None, *, text_fallback: str | None = None) -> PriceResult:
    """Extract course pricing from rendered WooCommerce markup.

    Strategy, most to least reliable:

    1. ``<ins>``/``<del>`` pair inside the price element — an explicit sale.
    2. All ``.woocommerce-Price-amount`` values: max is the regular price and
       min the sale price, which is how WooCommerce orders a price range.
    3. A currency-word regex over plain text, for themes that bypass the
       standard markup.

    Returns:
        A :class:`PriceResult`; ``price_toman is None`` means the price could not
        be determined and must be stored as ``NULL``.
    """
    candidates: list[tuple[int, str]] = []
    sale_from_markup: int | None = None
    regular_from_markup: int | None = None

    if html:
        tree = HTMLParser(html)

        # (1) Explicit sale markup.
        for container in tree.css("p.price, span.price, .summary .price"):
            del_node = container.css_first("del")
            ins_node = container.css_first("ins")
            if del_node is not None and ins_node is not None:
                regular_raw = normalize(del_node.text(), keep_newlines=False)
                sale_raw = normalize(ins_node.text(), keep_newlines=False)
                regular = parse_persian_number(regular_raw)
                sale = parse_persian_number(sale_raw)
                if regular and sale:
                    regular_from_markup = _to_toman(regular, regular_raw)
                    sale_from_markup = _to_toman(sale, sale_raw)
                    break

        # (2) Any price amount on the page.
        for node in tree.css(_PRICE_AMOUNT_SELECTOR):
            raw = normalize(node.text(), keep_newlines=False)
            amount = parse_persian_number(raw)
            if amount:
                candidates.append((_to_toman(amount, raw), raw))

        # A page may advertise a free course explicitly.
        page_text = normalize(tree.text() or "", keep_newlines=False)
        if not candidates and re.search(r"\b(رایگان|مجانی|بدون هزینه)\b", page_text):
            return PriceResult(
                price_toman=Decimal(0), is_free=True, confidence=0.75, evidence="رایگان"
            )

    if regular_from_markup and sale_from_markup:
        if _is_plausible(regular_from_markup) and _is_plausible(sale_from_markup):
            return PriceResult(
                price_toman=Decimal(regular_from_markup),
                sale_price_toman=Decimal(sale_from_markup),
                confidence=0.95,
                evidence=f"del={regular_from_markup} ins={sale_from_markup}",
            )

    plausible = [(amount, raw) for amount, raw in candidates if _is_plausible(amount)]
    if plausible:
        amounts = sorted(a for a, _ in plausible)
        regular = amounts[-1]
        sale = amounts[0] if amounts[0] < regular else None
        return PriceResult(
            price_toman=Decimal(regular),
            sale_price_toman=Decimal(sale) if sale is not None else None,
            confidence=0.85 if len(amounts) <= 2 else 0.6,
            evidence=plausible[0][1],
        )

    # (3) Currency-word regex over plain text.
    haystack = normalize(text_fallback or "", keep_newlines=False)
    if haystack:
        pattern = re.compile(
            r"([\d,]{4,}|[۰-۹,]{4,}|(?:\d+\s*(?:میلیون|هزار)(?:\s*و\s*\d+\s*هزار)?))"
            r"\s*(?:" + "|".join(_CURRENCY_WORDS) + r")"
        )
        for match in pattern.finditer(haystack):
            amount = parse_persian_number(match.group(1))
            if amount and _is_plausible(_to_toman(amount, match.group(0))):
                value = _to_toman(amount, match.group(0))
                return PriceResult(
                    price_toman=Decimal(value),
                    confidence=0.55,
                    evidence=match.group(0)[:120],
                )

    return PriceResult()


def _is_plausible(amount: int) -> bool:
    return _MIN_PLAUSIBLE_PRICE <= amount <= _MAX_PLAUSIBLE_PRICE


# ------------------------------------------------------------------ duration


@dataclass(slots=True)
class DurationResult:
    """Course length, decomposed into whichever units the page stated."""

    total_hours: float | None = None
    weeks: float | None = None
    sessions: int | None = None
    session_hours: float | None = None
    confidence: float = 0.0
    evidence: str | None = None


_HOUR_WORDS = r"ساعت"
_SESSION_WORDS = r"(?:جلسه|سشن|سِشن)"
_WEEK_WORDS = r"هفته"
_MONTH_WORDS = r"ماه"
_TERM_WORDS = r"(?:ترم|دوره)"

# Persian is head-final, so the number may precede or follow its unit
# ("۴۰ ساعت" vs "مدت دوره: ۴۰ ساعت"). Both orders are matched.
_NUM = r"([\d.,]+|[۰-۹.,]+|[؀-ۿ]+(?:\s+و\s+[؀-ۿ]+)?)"

_HOURS_RE = re.compile(rf"{_NUM}\s*{_HOUR_WORDS}")
_SESSIONS_RE = re.compile(rf"{_NUM}\s*{_SESSION_WORDS}")
_WEEKS_RE = re.compile(rf"{_NUM}\s*{_WEEK_WORDS}")
_MONTHS_RE = re.compile(rf"{_NUM}\s*{_MONTH_WORDS}")
_TERMS_RE = re.compile(rf"{_NUM}\s*{_TERM_WORDS}")

# Sanity bounds: a single course is not 3 minutes or 5 years long.
_MIN_HOURS, _MAX_HOURS = 1.0, 2000.0
_MAX_SESSIONS = 400


def _first_number(pattern: re.Pattern[str], text: str) -> tuple[float | None, str | None]:
    for match in pattern.finditer(text):
        value = parse_persian_decimal(match.group(1))
        if value and value > 0:
            return value, match.group(0)
    return None, None


def extract_duration(text: str) -> DurationResult:
    """Extract course duration from Persian prose.

    Resolves the three common phrasings, in order of directness:

    1. Total hours stated outright: "مدت دوره: ۴۰ ساعت".
    2. Sessions x hours-per-session: "۱۰ جلسه ۳ ساعته" -> 30 hours.
    3. Calendar span only: "۸ هفته", from which hours are *not* inferred —
       weekly intensity is unknowable, so ``total_hours`` stays ``None``.
    """
    haystack = normalize(text, keep_newlines=False)
    if not haystack:
        return DurationResult()

    hours, hours_evidence = _first_number(_HOURS_RE, haystack)
    sessions_raw, sessions_evidence = _first_number(_SESSIONS_RE, haystack)
    weeks, _ = _first_number(_WEEKS_RE, haystack)
    months, _ = _first_number(_MONTHS_RE, haystack)

    sessions = int(sessions_raw) if sessions_raw and sessions_raw <= _MAX_SESSIONS else None
    if weeks is None and months:
        weeks = months * 4.345  # Mean weeks per month.

    # Case 2: both a session count and an hour figure appear. Decide whether the
    # hour figure is per-session or the total by testing which reading is
    # internally consistent.
    if sessions and hours:
        if hours <= 12:  # A per-session length; no course has a 12h+ session.
            total = sessions * hours
            if _MIN_HOURS <= total <= _MAX_HOURS:
                return DurationResult(
                    total_hours=total,
                    weeks=weeks,
                    sessions=sessions,
                    session_hours=hours,
                    confidence=0.85,
                    evidence=f"{sessions_evidence} / {hours_evidence}",
                )
        if _MIN_HOURS <= hours <= _MAX_HOURS:
            return DurationResult(
                total_hours=hours,
                weeks=weeks,
                sessions=sessions,
                session_hours=round(hours / sessions, 2) if sessions else None,
                confidence=0.8,
                evidence=hours_evidence,
            )

    # Case 1: hours only.
    if hours and _MIN_HOURS <= hours <= _MAX_HOURS:
        return DurationResult(
            total_hours=hours, weeks=weeks, confidence=0.75, evidence=hours_evidence
        )

    # Case 3: structure without a defensible hour total.
    if sessions:
        return DurationResult(
            sessions=sessions, weeks=weeks, confidence=0.5, evidence=sessions_evidence
        )
    if weeks:
        return DurationResult(weeks=weeks, confidence=0.4)

    return DurationResult()


# -------------------------------------------------------------- prerequisites

_PREREQ_HEADINGS = (
    "پیش نیاز", f"پیش{ZWNJ}نیاز", "پیشنیاز", "پیش نیازها", f"پیش{ZWNJ}نیازها",
    "شرایط شرکت", "شرایط ثبت نام", "مخاطبان", "پیش دانسته",
)
# Phrases that explicitly deny any prerequisite. Detecting these lets the system
# assert has_prerequisites=False, which is a genuine selling point for beginners
# and materially changes the recommendation explanation.
_NO_PREREQ_PATTERNS = (
    r"بدون\s*(?:هیچ\s*)?پیش\s*نیاز",
    rf"بدون\s*(?:هیچ\s*)?پیش{ZWNJ}?نیاز",
    r"پیش\s*نیاز(?:ی)?\s*(?:خاص\s*)?(?:ندارد|نیاز نیست|لازم نیست|نمی\s*باشد)",
    rf"پیش{ZWNJ}?نیاز(?:ی)?\s*(?:خاص\s*)?(?:ندارد|لازم نیست)",
    r"از\s*(?:صفر|پایه|مبتدی)\s*(?:شروع|آغاز)",
    r"نیاز\s*به\s*(?:دانش|تجربه)\s*(?:قبلی\s*)?(?:ندارد|نیست)",
    r"برای\s*(?:همه|تمام)\s*(?:افراد|سطوح)",
)
_NO_PREREQ_RE = re.compile("|".join(_NO_PREREQ_PATTERNS))


@dataclass(slots=True)
class PrerequisiteResult:
    """Prerequisites, with an explicit tri-state presence flag."""

    items: list[str] = field(default_factory=list)
    #: ``True`` = required, ``False`` = explicitly none, ``None`` = page silent.
    has_prerequisites: bool | None = None
    confidence: float = 0.0


def extract_prerequisites(text: str) -> PrerequisiteResult:
    """Extract prerequisites, distinguishing "none required" from "not stated".

    The tri-state result matters: a course that *states* it needs no background
    is strongly recommendable to a "بدون تجربه" user and can be explained as
    such, whereas a silent page warrants no claim either way.
    """
    haystack = normalize(text)
    if not haystack:
        return PrerequisiteResult()

    if _NO_PREREQ_RE.search(haystack):
        return PrerequisiteResult(items=[], has_prerequisites=False, confidence=0.85)

    items = _collect_section_items(haystack, _PREREQ_HEADINGS)
    if items:
        return PrerequisiteResult(items=items, has_prerequisites=True, confidence=0.7)

    return PrerequisiteResult()


# ------------------------------------------------------------ learning goals

_OBJECTIVE_HEADINGS = (
    "اهداف دوره", "اهداف آموزشی", "هدف دوره", "اهداف", "سرفصل", "سرفصل ها",
    f"سرفصل{ZWNJ}ها", "محتوای دوره", "چه چیزی یاد می گیرید", "دستاورد",
    "دستاوردها", "مهارت های کسب شده", "پس از این دوره", "در این دوره",
    "آنچه خواهید آموخت", "توانایی ها",
)
_AUDIENCE_HEADINGS = (
    "مخاطبان", "مخاطب دوره", "این دوره برای چه کسانی", "مناسب برای",
    "گروه هدف", "چه کسانی",
)

# Verb endings that mark a Persian sentence as an learning outcome
# ("...را یاد می‌گیرید", "...خواهید آموخت", "آشنایی با...").
_OUTCOME_MARKERS = re.compile(
    r"(?:یاد\s*(?:می|خواهید)|خواهید\s*(?:آموخت|توانست|شد)|آشنایی\s*با|"
    r"تسلط\s*(?:بر|به)|توانایی\s*|قادر\s*خواهید|می\s*آموزید|فرا\s*می\s*گیرید|"
    r"مسلط\s*(?:می|خواهید)|اصول\s*|مبانی\s*|روش\s*های\s*|تکنیک\s*های\s*)"
)


# Lines that survive section detection but are not objectives. Live pages mix
# rhetorical headings ("در این ورکشاپ چه می‌آموزید؟"), marketing slogans
# ("خلاقیتت را زنده کن!") and contact blocks into the same bullet lists.
_NOT_AN_OBJECTIVE = re.compile(
    r"[?؟]\s*$"                                    # Rhetorical question.
    r"|^\s*(?:📍|📞|🌐|☎|✉|📱|🎓|💰|🔗)"            # Contact / logistics line.
    r"|(?:www\.|https?://|@[\w.]+)"                # URL or handle.
    r"|\d{7,}"                                     # Phone number.
    r"|(?:ثبت\s*نام|تماس|شماره\s*تماس|آدرس|هزینه|شهریه|تخفیف|ظرفیت\s*محدود)"
    r"|(?:همین\s*(?:حالا|امروز)|فرصت\s*را|از\s*دست\s*نده|منتظر\s*شما)"  # CTA.
    r"|!\s*$"                                      # Exclamatory slogan.
)


def _is_plausible_objective(line: str) -> bool:
    """Whether a candidate line reads as a learning objective."""
    if not 8 <= len(line) <= 200:
        return False
    if _NOT_AN_OBJECTIVE.search(line):
        return False
    # A "sentence" of one word is a stray fragment; 30+ words is a paragraph of
    # marketing prose rather than a discrete objective.
    word_count = len(line.split())
    return 2 <= word_count <= 30


def extract_learning_objectives(text: str, *, limit: int = 12) -> list[str]:
    """Extract learning objectives from headed sections, then from outcome verbs.

    Headed sections are preferred because they are authored as lists. When a page
    has none, sentences carrying outcome markers are used, which recovers
    objectives from the narrative prose style common on this site. Both paths are
    filtered through :func:`_is_plausible_objective` so that slogans, contact
    details and rhetorical headings do not reach the user as "what you'll learn".
    """
    haystack = normalize(text)
    if not haystack:
        return []

    items = [
        line
        for line in _collect_section_items(haystack, _OBJECTIVE_HEADINGS, limit=limit * 2)
        if _is_plausible_objective(line)
    ]
    if items:
        return items[:limit]

    # Fall back to outcome-marked sentences.
    found: list[str] = []
    for line in extract_lines(haystack):
        if _is_plausible_objective(line) and _OUTCOME_MARKERS.search(line):
            found.append(line)
        if len(found) >= limit:
            break
    return _dedupe(found)


def extract_target_audience(text: str, *, limit: int = 8) -> list[str]:
    """Extract the stated target audience, if the page declares one."""
    return _collect_section_items(normalize(text), _AUDIENCE_HEADINGS, limit=limit)


def _collect_section_items(
    text: str, headings: tuple[str, ...], *, limit: int = 12
) -> list[str]:
    """Collect list items appearing under any of ``headings``.

    A section is taken to run from its heading up to the next heading-like line
    or a blank-line break, whichever comes first. Persian pages rarely use real
    ``<h*>`` tags for these, so this operates on normalised text.
    """
    lowered = text
    collected: list[str] = []

    for heading in headings:
        for match in re.finditer(re.escape(heading), lowered):
            tail = lowered[match.end() : match.end() + 1600]
            # Stop at the next section heading so we do not absorb the whole page.
            stop = _find_next_heading(tail)
            segment = tail[:stop]
            for line in extract_lines(segment):
                # Skip the residue of the heading line itself and prose that is
                # plainly not a list item.
                if len(line) < 6 or len(line) > 250:
                    continue
                if any(line.startswith(h) for h in headings):
                    continue
                collected.append(line)
                if len(collected) >= limit * 2:
                    break
        if collected:
            break

    return _dedupe(collected)[:limit]


def _find_next_heading(text: str) -> int:
    """Offset of the next section heading in ``text``, or its full length.

    Considers headings of *every* known section type, not just the one being
    collected, so that an objectives list stops cleanly at a following
    "پیش‌نیازها" heading instead of swallowing it.
    """
    positions = [
        text.find(h) for h in (*_OBJECTIVE_HEADINGS, *_PREREQ_HEADINGS, *_AUDIENCE_HEADINGS)
    ]
    # Ignore a heading at offset 0: that is the one we just matched.
    valid = [p for p in positions if p > 20]
    blank = text.find("\n\n")
    if blank > 20:
        valid.append(blank)
    return min(valid) if valid else len(text)


def _dedupe(items: list[str]) -> list[str]:
    """Order-preserving de-duplication, insensitive to trailing punctuation."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = re.sub(r"[\s.،,:;]+", "", item)
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


# --------------------------------------------------------------- difficulty

# Explicit level declarations, checked before any heuristic.
#
# Deliberately EXCLUDED from the ADVANCED pattern: bare "تخصصی" and "حرفه‌ای".
# Validation against the live catalogue showed these are marketing adjectives
# describing course *quality*, not required student level — "آموزش تخصصی دوخت
# مانتو" and "تکنیک‌های حرفه‌ای" appear on absolute-beginner sewing workshops.
# Matching them tagged entry-level courses as ADVANCED, which would have hidden
# them from the "بدون تجربه" users they are actually aimed at. They only count
# when explicitly qualified as a level ("سطح حرفه‌ای").
_LEVEL_PATTERNS: tuple[tuple[re.Pattern[str], DifficultyLevel], ...] = (
    (
        re.compile(r"سطح\s*(?:صفر|مقدماتی\s*صفر)|از\s*(?:صفر|هیچ)|بدون\s*(?:هیچ\s*)?تجربه"),
        DifficultyLevel.NONE,
    ),
    (
        re.compile(
            r"(?:سطح\s*)?پیشرفته|فوق\s*پیشرفته|سطح\s*(?:حرفه\s*ای|تخصصی)"
            r"|\badvanced\b|\bexpert\b",
            re.I,
        ),
        DifficultyLevel.ADVANCED,
    ),
    (
        re.compile(r"(?:سطح\s*)?متوسط|میانی|\bintermediate\b", re.I),
        DifficultyLevel.INTERMEDIATE,
    ),
    (
        re.compile(
            r"(?:سطح\s*)?(?:مبتدی|مقدماتی|پایه|ابتدایی)"
            r"|\bbeginner\b|\bbasic\b|\bfundamental",
            re.I,
        ),
        DifficultyLevel.BEGINNER,
    ),
)


# A course advertising a *range* of levels starts at the bottom of that range
# and is therefore open to newcomers. Validation found this construction on
# beginner workshops — "دوخت‌های پایه و پیشرفته", "مهارت‌های پایه و پیشرفته" —
# where it describes curriculum coverage, not an entry requirement. Read
# literally, the word "پیشرفته" in these sentences would exclude the very
# beginners the course is designed for.
_LEVEL_RANGE_RE = re.compile(
    r"(?:پایه|مقدماتی|مبتدی|صفر|ابتدایی)\s*(?:و|تا|الی|‌تا)\s*"
    r"(?:پیشرفته|حرفه\s*ای|پیشرفته\s*ترین|صد|تخصصی)"
    r"|از\s*(?:صفر|پایه|مبتدی)\s*(?:تا|الی)\s*(?:صد|پیشرفته|حرفه\s*ای|تخصصی)"
    r"|(?:beginner|basic)\s*(?:to|-)\s*advanced",
    re.I,
)

# In the body, a bare level adjective is unreliable — it usually modifies a
# technique or skill ("تکنیک‌های پیشرفته"). Only an explicit level *declaration*
# is trusted outside the title.
_EXPLICIT_LEVEL_DECLARATION = re.compile(
    r"(?:سطح|سطح\s*دوره|مقطع|درجه)\s*[:：\-–]?\s*"
    r"(پیشرفته|متوسط|میانی|مبتدی|مقدماتی|پایه|ابتدایی|حرفه\s*ای|تخصصی|صفر)"
    r"|(?:دوره|کلاس|ورکشاپ)\s*(پیشرفته|متوسط|مقدماتی|مبتدی)\b"
    r"|\blevel\s*[:：\-–]?\s*(advanced|intermediate|beginner|basic)\b",
    re.I,
)

_DECLARED_LEVEL_MAP: tuple[tuple[re.Pattern[str], DifficultyLevel], ...] = (
    (re.compile(r"صفر", re.I), DifficultyLevel.NONE),
    (re.compile(r"پیشرفته|حرفه|تخصصی|advanced", re.I), DifficultyLevel.ADVANCED),
    (re.compile(r"متوسط|میانی|intermediate", re.I), DifficultyLevel.INTERMEDIATE),
    (re.compile(r"مبتدی|مقدماتی|پایه|ابتدایی|beginner|basic", re.I), DifficultyLevel.BEGINNER),
)


def extract_difficulty(
    title: str, text: str, *, has_prerequisites: bool | None = None
) -> Extracted[DifficultyLevel]:
    """Infer the *entry level* a course requires — not the depth it reaches.

    That distinction is the whole difficulty problem in a course catalogue, and
    getting it backwards is costly: an entry-level course mislabelled ADVANCED
    is filtered away from the beginners it was written for.

    Precedence, highest first:

    1. **Level range** ("پایه تا پیشرفته"): the course spans levels, so it
       accepts beginners regardless of the advanced material it also covers.
    2. **Explicit level word in the title** — the strongest positive signal,
       since institutes name courses "پایتون پیشرفته" deliberately.
    3. **Explicit level declaration in the body** ("سطح: متوسط"). A bare
       adjective in prose is ignored; it almost always modifies a technique.
    4. **The prerequisite signal**: a course stating it needs no background is
       beginner-facing; one listing prerequisites is at least intermediate.

    Defaults to ``BEGINNER`` at zero confidence when nothing is found, because
    this catalogue is predominantly entry-level. The zero confidence marks the
    value as a fallback rather than a finding, and the admin dashboard surfaces
    these rows for curation.
    """
    title_norm = normalize(title, keep_newlines=False)
    body = normalize(text, keep_newlines=False)

    # (1) A stated range beats everything: it is explicit about accessibility.
    range_match = _LEVEL_RANGE_RE.search(f"{title_norm}\n{body}")
    if range_match:
        return Extracted(
            DifficultyLevel.BEGINNER, confidence=0.8, evidence=range_match.group(0)
        )

    # (2) Explicit level in the title.
    for pattern, level in _LEVEL_PATTERNS:
        match = pattern.search(title_norm)
        if match:
            return Extracted(level, confidence=0.9, evidence=match.group(0))

    # (3) Explicit level declaration in the body.
    declaration = _EXPLICIT_LEVEL_DECLARATION.search(body)
    if declaration:
        declared = next(g for g in declaration.groups() if g)
        for pattern, level in _DECLARED_LEVEL_MAP:
            if pattern.search(declared):
                return Extracted(level, confidence=0.7, evidence=declaration.group(0))

    # (4) Infer from the prerequisite signal.
    if has_prerequisites is False:
        return Extracted(DifficultyLevel.BEGINNER, confidence=0.5, evidence="no prerequisites")
    if has_prerequisites is True:
        return Extracted(
            DifficultyLevel.INTERMEDIATE, confidence=0.45, evidence="has prerequisites"
        )

    return Extracted(DifficultyLevel.BEGINNER, confidence=0.0)


# ------------------------------------------------------- delivery and format

# The word "آنلاین" is a false-friend on this site. Validation against live
# course pages found it appearing *only* in commerce and topic contexts —
# "ثبت‌نام آنلاین" (online enrolment), "بازاریابی آنلاین" (online marketing as a
# subject) — on workshops whose pages also state a physical venue. Matching it
# naively labelled in-person workshops as online, the single most damaging
# metadata error possible here, because delivery mode is a hard filter.
#
# These contexts are therefore excised before any delivery matching runs.
_ONLINE_FALSE_FRIENDS = re.compile(
    r"(?:ثبت\s*نام|ثبتنام|پرداخت|خرید|رزرو|فروش|پشتیبانی|مشاوره|مشاوره\s*رایگان"
    r"|بازاریابی|تبلیغات|کسب\s*و\s*کار|فروشگاه|بانکداری|دیجیتال\s*مارکتینگ"
    r"|شبکه\s*های\s*اجتماعی|درخواست)\s*"
    r"(?:ی\s*)?آنلاین",
    re.I,
)

# Delivery-mode assertions: the mode word must sit in a teaching context, not
# stand alone.
_ONLINE_RE = re.compile(
    r"(?:برگزاری|کلاس|کلاس\s*ها|دوره|آموزش|تدریس|جلسات|شیوه|به\s*صورت|بصورت)\s*"
    r"(?:ی\s*)?(?:آنلاین|آنلاين|مجازی|غیر\s*حضوری|اینترنتی)"
    r"|(?:آنلاین|مجازی|غیر\s*حضوری)\s*(?:برگزار|است|می\s*باشد)"
    r"|وبینار|\bwebinar\b|اسکای\s*روم|ادوبی\s*کانکت|\badobe\s*connect\b"
    r"|بیگ\s*بلو\s*باتن|\bbig\s*blue\s*button\b|لایو\s*آنلاین",
    re.I,
)
# A stated street address or venue is the strongest in-person evidence there is,
# and is how this institute actually signals it ("📍 محل برگزاری ورکشاپ: ...").
_IN_PERSON_RE = re.compile(
    r"حضوری|در\s*محل|\bin[- ]person\b"
    r"|محل\s*برگزاری|مکان\s*برگزاری|آدرس\s*(?:آموزشگاه|مجتمع|محل)"
    r"|سالن\s*(?:همایش|اجتماعات)|کارگاه\s*عملی\s*در",
    re.I,
)


def extract_delivery_mode(title: str, text: str) -> Extracted[DeliveryMode]:
    """Determine delivery mode from teaching-context evidence only.

    Returns ``UNKNOWN`` rather than a guess when the page is silent. The rule
    engine treats ``UNKNOWN`` as compatible with any stated preference, so an
    unlabelled course is never wrongly excluded — whereas a *wrong* label would
    be, which is why this extractor is deliberately conservative.
    """
    haystack = normalize(f"{title}\n{text}", keep_newlines=False)
    # Remove commerce/topic uses of "آنلاین" before deciding anything.
    haystack = _ONLINE_FALSE_FRIENDS.sub(" ", haystack)

    has_online = bool(_ONLINE_RE.search(haystack))
    has_in_person = bool(_IN_PERSON_RE.search(haystack))

    if has_online and has_in_person:
        return Extracted(DeliveryMode.HYBRID, confidence=0.65)
    if has_online:
        return Extracted(DeliveryMode.ONLINE, confidence=0.8)
    if has_in_person:
        return Extracted(DeliveryMode.IN_PERSON, confidence=0.8)
    return Extracted(DeliveryMode.UNKNOWN, confidence=0.0)


_FORMAT_PATTERNS: tuple[tuple[re.Pattern[str], CourseFormat], ...] = (
    (re.compile(r"ورکشاپ|ورک\s*شاپ|workshop|کارگاه", re.I), CourseFormat.WORKSHOP),
    (re.compile(r"سمینار|همایش|seminar|کنفرانس", re.I), CourseFormat.SEMINAR),
    (re.compile(r"بوت\s*کمپ|bootcamp", re.I), CourseFormat.BOOTCAMP),
)


def extract_course_format(title: str, category_names: list[str]) -> CourseFormat:
    """Classify the offering type from its title and categories."""
    haystack = normalize(" ".join([title, *category_names]), keep_newlines=False)
    for pattern, fmt in _FORMAT_PATTERNS:
        if pattern.search(haystack):
            return fmt
    return CourseFormat.COURSE


# ----------------------------------------------------------- misc attributes

_AGE_RANGE_RE = re.compile(
    rf"(?:از\s*)?{_NUM}\s*(?:تا|الی|-)\s*{_NUM}\s*(?:سال|سالگی)"
)
_MIN_AGE_RE = re.compile(
    rf"(?:بالای|حداقل\s*سن|از)\s*{_NUM}\s*(?:سال|سالگی)"
)
_MAX_AGE_RE = re.compile(rf"(?:زیر|حداکثر\s*سن|تا)\s*{_NUM}\s*(?:سال|سالگی)")
# Plausible student ages; outside this the number is a duration or a year.
_MIN_AGE, _MAX_AGE = 3, 90


def extract_age_range(text: str) -> tuple[int | None, int | None]:
    """Extract a min/max student age, ignoring implausible figures."""
    haystack = normalize(text, keep_newlines=False)
    if not haystack:
        return None, None

    match = _AGE_RANGE_RE.search(haystack)
    if match:
        low = parse_persian_number(match.group(1))
        high = parse_persian_number(match.group(2))
        if low and high and _MIN_AGE <= low <= high <= _MAX_AGE:
            return low, high

    low_only = high_only = None
    match = _MIN_AGE_RE.search(haystack)
    if match:
        value = parse_persian_number(match.group(1))
        if value and _MIN_AGE <= value <= _MAX_AGE:
            low_only = value
    match = _MAX_AGE_RE.search(haystack)
    if match:
        value = parse_persian_number(match.group(1))
        if value and _MIN_AGE <= value <= _MAX_AGE:
            high_only = value
    if low_only and high_only and low_only > high_only:
        return low_only, None
    return low_only, high_only


_CERTIFICATE_RE = re.compile(
    r"(گواهی(?:\s*نامه)?|مدرک|certificate|diploma)"
    r"(?:[^.\n]{0,90}?)"
    r"(?:پایان\s*دوره|معتبر|بین\s*الملل|فنی\s*و\s*حرفه|وزارت|قابل\s*ترجمه|اعطا|ارائه|دریافت)",
    re.I,
)
_NO_CERTIFICATE_RE = re.compile(r"(?:بدون|عدم)\s*(?:ارائه\s*)?(?:گواهی|مدرک)")


def extract_certificate(text: str) -> tuple[bool | None, str | None]:
    """Detect whether a certificate is offered, and its stated name.

    Returns ``(None, None)`` when the page does not mention certification, so
    the recommender never claims a credential the institute did not promise.
    """
    haystack = normalize(text)
    if not haystack:
        return None, None
    if _NO_CERTIFICATE_RE.search(haystack):
        return False, None
    match = _CERTIFICATE_RE.search(haystack)
    if match:
        # Return the containing sentence, trimmed, as the certificate name.
        start = haystack.rfind("\n", 0, match.start()) + 1
        end = haystack.find("\n", match.end())
        sentence = haystack[start : end if end != -1 else match.end() + 80]
        return True, sentence.strip(" \t:،,.")[:400] or None
    return None, None


_INSTRUCTOR_RE = re.compile(
    r"(?:مدرس|استاد|مربی|مدرسان|اساتید|instructor)\s*(?:دوره)?\s*[:：\-–]\s*"
    r"([؀-ۿ\s‌]{3,60}?)(?:\n|$|[،,.؛])"
)


def extract_instructor(text: str) -> Extracted[str]:
    """Extract an instructor name from a labelled line.

    Only the explicit "مدرس: ..." form is trusted. Attempting to identify
    Persian person names from free prose produces far too many false positives
    to be worth surfacing to a prospective student.
    """
    haystack = normalize(text)
    match = _INSTRUCTOR_RE.search(haystack)
    if not match:
        return Extracted.missing()
    name = match.group(1).strip(" \t:،,.-–" + ZWNJ)
    # Reject label-like captures ("دوره", "آموزش") and over-long matches.
    if len(name) < 3 or len(name) > 60 or name in {"دوره", "آموزش", "کلاس"}:
        return Extracted.missing()
    return Extracted(name, confidence=0.75, evidence=match.group(0)[:120])
