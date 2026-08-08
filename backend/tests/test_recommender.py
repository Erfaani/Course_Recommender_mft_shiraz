"""Tests for de-duplication, rule scoring and the hybrid engine.

The rule-scoring tests encode the platform's central data principle: **unknown is
not the same as bad**. The institute publishes duration for 7% of courses,
delivery mode for 67% and prerequisites for 40%. If missing data scored as a poor
fit, the catalogue would collapse to a handful of well-documented courses. These
tests fail if that principle is ever broken.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.enums import (
    BudgetBand,
    CourseStatus,
    DeliveryMode,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
    OutcomeType,
    WeeklyTimeBand,
)
from app.models.course import Category, Course
from app.recommender.dedupe import course_family_key, deduplicate
from app.recommender.profile import AnswerSet, UserProfile, build_profile
from app.recommender.rules import (
    NEUTRAL,
    REASON_BUDGET_OVER,
    passes_hard_filters,
    score_budget_fit,
    score_delivery_fit,
    score_level_fit,
    score_rules,
    score_time_fit,
)


def make_course(**overrides) -> Course:
    """Build an in-memory Course. No database involved.

    The engine is a pure function of (profile, courses), which is what makes this
    possible — and is why the defaults here mirror reality: most fields unknown.
    """
    defaults = {
        "id": 1,
        "wp_post_id": 100,
        "slug": "test-course",
        "url": "https://mftshiraz.ir/product/test/",
        "title_fa": "دوره تست",
        "status": CourseStatus.ACTIVE,
        "admin_hidden": False,
        "deleted_at": None,
        "difficulty": DifficultyLevel.BEGINNER,
        "difficulty_confidence": 0.0,
        "delivery_mode": DeliveryMode.UNKNOWN,
        "is_free": False,
        "price_toman": None,
        "sale_price_toman": None,
        "duration_hours": None,
        "duration_weeks": None,
        "sessions_count": None,
        "session_length_hours": None,
        "has_prerequisites": None,
        "provides_certificate": None,
        "keywords": [],
        "learning_objectives": [],
        "prerequisites": [],
        "popularity_score": 0.0,
        "summary": None,
    }
    course = Course()
    for key, value in {**defaults, **overrides}.items():
        setattr(course, key, value)
    # Relationship collections must be assigned explicitly on a detached object.
    course.categories = overrides.get("categories", [])
    course.skills = overrides.get("skills", [])
    course.tags = []
    return course


class TestCohortDeduplication:
    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("حسابداری جامع ویژه بازار کار – گروه 64", "حسابداری جامع ویژه بازار کار – گروه 72"),
            ("فتوشاپ – گروه 64", "فتوشاپ – گروه 12"),
            ("ادمین تخصصی اینستاگرام گروه 5", "ادمین تخصصی اینستاگرام گروه 9"),
            ("حقوق و دستمزد با اکسل – گروه1", "حقوق و دستمزد با اکسل – گروه 3"),
            ("مدیریت برند – گروه 10", "مدیریت برند"),
            # Bracket spacing varies between intakes of the same course.
            (
                "ماشین لرنینگ ( هوش مصنوعی ) Machine Learning – گروه 25",
                "ماشین لرنینگ(هوش مصنوعی) Machine Learning – گروه 23",
            ),
            # One intake repeats a word before the cohort marker.
            (
                "برنامه نویسی با پایتون (جامع) – پایتون گروه 126",
                "برنامه نویسی با پایتون(جامع) – گروه 127",
            ),
        ],
    )
    def test_cohorts_of_one_course_share_a_family(self, first: str, second: str) -> None:
        """The institute publishes each intake as a separate product.

        The bracket-spacing pair is a live failure: those two Machine Learning
        intakes were returned side by side as results #4 and #5, because the
        upstream titles punctuate the parenthetical differently.
        """
        assert course_family_key(first) == course_family_key(second)

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            # CEFR levels are genuinely different courses.
            ("زبان انگلیسی A1.1 – گروه 1", "زبان انگلیسی B2.1 – گروه 1"),
            ("زبان انگلیسی A1.1 – گروه 1", "زبان انگلیسی A1.5 – گروه 1"),
            ("زبان آلمانی A1.1 – گروه 1", "زبان انگلیسی A1.1 – گروه 1"),
            # A numbered package is a sequence, not an intake.
            ("پکیج طراحی کاراکتر 1 (مقدماتی)", "پکیج طراحی کاراکتر 2"),
            # Level words distinguish real courses.
            ("طراحی معماری مقدماتی – گروه 1", "طراحی معماری پیشرفته – گروه 1"),
            # A trailing word that is NOT a repetition must be preserved —
            # otherwise the redundant-word rule would merge distinct offerings.
            ("طراحی معماری – پیشرفته", "طراحی معماری"),
            ("فتوشاپ – حضوری", "فتوشاپ – آنلاین"),
        ],
    )
    def test_distinct_courses_stay_distinct(self, first: str, second: str) -> None:
        """A bare trailing number usually carries level meaning, not a cohort."""
        assert course_family_key(first) != course_family_key(second)

    def test_one_family_cannot_fill_the_result_list(self) -> None:
        """Three cohorts of one course must not occupy three of five slots."""
        pool = [
            ("حسابداری جامع ویژه بازار کار – گروه 64", 0.91),
            ("حسابداری جامع ویژه بازار کار – گروه 72", 0.90),
            ("حسابداری جامع ویژه بازار کار – گروه 80", 0.89),
            ("حسابداری مالیاتی – گروه 21", 0.85),
            ("حقوق و دستمزد با اکسل – گروه1", 0.80),
        ]
        top = deduplicate(pool, title_of=lambda x: x[0], prefer=lambda x: x[1], limit=5)
        assert len(top) == 3
        # The best-scoring member of the family represents it.
        assert top[0][1] == pytest.approx(0.91)


class TestUnknownIsNotBad:
    """Missing upstream data must never be scored as a poor fit."""

    def test_unknown_duration_scores_neutral(self) -> None:
        """Duration is unpublished for ~93% of the catalogue."""
        profile = UserProfile(weekly_time=WeeklyTimeBand.UNDER_3H)
        score, reason = score_time_fit(make_course(duration_hours=None), profile)
        assert score == NEUTRAL
        assert reason is None, "must not claim a schedule fit it cannot verify"

    def test_unknown_delivery_mode_scores_neutral(self) -> None:
        """A third of courses publish no mode; excluding them loses a third."""
        profile = UserProfile(delivery_preference=DeliveryPreference.ONLINE)
        score, reason = score_delivery_fit(
            make_course(delivery_mode=DeliveryMode.UNKNOWN), profile
        )
        assert score == NEUTRAL
        assert reason is None

    def test_unknown_price_is_not_free(self) -> None:
        """A NULL price must never be treated as zero cost."""
        profile = UserProfile(budget=BudgetBand.UNDER_5M)
        score, reason = score_budget_fit(make_course(price_toman=None), profile)
        assert score == NEUTRAL
        assert reason is None

    def test_defaulted_difficulty_is_not_evidence(self) -> None:
        """Difficulty at confidence 0 is a fallback, not a finding."""
        profile = UserProfile(current_level=DifficultyLevel.ADVANCED)
        score, reason = score_level_fit(
            make_course(difficulty=DifficultyLevel.BEGINNER, difficulty_confidence=0.0),
            profile,
        )
        assert score == NEUTRAL
        assert reason is None

    def test_unpriced_course_survives_budget_filter(self) -> None:
        """An unknown price must not be read as "too expensive"."""
        profile = UserProfile(budget=BudgetBand.UNDER_5M)
        verdict = passes_hard_filters(make_course(price_toman=None), profile)
        assert verdict.passed


class TestHardFilters:
    def test_archived_courses_are_excluded(self) -> None:
        """«دوره های برگزاره شده» holds 134 finished offerings."""
        verdict = passes_hard_filters(
            make_course(status=CourseStatus.ARCHIVED), UserProfile()
        )
        assert not verdict.passed
        assert verdict.rejected_by == "status:archived"

    def test_admin_hidden_courses_are_excluded(self) -> None:
        verdict = passes_hard_filters(make_course(admin_hidden=True), UserProfile())
        assert not verdict.passed
        assert verdict.rejected_by == "admin_hidden"

    def test_over_budget_is_excluded_then_relaxable(self) -> None:
        """The fallback pass exists so an empty page is never shown."""
        course = make_course(price_toman=Decimal(9_000_000))
        profile = UserProfile(budget=BudgetBand.UNDER_5M)

        assert not passes_hard_filters(course, profile).passed
        assert passes_hard_filters(course, profile, enforce_budget=False).passed

    def test_delivery_preference_is_never_a_hard_filter(self) -> None:
        """A wrong exclusion is costlier than a missing boost."""
        course = make_course(delivery_mode=DeliveryMode.IN_PERSON)
        profile = UserProfile(delivery_preference=DeliveryPreference.ONLINE)
        assert passes_hard_filters(course, profile).passed


class TestLevelScoring:
    def test_exact_level_match_scores_highest(self) -> None:
        profile = UserProfile(current_level=DifficultyLevel.BEGINNER)
        score, reason = score_level_fit(
            make_course(difficulty=DifficultyLevel.BEGINNER, difficulty_confidence=0.9),
            profile,
        )
        assert score == pytest.approx(1.0)
        assert reason is not None and reason.code == "level_match"

    def test_one_level_stretch_is_rewarded(self) -> None:
        """Users who only see their exact level never progress."""
        profile = UserProfile(current_level=DifficultyLevel.BEGINNER)
        score, reason = score_level_fit(
            make_course(
                difficulty=DifficultyLevel.INTERMEDIATE, difficulty_confidence=0.9
            ),
            profile,
        )
        assert 0.7 <= score < 1.0
        assert reason is not None and reason.code == "level_stretch"

    def test_two_levels_above_is_penalised_with_a_caveat(self) -> None:
        profile = UserProfile(current_level=DifficultyLevel.NONE)
        score, reason = score_level_fit(
            make_course(difficulty=DifficultyLevel.ADVANCED, difficulty_confidence=0.9),
            profile,
        )
        assert score < 0.3
        assert reason is not None and reason.polarity == "negative"


class TestBudgetScoring:
    def test_comfortable_headroom_beats_a_bare_fit(self) -> None:
        profile = UserProfile(budget=BudgetBand.FROM_10M_TO_20M)
        comfortable, _ = score_budget_fit(
            make_course(price_toman=Decimal(8_000_000)), profile
        )
        tight, _ = score_budget_fit(make_course(price_toman=Decimal(19_000_000)), profile)
        assert comfortable > tight

    def test_sale_price_is_what_counts(self) -> None:
        """93% of this catalogue is discounted; the sale price is what is paid."""
        course = make_course(
            price_toman=Decimal(9_000_000), sale_price_toman=Decimal(4_000_000)
        )
        profile = UserProfile(budget=BudgetBand.UNDER_5M)
        assert passes_hard_filters(course, profile).passed
        score, reason = score_budget_fit(course, profile)
        assert score > 0.5
        assert reason is not None and reason.code != REASON_BUDGET_OVER

    def test_unlimited_budget_carries_no_signal(self) -> None:
        profile = UserProfile(budget=BudgetBand.UNLIMITED)
        score, reason = score_budget_fit(
            make_course(price_toman=Decimal(50_000_000)), profile
        )
        assert score == NEUTRAL
        assert reason is None


class TestAggregateScoring:
    def test_weights_renormalise_over_informative_dimensions(self) -> None:
        """A sparse profile must not be dragged toward 0.5 by neutral dimensions.

        With only a budget answered, a well-fitting price should still produce a
        clearly positive score.
        """
        profile = UserProfile(budget=BudgetBand.FROM_10M_TO_20M)
        outcome = score_rules(make_course(price_toman=Decimal(5_000_000)), profile)
        assert outcome.score > 0.7

    def test_sale_reason_is_informational_only(self) -> None:
        """A discount is worth surfacing but must not inflate the fit score."""
        course = make_course(
            price_toman=Decimal(10_000_000), sale_price_toman=Decimal(5_000_000)
        )
        outcome = score_rules(course, UserProfile())
        sale = [r for r in outcome.reasons if r.code == "on_sale"]
        assert sale and sale[0].weight == 0.0
        assert sale[0].detail["discount_percent"] == 50

    def test_interest_mismatch_scores_below_neutral(self) -> None:
        """An explicit topical miss is real evidence, unlike missing data."""
        course = make_course(title_fa="حسابداری مالیاتی", keywords=["مالیات"])
        profile = UserProfile(interests=(InterestArea.PROGRAMMING,))
        outcome = score_rules(course, profile)
        assert outcome.score < NEUTRAL

    def test_interest_match_produces_a_reason(self) -> None:
        course = make_course(
            title_fa="دوره پایتون پیشرفته", keywords=["پایتون", "برنامه نویسی"]
        )
        profile = UserProfile(interests=(InterestArea.PROGRAMMING,))
        outcome = score_rules(course, profile)
        codes = {r.code for r in outcome.reasons}
        assert "interest_match" in codes
        assert outcome.score > NEUTRAL


class TestProfileBuilding:
    def test_builds_from_raw_answers(self) -> None:
        answers = AnswerSet(
            values={
                "goal": ["find_job"],
                "current_level": ["beginner"],
                "interests": ["programming", "artificial_intelligence"],
                "budget": ["from_10m_to_20m"],
                "weekly_time": ["from_5h_to_10h"],
                "delivery_preference": ["in_person"],
                "final_outcomes": ["employment", "upskilling"],
            }
        )
        profile = build_profile(answers)
        assert profile.goal is GoalType.FIND_JOB
        assert profile.current_level is DifficultyLevel.BEGINNER
        assert InterestArea.PROGRAMMING in profile.interests
        assert profile.budget_ceiling_toman == 20_000_000
        assert OutcomeType.EMPLOYMENT in profile.outcomes
        assert profile.is_career_oriented
        assert profile.completeness == pytest.approx(1.0)

    def test_ignores_unrecognised_option_values(self) -> None:
        """Staff may add options faster than the enums are extended."""
        profile = build_profile(
            AnswerSet(values={"goal": ["some_new_goal"], "interests": ["quantum"]})
        )
        assert profile.goal is None
        assert profile.interests == ()

    def test_partial_answers_report_completeness(self) -> None:
        profile = build_profile(AnswerSet(values={"goal": ["immigration"]}))
        assert 0 < profile.completeness < 0.3

    def test_snapshot_round_trips(self) -> None:
        """A stored run must stay explainable after answers change."""
        original = UserProfile(
            goal=GoalType.IMMIGRATION,
            current_level=DifficultyLevel.INTERMEDIATE,
            interests=(InterestArea.FOREIGN_LANGUAGES,),
            budget=BudgetBand.UNDER_5M,
            outcomes=(OutcomeType.IMMIGRATION,),
        )
        restored = UserProfile.from_snapshot(original.to_snapshot())
        assert restored == original
