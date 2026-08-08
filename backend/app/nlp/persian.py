"""Persian (Farsi) text primitives.

Everything downstream — price parsing, duration extraction, keyword scoring,
embeddings — depends on getting these details right. Persian web content from
WordPress is messy in specific, predictable ways:

* **Digits** appear in three scripts: ASCII ``0-9``, Persian ``۰-۹`` (U+06F0),
  and Arabic-Indic ``٠-٩`` (U+0660). WooCommerce themes localise prices, so
  ``۲,۵۰۰,۰۰۰`` and ``2500000`` both occur, sometimes on the same page.
* **Arabic vs Persian letters**: ``ي`` (U+064A) / ``ك`` (U+0643) are Arabic
  forms that must be folded to ``ی`` / ``ک`` or the same word fails to match
  itself.
* **Zero-width non-joiner** (ZWNJ, U+200C) is semantically meaningful in
  Persian ("می‌روم"), so it must be *preserved* during normalisation while
  other zero-width characters are stripped. Naive whitespace collapsing
  destroys word boundaries.
* **Thousands separators** may be ASCII ``,`` or Arabic ``٫``/``،``.

We use `hazm` for stemming and sentence splitting where available, but all
character-level normalisation is implemented here so behaviour is deterministic
and testable without the model download.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# --------------------------------------------------------------------- digits

# U+06F0..U+06F9 (Extended Arabic-Indic / Persian) and U+0660..U+0669 (Arabic-Indic)
_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_ASCII_DIGITS = "0123456789"

_DIGIT_TRANSLATION = str.maketrans(
    _PERSIAN_DIGITS + _ARABIC_DIGITS,
    _ASCII_DIGITS + _ASCII_DIGITS,
)

# Arabic letter forms and presentation variants folded to their Persian
# equivalents. Order matters only in that each key is a single code point.
_LETTER_TRANSLATION = str.maketrans(
    {
        "ي": "ی",  # Arabic yeh -> Persian yeh
        "ى": "ی",  # Alef maksura -> Persian yeh
        "ﻯ": "ی",
        "ﻱ": "ی",
        "ك": "ک",  # Arabic kaf -> Persian kaf
        "ﻙ": "ک",
        "ﻛ": "ک",
        "ﺃ": "أ",
        "ٱ": "ا",
        "ﺇ": "إ",
        "ﺁ": "آ",
        "ة": "ه",  # Teh marbuta -> heh
        "ۀ": "ه",
        "ؤ": "و",
        "ٔ": "",  # Hamza above, dropped
        "ﻭ": "و",
        "٫": ".",  # Arabic decimal separator
        "٬": ",",  # Arabic thousands separator
        "،": ",",  # Persian comma
        "؛": ";",
        "؟": "?",
        "«": '"',
        "»": '"',
        "ـ": "",  # Tatweel / kashida: pure decoration
    }
)

# Arabic diacritics (harakat, U+064B..U+0652), superscript alef (U+0670) and
# tatweel (U+0640): decorative in Persian prose, removed so that vocalised and
# unvocalised spellings of a word compare equal.
#
# Every invisible code point in this module is written as a \u escape rather
# than pasted literally, so a reviewer can see exactly what a pattern matches.
_DIACRITICS = re.compile("[\u064b-\u0652\u0670\u0640]")

#: Zero-width non-joiner. Semantically significant in Persian orthography
#: ("mi\u200craram" style compounds are single words), so normalize() keeps it.
ZWNJ = "\u200c"

# Zero-width and bidirectional controls that carry no meaning for us:
#   200b zero-width space         200d zero-width joiner
#   200e/200f LTR/RTL marks       202a-202e embeddings and overrides
#   2066-2069 directional isolates
#   feff byte-order mark
# ZWNJ (200c) is deliberately excluded from this class.
_INVISIBLE = re.compile(
    "[\u200b\u200d\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)

# Horizontal whitespace: ASCII space and tab, NBSP (00a0), the Unicode space
# range (2000-200a), narrow NBSP (202f), medium mathematical space (205f) and
# ideographic space (3000). Newlines are excluded so paragraphs survive.
_MULTI_SPACE = re.compile("[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
# A ZWNJ adjacent to whitespace, or a run of them, is a typo for one space.
_LOOSE_ZWNJ = re.compile(f"\\s+{ZWNJ}\\s*|{ZWNJ}\\s+|{ZWNJ}{{2,}}")


def to_ascii_digits(text: str) -> str:
    """Fold Persian and Arabic-Indic digits to ASCII.

    >>> to_ascii_digits("۲,۵۰۰,۰۰۰ تومان")
    '2,500,000 تومان'
    """
    return text.translate(_DIGIT_TRANSLATION)


def to_persian_digits(text: str) -> str:
    """Render ASCII digits in Persian, for user-facing output only."""
    return text.translate(str.maketrans(_ASCII_DIGITS, _PERSIAN_DIGITS))


def normalize(text: str | None, *, keep_newlines: bool = True) -> str:
    """Canonicalise Persian text for storage, matching and embedding.

    The transformation is idempotent: ``normalize(normalize(x)) == normalize(x)``.

    Args:
        text: Raw input; ``None`` is treated as empty.
        keep_newlines: Preserve paragraph structure. Set ``False`` when the
            result feeds a single-line field such as a title.

    Returns:
        Normalised text with ASCII digits, Persian letter forms, meaningful
        ZWNJ retained, and collapsed whitespace.
    """
    if not text:
        return ""

    # NFKC unifies presentation forms (e.g. ligature ﻻ) and compatibility
    # digits before any of our own substitutions run.
    out = unicodedata.normalize("NFKC", text)
    out = out.translate(_LETTER_TRANSLATION)
    out = _DIACRITICS.sub("", out)
    out = _INVISIBLE.sub("", out)
    out = to_ascii_digits(out)
    out = _LOOSE_ZWNJ.sub(" ", out)
    out = _MULTI_SPACE.sub(" ", out)

    if keep_newlines:
        out = _MULTI_NEWLINE.sub("\n\n", out)
        out = "\n".join(line.strip() for line in out.split("\n"))
    else:
        out = out.replace("\n", " ")
        out = _MULTI_SPACE.sub(" ", out)

    return out.strip()


# ------------------------------------------------------------------- numbers

# Persian cardinal number words, needed because durations are frequently written
# out ("چهل ساعت", "شصت جلسه") rather than digitised.
_NUMBER_WORDS: dict[str, int] = {
    "صفر": 0, "یک": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6,
    "شیش": 6, "هفت": 7, "هشت": 8, "نه": 9, "ده": 10, "یازده": 11,
    "دوازده": 12, "سیزده": 13, "چهارده": 14, "پانزده": 15, "پونزده": 15,
    "شانزده": 16, "شونزده": 16, "هفده": 17, "هیفده": 17, "هجده": 18,
    "هیجده": 18, "نوزده": 19, "بیست": 20, "سی": 30, "چهل": 40, "پنجاه": 50,
    "شصت": 60, "هفتاد": 70, "هشتاد": 80, "نود": 90, "صد": 100,
    "دویست": 200, "سیصد": 300, "چهارصد": 400, "پانصد": 500, "ششصد": 600,
    "هفتصد": 700, "هشتصد": 800, "نهصد": 900,
}
# Multipliers, critical for prices: "۲ میلیون و ۵۰۰ هزار تومان".
_SCALE_WORDS: dict[str, int] = {
    "هزار": 1_000,
    "میلیون": 1_000_000,
    "ملیون": 1_000_000,  # Common misspelling.
    "میلیارد": 1_000_000_000,
    "بیلیون": 1_000_000_000,
}

# Tokens are *matched* rather than split on, so that a decimal such as "1.5"
# survives as one token instead of becoming two integers (which would make
# "۱۲٫۵" parse as 12 + 5 = 17).
_NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?|[\w؀-ۿ‌]+")


def parse_persian_decimal(text: str) -> float | None:
    """Parse a Persian numeric expression, digits or words, into a float.

    Implements the additive-with-multipliers structure of Persian numerals,
    where a scale word closes the group that precedes it:

    >>> parse_persian_decimal("۲ میلیون و ۵۰۰ هزار")
    2500000.0
    >>> parse_persian_decimal("چهل و پنج")
    45.0
    >>> parse_persian_decimal("۱٫۵")
    1.5

    Returns:
        The value, or ``None`` if no number could be recovered.
    """
    if not text:
        return None

    cleaned = normalize(text, keep_newlines=False)
    # Strip thousands separators only between digit groups, so "5,000" -> "5000"
    # without gluing unrelated numbers together.
    cleaned = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", cleaned)

    tokens = _NUM_TOKEN.findall(cleaned)
    if not tokens:
        return None

    total = 0.0      # Sum of completed scale groups.
    group = 0.0      # Value accumulating before the next scale word.
    seen_any = False

    for token in tokens:
        first = token[0]
        if first.isdigit():
            group += float(token)
            seen_any = True
        elif token in _NUMBER_WORDS:
            group += _NUMBER_WORDS[token]
            seen_any = True
        elif token in _SCALE_WORDS:
            # A bare scale word means one of it: "میلیون" == 1,000,000.
            total += (group or 1.0) * _SCALE_WORDS[token]
            group = 0.0
            seen_any = True
        elif token == "و":
            continue  # Additive conjunction, carries no value.
        elif seen_any:
            # Any other word ends the expression. Stopping rather than skipping
            # prevents "۳ ساعت در ۵ جلسه" collapsing into 8.
            break

    if not seen_any:
        return None
    return total + group


def parse_persian_number(text: str) -> int | None:
    """Integer form of :func:`parse_persian_decimal`, truncating any fraction.

    Prices use this: Toman has no practical subunit, so a fractional price is
    always an artefact of formatting rather than real precision.
    """
    value = parse_persian_decimal(text)
    return None if value is None else int(value)


# --------------------------------------------------------------- tokenisation

# Persian stop words: high-frequency function words that add no retrieval value.
PERSIAN_STOP_WORDS: frozenset[str] = frozenset(
    """
    و در به از که این را با است برای آن یک را های می شود کرد بود خود تا
    بر هم نیز یا اگر ولی اما چون زیرا پس دیگر همه هر چه کند شده باشد دارد
    داشت کنید کنیم شما ما آنها او وی خواهد باید نمی بی هیچ چند برخی بسیار
    مورد طور روی زیر بین حال ضمن گرفت آورد داد کرده نمود آیا کدام کجا
    دوره دوره‌ها آموزش کلاس مجتمع فنی تهران شیراز نمایندگی
    """.split()
)
# Note: the trailing institute-specific terms ("دوره", "آموزش", "مجتمع فنی")
# are stopped deliberately — they appear in essentially every course on this
# site and therefore carry zero discriminative power for *this* corpus.

_WORD = re.compile(r"[\w؀-ۿ‌]+", re.UNICODE)


def tokenize(text: str, *, drop_stop_words: bool = True, min_length: int = 2) -> list[str]:
    """Split normalised text into content tokens."""
    tokens = _WORD.findall(normalize(text, keep_newlines=False))
    result: list[str] = []
    for token in tokens:
        token = token.strip(ZWNJ)
        if len(token) < min_length:
            continue
        if token.isdigit():
            continue
        if drop_stop_words and token in PERSIAN_STOP_WORDS:
            continue
        result.append(token)
    return result


# Characters that may form part of a word. Persian script has no case and no
# ASCII word boundary, so `\b` is unreliable: a bare `in` test matches across
# morpheme boundaries. Validation caught "کالی" (Kali Linux) matching inside
# Persian accounting text and tagging tax courses with a security skill.
_WORD_CHARS = r"0-9A-Za-z؀-ۿ‌"
_TERM_CACHE: dict[str, re.Pattern[str]] = {}


def contains_term(haystack: str, term: str) -> bool:
    """Whether ``term`` occurs in ``haystack`` as a whole word or phrase.

    Both inputs must already be normalised. Unlike a substring test, this will
    not match a term embedded inside a longer word:

    >>> contains_term("مالیات بر ارزش افزوده کالا", "کالی")
    False
    >>> contains_term("آموزش کالی لینوکس", "کالی")
    True

    Latin technology names with trailing punctuation ("C#", "ASP.NET") are
    handled because the boundary class excludes those characters.
    """
    if not haystack or not term:
        return False
    pattern = _TERM_CACHE.get(term)
    if pattern is None:
        pattern = re.compile(
            f"(?<![{_WORD_CHARS}]){re.escape(term)}(?![{_WORD_CHARS}])"
        )
        # Bounded cache: the vocabulary is a fixed curated set, but guard against
        # unbounded growth if callers ever pass user input.
        if len(_TERM_CACHE) < 4096:
            _TERM_CACHE[term] = pattern
    return pattern.search(haystack) is not None


_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?؟])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    """Split text into sentences, tolerating Persian punctuation."""
    normalized = normalize(text)
    return [s.strip() for s in _SENTENCE_BOUNDARY.split(normalized) if s.strip()]


@lru_cache(maxsize=1)
def _hazm_stemmer():
    """Lazily construct a hazm stemmer, returning ``None`` when unavailable.

    hazm is an optional dependency: it materially improves keyword quality but
    the pipeline must degrade gracefully in minimal or offline installs.
    """
    try:
        from hazm import Stemmer  # type: ignore[import-not-found]

        return Stemmer()
    except Exception:  # pragma: no cover - optional dependency
        return None


def stem(token: str) -> str:
    """Reduce a token to its stem, falling back to identity without hazm."""
    stemmer = _hazm_stemmer()
    if stemmer is None:
        return token
    try:
        return stemmer.stem(token) or token
    except Exception:  # pragma: no cover - defensive
        return token
