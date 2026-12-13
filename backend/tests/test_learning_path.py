"""The roadmap planner and the skill graph it plans over.

Courses are in-memory stand-ins (see `make_course` in test_recommender.py): the
planner reads attributes and never queries the database.
"""

from __future__ import annotations

from decimal import Decimal
from itertools import count

import pytest

from common.enums import BudgetBand, DifficultyLevel, InterestArea
from engine.recommender.curriculum import (
    SKILLS,
    TRACKS,
    ancestors,
    cefr_rung,
    is_course_product,
    skills_taught,
    validate_curriculum,
)
from engine.recommender.learning_path import LearningPathBuilder
from engine.recommender.profile import AnswerSet, build_profile
from evaluation.metrics import ndcg_at_k, precision_at_k, recall_at_k
from tests.test_recommender import make_course

_ids = count(1)


def course(title: str, **fields):
    defaults = {
        "id": next(_ids),
        "learning_objectives": [],
        "prerequisites": [],
        "course_format": "course",
    }
    defaults.update(fields)
    fake = make_course(title_fa=title)
    for name, value in defaults.items():
        object.__setattr__(fake, name, value) if hasattr(fake, name) else None
    return _Course(fake, defaults)


class _Course:
    """Adds the few attributes the planner reads beyond the rule scorer's."""

    def __init__(self, base, extra: dict) -> None:
        self._base = base
        self.__dict__.update(extra)

    def __getattr__(self, name):
        return getattr(self._base, name)


def profile(**answers):
    values = {key: [value] if isinstance(value, str) else value for key, value in answers.items()}
    text = values.pop("text", None)
    return build_profile(AnswerSet(values=values, free_text={"about_you": text[0]} if text else {}))


PYTHON = "آموزش برنامه نویسی پایتون"
DJANGO = "آموزش جنگو Django"
HTML = "آموزش HTML و CSS"


class TestSkillGraph:
    def test_curriculum_has_no_broken_references_or_cycles(self) -> None:
        assert validate_curriculum() == []

    def test_every_track_target_is_a_known_skill(self) -> None:
        for track in TRACKS:
            for skill in track.targets:
                assert skill in SKILLS, (track.id, skill)

    def test_titles_map_to_skills(self) -> None:
        assert "python" in skills_taught(PYTHON)
        assert "django" in skills_taught(DJANGO)

    def test_django_builds_on_python(self) -> None:
        assert "python" in ancestors("django")

    def test_books_are_not_courses(self) -> None:
        assert not is_course_product("کتاب آموزش پایتون")

    def test_cefr_levels_are_ordered(self) -> None:
        a1, b1 = cefr_rung("زبان انگلیسی سطح A1"), cefr_rung("زبان انگلیسی سطح B1")
        assert a1 is not None and b1 is not None and a1 < b1


class TestPlanner:
    builder = LearningPathBuilder()

    def test_prerequisite_comes_first(self) -> None:
        courses = [course(DJANGO), course(PYTHON), course(HTML)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value, current_level="none"),
            InterestArea.PROGRAMMING,
        )
        titles = [step.course.title_fa for step in plan.steps if step.course]
        assert titles.index(PYTHON) < titles.index(DJANGO)

    def test_a_known_skill_is_skipped_and_shown_as_assumed(self) -> None:
        courses = [course(DJANGO), course(PYTHON), course(HTML)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value, text="پایتون بلدم"),
            InterestArea.PROGRAMMING,
        )
        titles = [step.course.title_fa for step in plan.steps if step.course]
        assert PYTHON not in titles
        assert any(a.basis == "stated" for a in plan.assumed)

    def test_a_missing_prerequisite_is_a_gap_not_an_invented_course(self) -> None:
        courses = [course(DJANGO)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value, current_level="none"),
            InterestArea.PROGRAMMING,
        )
        planned = {step.course.title_fa for step in plan.steps if step.course}
        assert planned <= {DJANGO}
        assert plan.gaps, "Python has no course, so it must be reported as a gap"

    def test_every_step_course_comes_from_the_catalogue(self) -> None:
        courses = [course(DJANGO), course(PYTHON), course(HTML)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value),
            InterestArea.PROGRAMMING,
        )
        ids = {c.id for c in courses}
        for step in plan.steps:
            assert step.course is None or step.course.id in ids

    def test_no_course_appears_twice(self) -> None:
        courses = [course(DJANGO), course(PYTHON), course(HTML), course(PYTHON + " گروه 2")]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value),
            InterestArea.PROGRAMMING,
        )
        skills = [step.skill_fa for step in plan.steps]
        assert len(skills) == len(set(skills))

    def test_over_budget_step_is_flagged_not_hidden(self) -> None:
        courses = [course(PYTHON, price_toman=Decimal(9_000_000)), course(DJANGO)]
        plan = self.builder.plan(
            courses,
            profile(
                interests=InterestArea.PROGRAMMING.value,
                budget=BudgetBand.UNDER_3M.value,
                current_level="none",
            ),
            InterestArea.PROGRAMMING,
        )
        python_step = next(s for s in plan.steps if s.course and s.course.title_fa == PYTHON)
        assert python_step.over_budget

    def test_steps_belong_to_declared_phases(self) -> None:
        courses = [course(DJANGO), course(PYTHON), course(HTML)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value),
            InterestArea.PROGRAMMING,
        )
        phases = {phase.number for phase in plan.phases}
        assert all(step.phase_number in phases for step in plan.steps)
        assert plan.disclaimer_fa

    def test_unknown_duration_gives_no_week_estimate(self) -> None:
        courses = [course(DJANGO), course(PYTHON)]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.PROGRAMMING.value, weekly_time="from_5h_to_10h"),
            InterestArea.PROGRAMMING,
        )
        assert plan.estimated_weeks is None

    def test_nothing_to_plan_returns_none(self) -> None:
        plan = self.builder.plan([], profile(), InterestArea.PHOTOGRAPHY)
        assert plan is None or (not plan.steps and plan.gaps)

    def test_language_ladder_starts_at_the_bottom_for_a_beginner(self) -> None:
        courses = [course("زبان انگلیسی سطح B1"), course("زبان انگلیسی سطح A1"), course("زبان انگلیسی سطح A2")]
        plan = self.builder.plan(
            courses,
            profile(interests=InterestArea.FOREIGN_LANGUAGES.value, current_level="none"),
            InterestArea.FOREIGN_LANGUAGES,
        )
        titles = [s.course.title_fa for s in plan.steps if s.course]
        assert titles[0].endswith("A1")


class TestMetrics:
    def test_precision_divides_by_k_so_a_short_list_is_not_flattered(self) -> None:
        assert precision_at_k([2, 0], 4) == pytest.approx(0.25)

    def test_recall_is_bounded_by_reachable_courses(self) -> None:
        assert recall_at_k([1, 1, 0, 0, 0], total_relevant=12, k=5) == pytest.approx(0.4)
        assert recall_at_k([1, 0], total_relevant=1, k=5) == pytest.approx(1.0)
        assert recall_at_k([0], total_relevant=0, k=5) == 0.0

    def test_ndcg_is_one_for_the_ideal_order_and_lower_otherwise(self) -> None:
        assert ndcg_at_k([2, 1, 0], [2, 1, 0], 3) == pytest.approx(1.0)
        assert ndcg_at_k([0, 1, 2], [2, 1, 0], 3) < 1.0
        assert ndcg_at_k([0, 0], [], 3) == 0.0
