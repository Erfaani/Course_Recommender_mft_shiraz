"""The derived user profile: questionnaire answers turned into a scoring input.

Keeping this as an immutable dataclass, separate from both the ORM and the API
schemas, means the recommendation engine is a pure function of
``(UserProfile, candidate courses)``. That is what makes the engine unit-testable
without a database and reproducible from a stored ``profile_snapshot``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from common.enums import (
    BudgetBand,
    CertificateImportance,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
    WeeklyTimeBand,
    budget_ceiling_toman,
    weekly_hours,
)

if TYPE_CHECKING:  # pragma: no cover
    from engine.nlp.freetext import TextSignals

# Question keys, matching the seeded `questions.key` values. Defined here so a
# typo surfaces as an import error rather than a silently ignored answer.
QUESTION_GOAL = "goal"
QUESTION_LEVEL = "current_level"
QUESTION_INTERESTS = "interests"
QUESTION_BUDGET = "budget"
QUESTION_WEEKLY_TIME = "weekly_time"
QUESTION_DELIVERY = "delivery_preference"
QUESTION_CERTIFICATE = "certificate_importance"
#: The optional free-text question. Never required, never counted as missing.
QUESTION_ABOUT = "about_you"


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
    certificate_importance: CertificateImportance | None = None
    #: Free-text elaboration, appended to the semantic query when present.
    free_text: str | None = None

    # ------------------------------------------- read from the free text only
    #: Skill ids from ``engine.recommender.curriculum``.
    known_skills: tuple[str, ...] = ()
    unknown_skills: tuple[str, ...] = ()
    wanted_skills: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    language_level: str | None = None
    #: Exact figures the visitor wrote, finer than the questionnaire's bands.
    budget_exact_toman: int | None = None
    budget_is_total: bool = False
    weekly_hours_exact: float | None = None
    for_minor: bool = False
    #: Interests read from the text rather than ticked.
    inferred_interests: tuple[InterestArea, ...] = ()
    #: What was understood, from where, and what was overruled. Shown back to the
    #: visitor so a misreading is visible instead of silently shaping results.
    interpretation: tuple[dict[str, Any], ...] = ()

    @property
    def budget_ceiling_toman(self) -> int | None:
        """Maximum affordable price, or ``None`` when unconstrained."""
        if self.budget_exact_toman is not None:
            return self.budget_exact_toman
        return budget_ceiling_toman(self.budget) if self.budget else None

    @property
    def weekly_hours(self) -> float | None:
        """Hours available per week, or ``None`` when not stated."""
        if self.weekly_hours_exact is not None:
            return self.weekly_hours_exact
        return weekly_hours(self.weekly_time) if self.weekly_time else None

    @property
    def broad_interests(self) -> tuple[InterestArea, ...]:
        """Interests to be matched by their whole vocabulary.

        Someone who *wrote* «منابع انسانی» asked for that, not for everything
        filed under management. An interest they ticked stays broad.
        """
        from engine.recommender.curriculum import SKILL_INTERESTS

        specific = {i for s in self.wanted_skills for i in SKILL_INTERESTS.get(s, ())}
        return tuple(
            i for i in self.interests if not (i in self.inferred_interests and i in specific)
        )

    @property
    def names_a_subject(self) -> bool:
        """Whether there is anything topical to recommend from."""
        return bool(self.interests or self.wanted_skills or self.languages)

    @property
    def is_career_oriented(self) -> bool:
        """Whether the user's goal is professional rather than recreational."""
        career_goals = {
            GoalType.FIND_JOB,
            GoalType.CHANGE_CAREER,
            GoalType.UPSKILL,
            GoalType.INCREASE_INCOME,
            GoalType.START_BUSINESS,
        }
        return self.goal in career_goals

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
                self.certificate_importance,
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
            "certificate_importance": (
                self.certificate_importance.value if self.certificate_importance else None
            ),
            "free_text": self.free_text,
            "known_skills": list(self.known_skills),
            "unknown_skills": list(self.unknown_skills),
            "wanted_skills": list(self.wanted_skills),
            "languages": list(self.languages),
            "language_level": self.language_level,
            "budget_exact_toman": self.budget_exact_toman,
            "budget_is_total": self.budget_is_total,
            "weekly_hours_exact": self.weekly_hours_exact,
            "for_minor": self.for_minor,
            "inferred_interests": [i.value for i in self.inferred_interests],
            "interpretation": list(self.interpretation),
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
            certificate_importance=_coerce(
                CertificateImportance, data.get("certificate_importance")
            ),
            free_text=data.get("free_text"),
            known_skills=tuple(data.get("known_skills") or ()),
            unknown_skills=tuple(data.get("unknown_skills") or ()),
            wanted_skills=tuple(data.get("wanted_skills") or ()),
            languages=tuple(data.get("languages") or ()),
            language_level=data.get("language_level"),
            budget_exact_toman=data.get("budget_exact_toman"),
            budget_is_total=bool(data.get("budget_is_total")),
            weekly_hours_exact=data.get("weekly_hours_exact"),
            for_minor=bool(data.get("for_minor")),
            inferred_interests=tuple(
                v
                for v in (
                    _coerce(InterestArea, i) for i in data.get("inferred_interests") or []
                )
                if v
            ),
            interpretation=tuple(data.get("interpretation") or ()),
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

    from engine.nlp.freetext import extract_signals

    text = " ".join(v for v in answers.free_text.values() if v).strip() or None
    signals = extract_signals(text)
    log: list[dict[str, Any]] = []

    goal = _settle(
        "goal", _coerce(GoalType, answers.first(QUESTION_GOAL)), signals.goal, signals, log
    )
    level = _settle(
        "current_level",
        _coerce(DifficultyLevel, answers.first(QUESTION_LEVEL)),
        signals.level,
        signals,
        log,
    )
    delivery = _settle(
        "delivery_preference",
        _coerce(DeliveryPreference, answers.first(QUESTION_DELIVERY)),
        signals.delivery,
        signals,
        log,
    )
    certificate = _settle(
        "certificate_importance",
        _coerce(CertificateImportance, answers.first(QUESTION_CERTIFICATE)),
        signals.certificate,
        signals,
        log,
    )
    budget, budget_exact = _settle_number(
        "budget",
        _coerce(BudgetBand, answers.first(QUESTION_BUDGET)),
        signals.budget_toman,
        _BUDGET_FLOORS,
        signals,
        log,
    )
    weekly, hours_exact = _settle_number(
        "weekly_time",
        _coerce(WeeklyTimeBand, answers.first(QUESTION_WEEKLY_TIME)),
        signals.weekly_hours,
        _WEEKLY_FLOORS,
        signals,
        log,
    )

    # Ticked interests come first and are never dropped; the text can add to
    # them, because someone who writes about a subject is asking about it.
    merged = list(interests)
    for interest in signals.interests:
        if interest not in merged and len(merged) < _MAX_INTERESTS:
            merged.append(interest)
            log.append(_entry("interests", interest.value, "text", applied=True))
    for interest in signals.disliked_interests:
        if interest in interests:
            log.append(
                _entry("interests", interest.value, "text", applied=False, conflict=interest.value)
            )

    for name, values in (
        ("known_skills", signals.known_skills),
        ("unknown_skills", signals.unknown_skills),
        ("wanted_skills", signals.wanted_skills),
        ("language", signals.languages),
        ("language_level", (signals.language_level,) if signals.language_level else ()),
    ):
        log.extend(_entry(name, value, "text", applied=True) for value in values)

    evidence = {(r.field, r.value): r.evidence for r in signals.readings}
    by_field = {r.field: r.evidence for r in signals.readings}
    skill_fields = {
        "known_skills": "skill_known", "unknown_skills": "skill_unknown", "wanted_skills": "skill_want",
    }
    for entry in log:
        name = skill_fields.get(entry["field"], entry["field"])
        entry["evidence"] = evidence.get((name, str(entry["value"]))) or by_field.get(name)

    return UserProfile(
        goal=goal,
        current_level=level,
        interests=tuple(merged),
        budget=budget,
        weekly_time=weekly,
        delivery_preference=delivery,
        certificate_importance=certificate,
        free_text=text,
        known_skills=signals.known_skills,
        unknown_skills=signals.unknown_skills,
        wanted_skills=signals.wanted_skills,
        languages=signals.languages,
        language_level=signals.language_level,
        budget_exact_toman=budget_exact,
        budget_is_total=budget_exact is not None and signals.budget_is_total,
        weekly_hours_exact=hours_exact,
        for_minor=signals.for_minor,
        inferred_interests=tuple(i for i in merged if i not in interests),
        interpretation=tuple(log),
    )


