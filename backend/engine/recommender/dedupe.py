"""Collapse repeated cohorts of the same course into one recommendation slot.

The institute publishes each intake of a course as a separate WooCommerce
product. Real examples from the live catalogue:

    حسابداری جامع ویژه بازار کار – گروه 64
    حسابداری جامع ویژه بازار کار – گروه 72
    فتوشاپ – گروه 64
    ادمین تخصصی اینستاگرام گروه 5

Without deduplication a single course family could occupy several of the five
recommendation slots, which reads as a broken product to the user and wastes the
limited attention a result page gets.

The hard part is that some numeric suffixes are **not** cohorts. These are
genuinely different courses and must stay separate:

    زبان انگلیسی A1.1   ← CEFR level, a real course sequence
    زبان انگلیسی B2.1
    پکیج طراحی کاراکتر و نقاشی دیجیتال 1 (مقدماتی)
    پکیج طراحی کاراکتر و نقاشی دیجیتال 2

So only *explicitly labelled* cohort markers are stripped. A bare trailing
number is preserved, because it usually carries level or sequence meaning.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from engine.nlp.persian import ZWNJ, normalize

T = TypeVar("T")

# Explicit cohort/intake markers. Each requires the *word* ("گروه", "ترم",
# "دوره", "batch") before the number — a trailing bare number is never treated
# as a cohort.
_COHORT_MARKERS = (
    r"گروه",
    r"گروه\s*شماره",
    r"ترم",
    r"دوره\s*شماره",
    r"نوبت",
    r"سری",
    r"batch",
    r"group",
    r"term",
)

# Matches a trailing cohort suffix, with or without a leading dash/parenthesis:
#   "– گروه 64", "گروه 5", "(ترم 3)", "- batch 2"
_COHORT_SUFFIX_RE = re.compile(
    r"[\s\-–—_,(\[]*"
    r"(?:" + "|".join(_COHORT_MARKERS) + r")"
    r"\s*(?:شماره\s*)?[:\-–]?\s*"
    r"[\d۰-۹]{1,3}"
    r"[\s)\]]*$",
    re.IGNORECASE,
)

# A repeated offering may also be marked by an intake date rather than a number.
_INTAKE_DATE_RE = re.compile(
    r"[\s\-–—(]*(?:شروع|آغاز)?\s*"
    r"(?:فروردین|اردیبهشت|خرداد|تیر|مرداد|شهریور|مهر|آبان|آذر|دی|بهمن|اسفند)"
    r"\s*[\d۰-۹]{0,4}[\s)]*$"
)

# Trailing decoration left behind after a suffix is removed.
#
# Brackets are deliberately excluded. They used to be in this class, which
# silently truncated a *balanced* parenthetical — «برنامه نویسی با پایتون(جامع)»
# became «...(جامع» — so two intakes of one course produced different keys.
# `_COHORT_SUFFIX_RE` already consumes the brackets that wrap a cohort marker.
_TRAILING_JUNK_RE = re.compile(r"[\s\-–—_:,;." + ZWNJ + r"]+$")

# CEFR / numbered level codes that must never be stripped: they distinguish real
# courses ("زبان انگلیسی A1.1" vs "B2.1").
_LEVEL_CODE_RE = re.compile(r"\b[ABC][12](?:\.\d+)?\b", re.IGNORECASE)


# Punctuation spacing is inconsistent in the upstream titles, and it defeated
# de-duplication in a visible way: these two are the same course, and both were
# recommended side by side —
#
#   ماشین لرنینگ ( هوش مصنوعی ) Machine Learning – گروه 25
#   ماشین لرنینگ(هوش مصنوعی) Machine Learning – گروه 23
#
# Spacing adjacent to brackets is therefore normalised away before comparison.
_SPACE_INSIDE_BRACKETS = re.compile(r"\(\s+|\s+\)|\[\s+|\s+\]")
_SPACE_BEFORE_BRACKET = re.compile(r"\s+([(\[])")
_COLLAPSE_SPACE = re.compile(r"\s{2,}")


def _canonicalise_spacing(text: str) -> str:
    """Remove spacing variation that carries no meaning in a title."""
    out = _SPACE_INSIDE_BRACKETS.sub(lambda m: m.group(0).strip(), text)
    out = _SPACE_BEFORE_BRACKET.sub(r"\1", out)
    return _COLLAPSE_SPACE.sub(" ", out).strip()


# A trailing dash followed by a single word, left behind once the cohort marker
# is removed. Live example — these are the same course:
#
#   برنامه نویسی با پایتون (جامع) – پایتون گروه 126   ->  "... – پایتون"
#   برنامه نویسی با پایتون(جامع) – گروه 127           ->  "..."
_TRAILING_DASH_WORD_RE = re.compile(r"\s*[\-–—]\s*([^\s\-–—()\[\]]{2,30})\s*$")


def _strip_redundant_trailing_word(text: str) -> str:
    """Drop a trailing "– WORD" only when WORD already appears in the title.

    Deliberately narrow. Stripping *any* trailing word would merge genuinely
    different courses — «طراحی معماری – پیشرفته» and «طراحی معماری» are not the
    same offering. Requiring the word to be a repetition of something earlier in
    the title makes it provably redundant rather than merely trailing.
    """
    match = _TRAILING_DASH_WORD_RE.search(text)
    if not match:
        return text

    word = match.group(1)
    head = text[: match.start()]
    # `in` is adequate here: both sides are already normalised, and a repeated
    # word inside a longer word is still a repetition for this purpose.
    return head.rstrip() if word in head else text


def course_family_key(title: str) -> str:
    """Derive a stable key identifying the *course*, ignoring which intake it is.

    Two products share a family key when they are the same course offered at
    different times.

    >>> course_family_key("حسابداری جامع ویژه بازار کار – گروه 64")
    'حسابداری جامع ویژه بازار کار'
    >>> course_family_key("حسابداری جامع ویژه بازار کار – گروه 72")
    'حسابداری جامع ویژه بازار کار'

    Level codes survive, so distinct courses stay distinct:

    >>> course_family_key("زبان انگلیسی A1.1 – گروه 1") != \
        course_family_key("زبان انگلیسی B2.1 – گروه 1")
    True
    """
    key = normalize(title, keep_newlines=False)

    # Strip repeatedly: "فتوشاپ – گروه 64 (ترم 2)" carries two markers.
    for _ in range(3):
        stripped = _COHORT_SUFFIX_RE.sub("", key)
        stripped = _INTAKE_DATE_RE.sub("", stripped)
        stripped = _TRAILING_JUNK_RE.sub("", stripped)
        if stripped == key or not stripped:
            break
        key = stripped

    # Normalise level codes to a canonical case so "a1.1" and "A1.1" agree,
    # while remaining part of the key.
    key = _LEVEL_CODE_RE.sub(lambda m: m.group(0).upper(), key)

    # Applied last, so bracket spacing cannot make two intakes of one course
    # look like different families.
    key = _canonicalise_spacing(key)
    key = _strip_redundant_trailing_word(key)
    return key or _canonicalise_spacing(normalize(title, keep_newlines=False))


@dataclass(slots=True)
class FamilyGroup[TItem]:
    """One course family and the offerings within it."""

    key: str
    #: Highest-scoring offering, the one actually shown to the user.
    representative: TItem
    #: Other intakes of the same course, kept for an "other cohorts" affordance.
    alternates: list[TItem]

    @property
    def size(self) -> int:
        return 1 + len(self.alternates)


def group_by_family[TItem](
    items: Sequence[TItem],
    *,
    title_of: Callable[[TItem], str],
    prefer: Callable[[TItem], float],
) -> list[FamilyGroup[TItem]]:
    """Group offerings into course families, best-first within each family.

    Args:
        items: Candidate offerings, in any order.
        title_of: Extracts the display title used to derive the family key.
        prefer: Ranking key; the highest value becomes the representative. Pass
            the blended recommendation score so the strongest match survives.

    Returns:
        One group per family, ordered by descending representative preference.
    """
    buckets: dict[str, list[TItem]] = {}
    for item in items:
        buckets.setdefault(course_family_key(title_of(item)), []).append(item)

    groups: list[FamilyGroup[TItem]] = []
    for key, members in buckets.items():
        ordered = sorted(members, key=prefer, reverse=True)
        groups.append(
            FamilyGroup(key=key, representative=ordered[0], alternates=ordered[1:])
        )

    groups.sort(key=lambda g: prefer(g.representative), reverse=True)
    return groups


def deduplicate[TItem](
    items: Iterable[TItem],
    *,
    title_of: Callable[[TItem], str],
    prefer: Callable[[TItem], float],
    limit: int | None = None,
) -> list[TItem]:
    """Return one representative per course family, best-first.

    Convenience wrapper over :func:`group_by_family` for callers that do not need
    the alternate cohorts.
    """
    groups = group_by_family(list(items), title_of=title_of, prefer=prefer)
    representatives = [group.representative for group in groups]
    return representatives[:limit] if limit is not None else representatives
