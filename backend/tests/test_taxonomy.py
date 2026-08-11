"""Tests for the interest taxonomy.

The vocabularies here are the primary topical matching signal, and a bad entry has
a specific, user-visible consequence: the engine emits
«با حوزه‌های مورد علاقه شما همخوانی دارد» — a factual claim — for a course that
does not match the user's interests at all.

Every case below was found by running a real recommendation against the live
catalogue and reading the explanations.

Ported from the FastAPI build's ``backend/tests/test_taxonomy.py``. Import-path
fixes only — no behavioural changes.
"""

from __future__ import annotations

import pytest

from common.enums import InterestArea
from engine.nlp.persian import contains_term, normalize
from engine.recommender.taxonomy import (
    GENERIC_TERM_DENYLIST,
    INTEREST_KEYWORDS,
    NON_SUBJECT_CATEGORY_NAMES,
    interest_query_text,
    keywords_for_interests,
    validate_interest_keywords,
)


class TestVocabularyHygiene:
    def test_no_generic_terms_in_any_vocabulary(self) -> None:
        """The structural guard: no vocabulary may contain boilerplate."""
        problems = validate_interest_keywords()
        assert problems == [], "\n".join(problems)

    def test_every_interest_has_a_vocabulary(self) -> None:
        """A missing vocabulary silently disables an interest the wizard offers."""
        missing = [
            interest.value
            for interest in InterestArea
            if not INTEREST_KEYWORDS.get(interest)
        ]
        assert missing == [], f"interests with no keywords: {missing}"

    def test_denylist_covers_the_terms_that_actually_misfired(self) -> None:
        """Regression: these three were live false positives, not hypotheticals."""
        for term in ("بازار کار", "طراحی", "دیجیتال"):
            assert term in GENERIC_TERM_DENYLIST


class TestFalsePositivesFound(  # noqa: D101 - documented per-test
    object
):
    def test_job_market_phrase_no_longer_implies_accounting(self) -> None:
        """«ویژه بازار کار» is a sales phrase, not a subject.

        Live failure: an InDesign course was the 4th recommendation for an
        accounting profile, and the card claimed it matched their interests. The
        *only* matching keyword was «بازار کار».
        """
        indesign = normalize(
            "ایندیزاین INDESIGN گرافیک فتوشاپ ایلاستریتور تایپوگرافی ویژه بازار کار",
            keep_newlines=False,
        )
        accounting_terms = keywords_for_interests([InterestArea.ACCOUNTING])
        hits = [t for t in accounting_terms if contains_term(indesign, normalize(t, keep_newlines=False))]
        assert hits == [], f"InDesign should not match accounting, but hit: {hits}"

    def test_bare_design_no_longer_implies_art(self) -> None:
        """«طراحی» appears in ICDL, HR and web courses alike."""
        hr_course = normalize(
            "مدیریت منابع انسانی جذب و توسعه کارکنان طراحی ساختار سازمانی",
            keep_newlines=False,
        )
        art_terms = keywords_for_interests([InterestArea.ART])
        hits = [t for t in art_terms if contains_term(hr_course, normalize(t, keep_newlines=False))]
        assert hits == [], f"HR management should not match art, but hit: {hits}"

    def test_bare_digital_no_longer_implies_photography(self) -> None:
        indesign = normalize("ایندیزاین گرافیک دیجیتال تایپوگرافی", keep_newlines=False)
        photo_terms = keywords_for_interests([InterestArea.PHOTOGRAPHY])
        hits = [t for t in photo_terms if contains_term(indesign, normalize(t, keep_newlines=False))]
        assert hits == [], f"InDesign should not match photography, but hit: {hits}"


class TestVocabulariesStillWork:
    """Removing generic terms must not break genuine matching."""

    @pytest.mark.parametrize(
        ("text", "interest"),
        [
            ("حسابداری جامع ویژه بازار کار مالیاتی و حقوق و دستمزد", InterestArea.ACCOUNTING),
            ("ایندیزاین INDESIGN گرافیک فتوشاپ ایلاستریتور", InterestArea.GRAPHIC_DESIGN),
            ("برنامه نویسی با پایتون جامع الگوریتم", InterestArea.PROGRAMMING),
            ("دوره هوش مصنوعی و یادگیری ماشین", InterestArea.ARTIFICIAL_INTELLIGENCE),
            ("زبان انگلیسی A1.1 مکالمه و گرامر", InterestArea.FOREIGN_LANGUAGES),
            ("ورکشاپ سوزن دوزی و خیاطی", InterestArea.ART),
            ("عکاسی پرتره و نورپردازی استودیو", InterestArea.PHOTOGRAPHY),
            ("دوره CCNA سیسکو و مبانی شبکه", InterestArea.NETWORKING),
            ("لایتروم LightRoom رتوش عکس", InterestArea.PHOTOGRAPHY),
            ("طراحی معماری و دکوراسیون داخلی اتوکد", InterestArea.ARCHITECTURE),
        ],
    )
    def test_real_course_titles_still_match_their_subject(
        self, text: str, interest: InterestArea
    ) -> None:
        haystack = normalize(text, keep_newlines=False)
        terms = keywords_for_interests([interest])
        hits = [t for t in terms if contains_term(haystack, normalize(t, keep_newlines=False))]
        assert hits, f"{interest.value} should match {text!r}"


class TestQueryConstruction:
    def test_builds_a_semantic_query_from_interests(self) -> None:
        query = interest_query_text([InterestArea.PROGRAMMING], [])
        assert "آموزش" in query
        assert "پایتون" in query or "برنامه نویسی" in query

    def test_empty_profile_yields_no_useful_query(self) -> None:
        """With no interests the engine must fall back to rules, not a stub query."""
        query = interest_query_text([], [])
        # Only the bare prefix, which the engine rejects as signal-free.
        assert query.strip() in {"آموزش", "آموزش "}


class TestCategoryExclusions:
    def test_catch_all_and_archive_buckets_are_excluded(self) -> None:
        """«دوره ها» holds all 266 courses; matching it would match everything."""
        assert "دوره ها" in NON_SUBJECT_CATEGORY_NAMES
        assert "دوره های برگزاره شده" in NON_SUBJECT_CATEGORY_NAMES