#: More than this and the results stop being about anything in particular.
_MAX_INTERESTS = 5

#: Lower bound of each band, used to place an exact figure from the text.
_BUDGET_FLOORS: tuple[tuple[float, BudgetBand], ...] = (
    (20_000_001, BudgetBand.UNLIMITED),
    (10_000_001, BudgetBand.FROM_10M_TO_20M),
    (6_000_001, BudgetBand.FROM_6M_TO_10M),
    (3_000_001, BudgetBand.FROM_3M_TO_6M),
    (0, BudgetBand.UNDER_3M),
)
_WEEKLY_FLOORS: tuple[tuple[float, WeeklyTimeBand], ...] = (
    (10.01, WeeklyTimeBand.OVER_10H),
    (5.01, WeeklyTimeBand.FROM_5H_TO_10H),
    (3, WeeklyTimeBand.FROM_3H_TO_5H),
    (0, WeeklyTimeBand.UNDER_3H),
)


def _entry(
    name: str, value: Any, source: str, *, applied: bool, conflict: Any = None
) -> dict[str, Any]:
    return {
        "field": name,
        "value": value,
        "source": source,
        "applied": applied,
        # The answer that won, when the text was overruled (or lost to it).
        "conflicts_with": conflict,
        "evidence": None,
    }


