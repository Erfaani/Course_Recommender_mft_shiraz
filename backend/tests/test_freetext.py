"""Free-text reading and its merge with the questionnaire.

Everything here is rule-based (`engine/nlp/freetext.py`); no model is loaded.
"""

from __future__ import annotations

import pytest

from common.enums import (
    DeliveryPreference,
    GoalType,
    InterestArea,
    WeeklyTimeBand,
)
from engine.nlp.freetext import MAX_LENGTH, clean_free_text, extract_signals
from engine.recommender.profile import AnswerSet, build_profile


class TestCleaning:
    def test_contact_details_and_markup_never_reach_storage(self) -> None:
        cleaned = clean_free_text(
            "<b>سلام</b> شماره من 0917 123 4567 و ایمیلم a.b@example.com است\x07"
        )
        assert "0917" not in cleaned
        assert "@" not in cleaned
        assert "<b>" not in cleaned
        assert "\x07" not in cleaned
        assert "سلام" in cleaned

    def test_empty_input_stays_empty(self) -> None:
        assert clean_free_text(None) == ""
        assert clean_free_text("   ") == ""

    def test_long_text_is_bounded(self) -> None:
        assert len(clean_free_text("الف " * 2000)) <= MAX_LENGTH


class TestPersianReading:
    def test_known_skill_wanted_subject_time_and_budget(self) -> None:
        signals = extract_signals(
            "سلام، پایتون بلدم و می‌خواهم هوش مصنوعی یاد بگیرم. هفته‌ای ۴ ساعت وقت دارم "
            "و بودجه‌ام حدود ۶ میلیون تومان است."
        )
        assert signals.interests == (InterestArea.ARTIFICIAL_INTELLIGENCE,)
        assert signals.known_skills == ("python",)
        assert signals.weekly_hours == 4
        assert signals.budget_toman == 6_000_000

    def test_negated_interest_is_a_dislike_not_an_interest(self) -> None:
        signals = extract_signals(
            "به گرافیک علاقه ای ندارم، می‌خواهم حسابداری یاد بگیرم و دنبال کار هستم"
        )
        assert InterestArea.GRAPHIC_DESIGN in signals.disliked_interests
        assert InterestArea.GRAPHIC_DESIGN not in signals.interests
        assert InterestArea.ACCOUNTING in signals.interests
        assert signals.goal == GoalType.FIND_JOB

    def test_language_level_and_goal(self) -> None:
        signals = extract_signals("زبان انگلیسی سطح B1 دارم، برای مهاجرت IELTS میخوام")
        assert signals.goal == GoalType.IMMIGRATION
        assert signals.language_level == "B1"
        assert InterestArea.FOREIGN_LANGUAGES in signals.interests

    def test_upskill_goal(self) -> None:
        signals = extract_signals("حسابدار هستم و می‌خواهم تخصصم را بیشتر کنم و حرفه‌ای‌تر شوم")
        assert signals.goal == GoalType.UPSKILL

    def test_career_change_is_not_upskill(self) -> None:
        signals = extract_signals("می‌خواهم شغلم را عوض کنم و حرفه‌ای‌تر شوم")
        assert signals.goal == GoalType.CHANGE_CAREER

    def test_income_is_not_a_budget(self) -> None:
        signals = extract_signals("درآمدم ۲۰ میلیون است، دنبال دوره اکسل هستم")
        assert signals.budget_toman is None

    def test_correction_carries_the_budget_context(self) -> None:
        signals = extract_signals("بودجه‌ام را اشتباه زدم، در واقع ۱۰ میلیون است")
        assert signals.budget_toman == 10_000_000
        assert "budget" in signals.corrections

    def test_a_course_for_a_child_is_flagged(self) -> None:
        assert extract_signals("برای پسرم ۱۲ ساله دوره رباتیک میخوام").for_minor

    def test_text_without_a_subject_names_none(self) -> None:
        assert not extract_signals("سلام").names_a_subject


class TestEnglishReading:
    def test_known_skill_hours_and_delivery(self) -> None:
        signals = extract_signals(
            "I know HTML and CSS and want to become a web developer, "
            "about 10 hours a week, online only"
        )
        assert signals.known_skills == ("web_basics",)
        assert signals.weekly_hours == 10
        assert signals.delivery == DeliveryPreference.ONLINE


class TestMerge:
    """Structured answers win on explicit numbers unless the text corrects them."""

    def test_text_only_profile_has_interests(self) -> None:
        profile = build_profile(
            AnswerSet(values={}, free_text={"about_you": "می‌خواهم پایتون یاد بگیرم"})
        )
        assert InterestArea.PROGRAMMING in profile.interests
        assert profile.names_a_subject

    def test_ticked_band_beats_a_conflicting_figure(self) -> None:
        profile = build_profile(
            AnswerSet(
                values={"weekly_time": [WeeklyTimeBand.UNDER_3H.value]},
                free_text={"about_you": "هفته‌ای ۱۲ ساعت وقت دارم"},
            )
        )
        assert profile.weekly_time == WeeklyTimeBand.UNDER_3H
        assert profile.weekly_hours < 3
        conflict = next(e for e in profile.interpretation if e["field"] == "weekly_time")
        assert not conflict["applied"]

    def test_an_explicit_correction_beats_the_ticked_answer(self) -> None:
        profile = build_profile(
            AnswerSet(
                values={"budget": ["under_3m"]},
                free_text={"about_you": "بودجه‌ام را اشتباه زدم، در واقع ۱۰ میلیون است"},
            )
        )
        assert profile.budget_exact_toman == 10_000_000
        entry = next(e for e in profile.interpretation if e["field"] == "budget")
        assert entry["applied"]

    def test_a_figure_inside_the_band_refines_it(self) -> None:
        profile = build_profile(
            AnswerSet(
                values={"weekly_time": [WeeklyTimeBand.FROM_5H_TO_10H.value]},
                free_text={"about_you": "هفته‌ای ۶ ساعت وقت دارم"},
            )
        )
        assert profile.weekly_hours == 6

    def test_a_ticked_interest_survives_a_dislike_in_the_text(self) -> None:
        profile = build_profile(
            AnswerSet(
                values={"interests": [InterestArea.GRAPHIC_DESIGN.value]},
                free_text={"about_you": "به گرافیک علاقه ای ندارم"},
            )
        )
        assert InterestArea.GRAPHIC_DESIGN in profile.interests

    @pytest.mark.parametrize("text", ["", None])
    def test_empty_text_changes_nothing(self, text: str | None) -> None:
        answers = {"interests": [InterestArea.ACCOUNTING.value]}
        with_text = build_profile(AnswerSet(values=answers, free_text={"about_you": text or ""}))
        without = build_profile(AnswerSet(values=answers))
        assert with_text.interests == without.interests
        assert not with_text.interpretation
