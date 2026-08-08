"""The derived user profile: questionnaire answers turned into a scoring input.

Keeping this as an immutable dataclass, separate from both the ORM and the API
schemas, means the recommendation engine is a pure function of
``(UserProfile, candidate courses)``. That is what makes the engine unit-testable
without a database and reproducible from a stored ``profile_snapshot``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from common.enums import (
    BudgetBand,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
    OutcomeType,
    WeeklyTimeBand,
    budget_ceiling_toman,
)

# Question keys, matching the seeded `questions.key` values. Defined here so a
# typo surfaces as an import error rather than a silently ignored answer.
QUESTION_GOAL = "goal"
QUESTION_LEVEL = "current_level"
QUESTION_INTERESTS = "interests"
QUESTION_BUDGET = "budget"
QUESTION_WEEKLY_TIME = "weekly_time"
QUESTION_DELIVERY = "delivery_preference"
QUESTION_OUTCOMES = "final_outcomes"


@dataclass(frozen=True, slots=True)
class UserProfile:
    """Everything the engine knows about a user, derived from their answers.

    Every field is optional: the wizard is resumable and a user may request
    results having answered only part of it. Scoring degrades gracefully — an
    unanswered question contributes no signal instead of a wrong one.
    """

    goal: GoalType | None = None
    current_level: DifficultyLevel | None = None
    interests: tuple[InterestArea, ...] = ()
    budget: BudgetBand | None = None
    weekly_time: WeeklyTimeBand | None = None
    delivery_preference: DeliveryPreference | None = None
    outcomes: tuple[OutcomeType, ...] = ()
    #: Free-text elaboration, appended to the semantic query when present.
    free_text: str | None = None

    @property
    def budget_ceiling_toman(self) -> int | None:
        """Maximum affordable price, or ``None`` when unconstrained."""
        return budget_ceiling_toman(self.budget) if self.budget else None

    @property
    def is_career_oriented(self) -> bool:
        """Whether the user's goals are professional rather than recreational."""
        career_goals = {
            GoalType.FIND_JOB,
            GoalType.CHANGE_CAREER,
            GoalType.INCREASE_INCOME,
            GoalType.START_BUSINESS,
        }
        career_outcomes = {
            OutcomeType.EMPLOYMENT,
            OutcomeType.FREELANCING,
            OutcomeType.START_BUSINESS,
        }
        return (self.goal in career_goals) or bool(set(self.outcomes) & career_outcomes)

    @property
    def completeness(self) -> float:
        """Fraction of the seven core questions answered, in 0..1.

        Surfaced to the UI so a partially completed wizard can explain why its
        confidence scores are lower.
        """
        answered = sum(
            1
            for value in (
                self.goal,
                self.current_level,
                self.interests or None,
                self.budget,
                self.weekly_time,
                self.delivery_preference,
                self.outcomes or None,
            )
            if value is not None
        )
        return answered / 7

    def to_snapshot(self) -> dict[str, Any]:
        """Serialise for ``RecommendationRun.profile_snapshot``."""
        return {
            "goal": self.goal.value if self.goal else None,
            "current_level": self.current_level.value if self.current_level else None,
            "interests": [i.value for i in self.interests],
            "budget": self.budget.value if self.budget else None,
            "weekly_time": self.weekly_time.value if self.weekly_time else None,
            "delivery_preference": (
                self.delivery_preference.value if self.delivery_preference else None
            ),
            "outcomes": [o.value for o in self.outcomes],
            "free_text": self.free_text,
            "completeness": round(self.completeness, 3),
        }

    @classmethod
    def from_snapshot(cls, data: dict[str, Any]) -> "UserProfile":
        """Rebuild a profile from a stored snapshot, ignoring unknown values.

        Tolerant by design: an enum member removed in a later release must not
        make historical runs unreadable.
        """
        return cls(
            goal=_coerce(GoalType, data.get("goal")),
            current_level=_coerce(DifficultyLevel, data.get("current_level")),
            interests=tuple(
                v for v in (_coerce(InterestArea, i) for i in data.get("interests") or []) if v
            ),
            budget=_coerce(BudgetBand, data.get("budget")),
            weekly_time=_coerce(WeeklyTimeBand, data.get("weekly_time")),
            delivery_preference=_coerce(
                DeliveryPreference, data.get("delivery_preference")
            ),
            outcomes=tuple(
                v for v in (_coerce(OutcomeType, o) for o in data.get("outcomes") or []) if v
            ),
            free_text=data.get("free_text"),
        )


@dataclass(slots=True)
class AnswerSet:
    """Raw answers keyed by question key, as stored on the session."""

    values: dict[str, list[str]] = field(default_factory=dict)
    free_text: dict[str, str] = field(default_factory=dict)

    def first(self, key: str) -> str | None:
        selected = self.values.get(key) or []
        return selected[0] if selected else None

    def all(self, key: str) -> list[str]:
        return list(self.values.get(key) or [])


def build_profile(answers: AnswerSet) -> UserProfile:
    """Translate raw questionnaire answers into a :class:`UserProfile`.

    Unrecognised option values are dropped rather than raising: the questionnaire
    is data-driven and staff may add options faster than the enums are extended.
    Anything unmapped simply contributes no rule signal, while still reaching the
    semantic layer through the free-text query.
    """
    interests = tuple(
        value
        for value in (
            _coerce(InterestArea, raw) for raw in answers.all(QUESTION_INTERESTS)
        )
        if value is not None
    )
    outcomes = tuple(
        value
        for value in (_coerce(OutcomeType, raw) for raw in answers.all(QUESTION_OUTCOMES))
        if value is not None
    )

    return UserProfile(
        goal=_coerce(GoalType, answers.first(QUESTION_GOAL)),
        current_level=_coerce(DifficultyLevel, answers.first(QUESTION_LEVEL)),
        interests=interests,
        budget=_coerce(BudgetBand, answers.first(QUESTION_BUDGET)),
        weekly_time=_coerce(WeeklyTimeBand, answers.first(QUESTION_WEEKLY_TIME)),
        delivery_preference=_coerce(
            DeliveryPreference, answers.first(QUESTION_DELIVERY)
        ),
        outcomes=outcomes,
        free_text=" ".join(v for v in answers.free_text.values() if v) or None,
    )


def _coerce[E](enum_cls: type[E], raw: str | None) -> E | None:
    """Convert a stored string to an enum member, or ``None`` if unrecognised."""
    if not raw:
        return None
    try:
        return enum_cls(raw)  # type: ignore[call-arg]
    except ValueError:
        return None