def _settle[E](
    name: str, answered: E | None, written: E | None, signals: "TextSignals", log: list
) -> E | None:
    """Combine a ticked answer with what the text says.

    The ticked answer wins: it was a direct reply to a direct question, while the
    text was interpreted. The exception is an explicit correction («در واقع …»).
    """
    if written is None:
        return answered
    if answered is None or answered == written:
        if answered is None:
            log.append(_entry(name, written.value, "text", applied=True))
        return written
    if name in signals.corrections:
        log.append(
            _entry(name, written.value, "text", applied=True, conflict=answered.value)
        )
        return written
    log.append(_entry(name, written.value, "text", applied=False, conflict=answered.value))
    return answered


def _settle_number[E](
    name: str,
    answered: E | None,
    written: float | None,
    floors: tuple[tuple[float, E], ...],
    signals: "TextSignals",
    log: list,
) -> tuple[E | None, Any]:
    """Like :func:`_settle`, for a band and an exact figure.

    A figure inside the ticked band only sharpens it, so both are kept.
    """
    if written is None:
        return answered, None
    band = next(band for floor, band in floors if written >= floor)
    if answered is None or answered == band or name in signals.corrections:
        conflict = answered.value if answered not in (None, band) else None
        log.append(_entry(name, written, "text", applied=True, conflict=conflict))
        return band, written
    log.append(_entry(name, written, "text", applied=False, conflict=answered.value))
    return answered, None


def _coerce[E](enum_cls: type[E], raw: str | None) -> E | None:
    """Convert a stored string to an enum member, or ``None`` if unrecognised."""
    if not raw:
        return None
    try:
        return enum_cls(raw)  # type: ignore[call-arg]
    except ValueError:
        return None
