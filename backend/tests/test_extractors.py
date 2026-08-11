"""Regression tests for course metadata extraction.

Every case here was found by running the extractors against the **live**
mftshiraz.ir catalogue. Each one represents a real defect that produced wrong
metadata, so these tests exist to stop them recurring — the docstrings record
what actually went wrong, because the failure modes are not obvious from the
code alone.

Ported from the FastAPI build's ``backend/tests/test_extractors.py``. Both
``engine/nlp/persian.py`` and ``sync/extractors.py`` make zero ORM/database
calls, so the port here is import-path fixes only — no behavioural changes.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from common.enums import CourseFormat, DeliveryMode, DifficultyLevel
from engine.nlp.persian import (
    contains_term,
    normalize,
    parse_persian_decimal,
    parse_persian_number,
    tokenize,
)
from sync.extractors import (
    clean_rendered_field,
    extract_certificate,
    extract_course_format,
    extract_delivery_mode,
    extract_difficulty,
    extract_duration,
    extract_learning_objectives,
    extract_prerequisites,
    extract_price,
    html_to_text,
)


class TestPersianNumbers:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("۲,۵۰۰,۰۰۰", 2_500_000),          # Persian digits + separators.
            ("2,500,000", 2_500_000),
            ("٢٥٠٠٠٠٠", 2_500_000),            # Arabic-Indic digits.
            ("۲ میلیون و ۵۰۰ هزار", 2_500_000),  # Additive with multipliers.
            ("چهل و پنج", 45),                  # Spelled out.
            ("میلیون", 1_000_000),              # Bare scale word means one.
            ("۴۰ ساعت", 40),
        ],
    )
    def test_parses_numeric_forms(self, text: str, expected: int) -> None:
        assert parse_persian_number(text) == expected

    def test_stops_at_non_numeric_word(self) -> None:
        """«۳ ساعت در ۵ جلسه» must not sum to 8.

        An early version skipped unknown words instead of stopping, so two
        unrelated numbers in one sentence were added together.
        """
        assert parse_persian_number("۳ ساعت در ۵ جلسه") == 3

    def test_decimal_is_not_split_into_two_integers(self) -> None:
        """«۱۲٫۵» must be 12.5, not 12 + 5 = 17.

        The Arabic decimal separator normalises to ".", and the original token
        regex split on it, turning one decimal into two integers.
        """
        assert parse_persian_decimal("۱۲٫۵") == pytest.approx(12.5)
        assert parse_persian_number("۱۲٫۵") == 12

    def test_returns_none_without_a_number(self) -> None:
        assert parse_persian_number("بدون عدد") is None
        assert parse_persian_number("") is None


class TestNormalization:
    def test_is_idempotent(self) -> None:
        raw = "می‌روم  كتابي   ۱۲۳"
        once = normalize(raw)
        assert normalize(once) == once

    def test_preserves_zwnj(self) -> None:
        """ZWNJ is semantically meaningful in Persian and must survive."""
        assert "‌" in normalize("می‌روم")

    def test_folds_arabic_letter_forms(self) -> None:
        """Arabic yeh/kaf must fold to Persian, or a word fails to match itself."""
        assert normalize("كتابي") == normalize("کتابی")

    def test_drops_institute_boilerplate_from_tokens(self) -> None:
        """Terms on every course page carry no discriminative power."""
        tokens = tokenize("آموزش پایتون در دوره مجتمع فنی تهران")
        assert "پایتون" in tokens
        assert "دوره" not in tokens
        assert "آموزش" not in tokens


class TestWholeWordMatching:
    def test_does_not_match_across_word_boundaries(self) -> None:
        """«کالی» (Kali Linux) must not match inside unrelated Persian words.

        A substring test tagged tax courses with a security skill because the
        letters occur inside «کالا»-family words.
        """
        haystack = normalize("مالیات بر ارزش افزوده کالا و خدمات", keep_newlines=False)
        assert not contains_term(haystack, "کالی")
        assert contains_term(normalize("آموزش کالی لینوکس"), "کالی")

    def test_matches_latin_technology_names(self) -> None:
        assert contains_term(normalize("دوره ccna سیسکو"), "ccna")


class TestPriceExtraction:
    def test_reads_woocommerce_sale_markup(self) -> None:
        """`<del>`/`<ins>` is the shape WooCommerce uses for a discounted price."""
        html = """
        <p class="price">
          <del><span class="woocommerce-Price-amount amount">۲,۵۰۰,۰۰۰ تومان</span></del>
          <ins><span class="woocommerce-Price-amount amount">۲,۳۷۵,۰۰۰ تومان</span></ins>
        </p>
        """
        result = extract_price(html)
        assert result.price_toman == Decimal(2_500_000)
        assert result.sale_price_toman == Decimal(2_375_000)
        assert result.confidence >= 0.9

    def test_converts_rial_to_toman(self) -> None:
        """A Rial-denominated page would otherwise inflate every price tenfold."""
        html = '<p class="price"><span class="amount">۵۰,۰۰۰,۰۰۰ ریال</span></p>'
        assert extract_price(html).price_toman == Decimal(5_000_000)

    def test_rejects_implausible_amounts(self) -> None:
        """Small stray numbers are instalment counts, not prices."""
        html = '<p class="price"><span class="amount">۱۲ تومان</span></p>'
        assert extract_price(html).price_toman is None

    def test_returns_none_when_absent(self) -> None:
        """A missing price must be NULL, never zero."""
        result = extract_price("<div>بدون قیمت</div>")
        assert result.price_toman is None
        assert result.is_free is False


class TestDifficultyExtraction:
    def test_marketing_adjectives_are_not_levels(self) -> None:
        """«آموزش تخصصی» describes quality, not required level.

        Matching bare «تخصصی» / «حرفه‌ای» tagged absolute-beginner sewing
        workshops as ADVANCED, hiding them from the beginners they target.
        """
        text = (
            "ورکشاپ مانتو دوزی بدون الگو. آموزش تخصصی دوخت مانتو "
            "با تکنیک‌های حرفه‌ای برش و دوخت."
        )
        result = extract_difficulty("ورکشاپ مانتو دوزی بدون الگو", text)
        assert result.value is not DifficultyLevel.ADVANCED

    def test_level_range_resolves_to_the_bottom(self) -> None:
        """«پایه و پیشرفته» is curriculum coverage, not an entry requirement.

        A course spanning levels accepts beginners; reading «پیشرفته» literally
        would exclude them.
        """
        text = "معرفی انواع دوخت‌های پایه و پیشرفته مانند دوخت برگ و گل"
        result = extract_difficulty("ورکشاپ سوزن دوزی", text)
        assert result.value is DifficultyLevel.BEGINNER
        assert result.confidence > 0.5

    def test_explicit_title_level_is_trusted(self) -> None:
        """Institutes name courses by level deliberately."""
        result = extract_difficulty("کارگاه فیلم نامه نویسی پیشرفته", "")
        assert result.value is DifficultyLevel.ADVANCED
        assert result.confidence >= 0.85

        result = extract_difficulty("کوچینگ سطح مقدماتی", "")
        assert result.value is DifficultyLevel.BEGINNER

    def test_defaults_with_zero_confidence(self) -> None:
        """A default must be distinguishable from a finding."""
        result = extract_difficulty("همایش نقشه راه", "بدون توضیح سطح")
        assert result.confidence == 0.0

    def test_infers_from_prerequisites(self) -> None:
        result = extract_difficulty("دوره", "متن", has_prerequisites=False)
        assert result.value is DifficultyLevel.BEGINNER
        assert 0 < result.confidence < 0.7


class TestDeliveryModeExtraction:
    def test_online_registration_is_not_online_delivery(self) -> None:
        """«ثبت‌نام آنلاین» means online *enrolment*.

        On this site «آنلاین» appears only in commerce contexts, on workshops
        that state a physical venue. Naive matching labelled in-person workshops
        `online` — and delivery mode is a filter, so this misrouted users.
        """
        text = (
            "ورکشاپ مانتو دوزی. 📍 محل برگزاری ورکشاپ: مجتمع فنی تهران شیراز. "
            "🌐 ثبت‌نام آنلاین و اطلاعات بیشتر: www.mftshiraz.ir"
        )
        result = extract_delivery_mode("ورکشاپ مانتو دوزی", text)
        assert result.value is DeliveryMode.IN_PERSON

    def test_online_as_a_subject_is_not_delivery(self) -> None:
        """«بازاریابی آنلاین» is the topic taught, not how it is taught."""
        result = extract_delivery_mode(
            "دیجیتال مارکتینگ", "آموزش بازاریابی آنلاین و تبلیغات آنلاین"
        )
        assert result.value is not DeliveryMode.ONLINE

    def test_detects_genuine_online_delivery(self) -> None:
        result = extract_delivery_mode("دوره", "کلاس‌ها به صورت آنلاین برگزار می‌شود")
        assert result.value is DeliveryMode.ONLINE

    def test_unknown_when_silent(self) -> None:
        """Unknown must not be guessed: the rule engine treats it as compatible."""
        result = extract_delivery_mode("همایش نقشه راه", "بدون اشاره به شیوه")
        assert result.value is DeliveryMode.UNKNOWN
        assert result.confidence == 0.0


class TestDurationExtraction:
    def test_sessions_times_hours(self) -> None:
        result = extract_duration("این دوره در ۱۰ جلسه ۳ ساعته برگزار می‌شود")
        assert result.total_hours == pytest.approx(30.0)
        assert result.sessions == 10

    def test_total_hours_stated_directly(self) -> None:
        assert extract_duration("مدت دوره: ۴۰ ساعت").total_hours == pytest.approx(40.0)

    def test_does_not_invent_hours_from_weeks(self) -> None:
        """Weekly intensity is unknowable, so hours must stay NULL."""
        result = extract_duration("طول دوره ۸ هفته است")
        assert result.total_hours is None
        assert result.weeks == pytest.approx(8.0)

    def test_returns_nothing_when_absent(self) -> None:
        """~93% of this catalogue publishes no duration."""
        assert extract_duration("این دوره بسیار کاربردی است").total_hours is None


class TestPrerequisiteExtraction:
    def test_detects_explicit_absence(self) -> None:
        """"None required" is a selling point and differs from "not stated"."""
        result = extract_prerequisites("این دوره بدون پیش‌نیاز است و از صفر شروع می‌شود")
        assert result.has_prerequisites is False

    def test_tri_state_none_when_silent(self) -> None:
        result = extract_prerequisites("دوره‌ای کاربردی برای علاقه‌مندان")
        assert result.has_prerequisites is None


class TestTextCleaning:
    def test_decodes_html_entities_in_titles(self) -> None:
        """WordPress returns «ورکشاپ ... &#8211; ورکشاپ» from wp/v2."""
        assert clean_rendered_field("ورکشاپ مانتو دوزی &#8211; ورکشاپ") == (
            "ورکشاپ مانتو دوزی – ورکشاپ"
        )

    def test_strips_related_products_block(self) -> None:
        """A related-products block leaked other courses' titles into keywords.

        An English-language course ended up with «حسابداری» and «دوخت» keywords
        because the theme's sidebar was included in the extracted text.
        """
        html = """
        <div class="entry-content"><p>زبان انگلیسی سطح A1 برای مبتدیان کاملا کاربردی</p></div>
        <section class="related products"><h2>موارد مرتبط</h2>
          <a>حسابداری جامع ویژه بازار کار</a><a>ورکشاپ مانتو دوزی</a>
        </section>
        """
        text = html_to_text(html)
        assert "انگلیسی" in text
        assert "حسابداری" not in text
        assert "مانتو" not in text

    def test_objectives_exclude_slogans_and_contacts(self) -> None:
        text = """
        اهداف دوره
        اصول طراحی از پایه
        تکنیک های مختلف نقاشی
        خلاقیتت را زنده کن!
        📞 شماره تماس: 07136292293
        در این ورکشاپ چه می‌آموزید؟
        """
        objectives = extract_learning_objectives(text)
        assert any("اصول طراحی" in o for o in objectives)
        assert not any("07136292293" in o for o in objectives)
        assert not any(o.endswith("!") for o in objectives)
        assert not any(o.endswith("؟") for o in objectives)


class TestCertificateAndFormat:
    def test_detects_certificate(self) -> None:
        flag, name = extract_certificate(
            "ارائه گواهی پایان دوره معتبر از مجتمع فنی تهران – نمایندگی شیراز"
        )
        assert flag is True
        assert name and "گواهی" in name

    def test_none_when_unmentioned(self) -> None:
        """Never promise a credential the institute did not mention."""
        flag, _ = extract_certificate("این دوره بسیار کاربردی است")
        assert flag is None

    @pytest.mark.parametrize(
        ("title", "expected"),
        [
            ("ورکشاپ طراحی و نقاشی", CourseFormat.WORKSHOP),
            ("همایش نقشه راه", CourseFormat.SEMINAR),
            ("حسابداری جامع ویژه بازار کار", CourseFormat.COURSE),
        ],
    )
    def test_classifies_offering_format(self, title: str, expected: CourseFormat) -> None:
        assert extract_course_format(title, []) is expected
