"""Rule-based filtering and scoring.

Two distinct jobs, deliberately kept apart:

**Hard filters** (:func:`passes_hard_filters`) remove courses that are genuinely
unsuitable — archived, hidden, or beyond a stated budget. These are the only
constraints allowed to *eliminate* a course.

**Soft scores** (:func:`score_rules`) produce a 0..1 fit score with reason codes.

The governing principle is **unknown is not the same as bad**. The integration
audit established that the institute publishes duration for only 7% of courses,
delivery mode for 67%, and prerequisites for 40%. If missing data were scored as
a poor fit, the catalogue would collapse to a handful of well-documented courses
and the recommendations would be worse, not safer. So every scorer returns a
*neutral* score for missing data and records no reason code either way — the user
is never told a course "fits their schedule" on the basis of a field nobody filled
in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from common.enums import (
    CourseStatus,
    DeliveryMode,
    DeliveryPreference,
    DifficultyLevel,
    OutcomeType,
    difficulty_rank,
    weekly_hours,
)
from catalog.models import Course
from engine.nlp.persian import normalize
from engine.recommender.profile import UserProfile
from engine.recommender.taxonomy import (
    CERTIFICATE_SENSITIVE_OUTCOMES,
    INTEREST_KEYWORDS,
    NON_SUBJECT_CATEGORY_NAMES,
    category_names_for_interests,
)

#: Neutral score for an unknowable dimension. Mid-range, so a course with
#: missing data is neither promoted nor buried relative to one that fits.
NEUTRAL = 0.5

# Reason codes. The frontend maps each to a Persian sentence, so no user-facing
# text lives in the engine. Kept as constants to keep the two sides in sync.
REASON_LEVEL_MATCH = "level_match"
REASON_LEVEL_STRETCH = "level_stretch"
REASON_LEVEL_TOO_ADVANCED = "level_too_advanced"
REASON_BUDGET_FIT = "budget_fit"
REASON_BUDGET_COMFORTABLE = "budget_comfortable"
REASON_BUDGET_OVER = "budget_over"
REASON_INTEREST_MATCH = "interest_match"
REASON_NO_PREREQUISITES = "no_prerequisites"
REASON_DELIVERY_MATCH = "delivery_match"
REASON_CERTIFICATE = "certificate_offered"
REASON_CAREER_RELEVANT = "career_relevant"
REASON_POPULAR = "popular_choice"
REASON_ON_SALE = "on_sale"
REASON_TIME_FIT = "time_fit"


@dataclass(slots=True)
class Reason:
    """One machine-readable justification for (or against) a recommendation."""

    code: str
    #: ``"positive"`` or ``"negative"``. Negative reasons are shown as caveats.
    polarity: str
    #: Contribution of this reason to the rule score, for auditing.
    weight: float
    #: Structured values the frontend interpolates into the Persian sentence,
    #: e.g. ``{"price": 5850000}``.
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "polarity": self.polarity,
            "weight": round(self.weight, 4),
            "detail": self.detail,
        }


@dataclass(slots=True)
class RuleOutcome:
    """Result of rule scoring for a single course."""

    score: float
    reasons: list[Reason]

    @property
    def positive_reasons(self) -> list[Reason]:
        return [r for r in self.reasons if r.polarity == "positive"]


# --------------------------------------------------------------- hard filters


@dataclass(slots=True)
class FilterVerdict:
    """Why a course was excluded, for the admin diagnostics view."""

    passed: bool
    rejected_by: str | None = None


def passes_hard_filters(
    course: Course, profile: UserProfile, *, enforce_budget: bool = True
) -> FilterVerdict:
    """Decide whether a course is eligible at all.

    Args:
        enforce_budget: Set ``False`` on a fallback pass. When a strict pass
            returns nothing, the engine relaxes budget rather than showing an
            empty result page, and flags the run with ``used_fallback``.

    Note:
        Delivery preference is **not** a hard filter. 33% of courses have no
        published delivery mode, and excluding them on absent data would discard
        a third of the catalogue. It is scored instead.
    """
    if course.status is not CourseStatus.ACTIVE:
        return FilterVerdict(False, f"status:{course.status.value}")
    if course.admin_hidden:
        return FilterVerdict(False, "admin_hidden")
    if course.deleted_at is not None:
        return FilterVerdict(False, "deleted")

    if enforce_budget and profile.budget_ceiling_toman is not None:
        price = course.effective_price
        # Only a *known* price can breach a budget. An unpriced course stays
        # eligible and is scored neutrally.
        if price is not None and price > Decimal(profile.budget_ceiling_toman):
            return FilterVerdict(False, "over_budget")

    return FilterVerdict(True)


# ---------------------------------------------------------------- soft scores


def score_level_fit(course: Course, profile: UserProfile) -> tuple[float, Reason | None]:
    """Score how well the course's difficulty matches the user's current level.

    A small upward stretch is treated as desirable rather than penalised: a
    beginner taking an intermediate course is normal progression, and users who
    only ever see their exact level never advance.
    """
    if profile.current_level is None:
        return NEUTRAL, None
    # A difficulty we merely defaulted to (confidence 0) is not evidence.
    if course.difficulty_confidence <= 0.0:
        return NEUTRAL, None

    gap = difficulty_rank(course.difficulty) - difficulty_rank(profile.current_level)

    if gap == 0:
        return 1.0, Reason(
            REASON_LEVEL_MATCH,
            "positive",
            1.0,
            {"level": course.difficulty.value},
        )
    if gap == 1:
        return 0.8, Reason(
            REASON_LEVEL_STRETCH,
            "positive",
            0.8,
            {"level": course.difficulty.value},
        )
    if gap == -1:
        # Below the user's level: safe, but unlikely to teach them much.
        return 0.45, None
    if gap >= 2:
        return 0.15, Reason(
            REASON_LEVEL_TOO_ADVANCED,
            "negative",
            0.15,
            {"level": course.difficulty.value, "gap": gap},
        )
    return 0.25, None


def score_budget_fit(course: Course, profile: UserProfile) -> tuple[float, Reason | None]:
    """Score affordability, rewarding comfortable headroom over a bare fit."""
    ceiling = profile.budget_ceiling_toman
    price = course.effective_price

    if price is None:
        # Price is 100% covered in practice, so this is rare — but a NULL price
        # must not be scored as free.
        return NEUTRAL, None
    if ceiling is None:
        # "محدودیتی ندارم": every course is affordable, so this carries no signal.
        return NEUTRAL, None

    ratio = float(price) / ceiling
    if ratio > 1.0:
        return 0.0, Reason(
            REASON_BUDGET_OVER, "negative", 0.0, {"price": int(price), "ceiling": ceiling}
        )
    if ratio <= 0.6:
        return 1.0, Reason(
            REASON_BUDGET_COMFORTABLE,
            "positive",
            1.0,
            {"price": int(price), "ceiling": ceiling},
        )
    return 0.75, Reason(
        REASON_BUDGET_FIT, "positive", 0.75, {"price": int(price), "ceiling": ceiling}
    )


def score_interest_match(
    course: Course, profile: UserProfile
) -> tuple[float, Reason | None]:
    """Score topical overlap between the course and the user's interests.

    Matches on course text and keywords first, since the upstream categories are
    too coarse to separate related subjects — «کامپیوتر و ICT» covers programming,
    networking and security alike.
    """
    if not profile.interests:
        return NEUTRAL, None

    haystack = normalize(
        " ".join(
            filter(
                None,
                [
                    course.title_fa,
                    course.summary or "",
                    " ".join(course.keywords or []),
                    " ".join(skill.name_fa for skill in course.skills),
                ],
            )
        ),
        keep_newlines=False,
    )
    course_category_names = {
        normalize(c.name_fa, keep_newlines=False)
        for c in course.categories
        if c.name_fa not in NON_SUBJECT_CATEGORY_NAMES
    }

    matched: list[str] = []
    hit_count = 0
    for interest in profile.interests:
        keywords = INTEREST_KEYWORDS.get(interest, ())
        hits = sum(1 for kw in keywords if normalize(kw, keep_newlines=False) in haystack)
        category_hit = bool(
            category_names_for_interests([interest])
            & {normalize(n, keep_newlines=False) for n in course_category_names}
        )
        if hits or category_hit:
            matched.append(interest.value)
            hit_count += hits + (2 if category_hit else 0)

    if not matched:
        # An explicit topical miss, unlike missing data — this is real evidence
        # the course is off-target, so it scores below neutral.
        return 0.2, None

    # Saturating curve: the first couple of matches matter most.
    strength = min(1.0, 0.55 + 0.15 * hit_count)
    return strength, Reason(
        REASON_INTEREST_MATCH, "positive", strength, {"interests": matched}
    )


def score_prerequisite_fit(
    course: Course, profile: UserProfile
) -> tuple[float, Reason | None]:
    """Reward courses that explicitly require no background, for novices.

    Only the explicit ``False`` is rewarded. ``None`` means the page is silent,
    which is not a promise the platform should make on the institute's behalf.
    """
    if course.has_prerequisites is None:
        return NEUTRAL, None

    novice = profile.current_level in (DifficultyLevel.NONE, DifficultyLevel.BEGINNER)
    if course.has_prerequisites is False:
        if novice:
            return 1.0, Reason(REASON_NO_PREREQUISITES, "positive", 1.0)
        return 0.6, None
    # Prerequisites exist: a concern for a novice, unremarkable otherwise.
    return (0.25, None) if novice else (0.55, None)


def score_delivery_fit(
    course: Course, profile: UserProfile
) -> tuple[float, Reason | None]:
    """Score delivery-mode compatibility.

    ``DeliveryMode.UNKNOWN`` scores neutral — a third of the catalogue publishes
    no mode, and a wrong exclusion here is far costlier than a missing boost.
    """
    preference = profile.delivery_preference
    if preference is None or preference is DeliveryPreference.NO_PREFERENCE:
        return NEUTRAL, None
    if course.delivery_mode is DeliveryMode.UNKNOWN:
        return NEUTRAL, None

    wanted = (
        DeliveryMode.IN_PERSON
        if preference is DeliveryPreference.IN_PERSON
        else DeliveryMode.ONLINE
    )
    if course.delivery_mode is wanted or course.delivery_mode is DeliveryMode.HYBRID:
        return 1.0, Reason(
            REASON_DELIVERY_MATCH,
            "positive",
            1.0,
            {"mode": course.delivery_mode.value},
        )
    # A stated mismatch is real evidence, but still only a soft penalty: the user
    # may accept it, and the caveat is shown to them.
    return 0.2, None


def score_time_fit(course: Course, profile: UserProfile) -> tuple[float, Reason | None]:
    """Score the course against the user's weekly availability.

    **This is deliberately almost always neutral.** The audit measured duration
    coverage at 7%: the institute does not publish course length. Filtering or
    penalising on it would eliminate the catalogue on absent data, so a boost is
    given only where a real duration exists and genuinely fits.
    """
    if profile.weekly_time is None or course.duration_hours is None:
        return NEUTRAL, None

    weekly_capacity = weekly_hours(profile.weekly_time)
    weeks = course.duration_weeks
    if weeks and weeks > 0:
        required_weekly = course.duration_hours / weeks
    elif course.sessions_count and course.session_length_hours:
        # Assume one session per week, the institute's usual cadence.
        required_weekly = course.session_length_hours
    else:
        return NEUTRAL, None

    if required_weekly <= weekly_capacity:
        return 1.0, Reason(
            REASON_TIME_FIT,
            "positive",
            1.0,
            {"required_weekly": round(required_weekly, 1), "available": weekly_capacity},
        )
    if required_weekly <= weekly_capacity * 1.5:
        return 0.6, None
    return 0.3, None


def score_outcome_fit(course: Course, profile: UserProfile) -> tuple[float, Reason | None]:
    """Score alignment with the user's intended outcome.

    A recognised certificate is genuinely decisive for employment, immigration
    and further study, so it is rewarded for those users specifically rather than
    being treated as universally good.
    """
    if not profile.outcomes:
        return NEUTRAL, None

    wants_certificate = bool(set(profile.outcomes) & CERTIFICATE_SENSITIVE_OUTCOMES)
    if wants_certificate and course.provides_certificate:
        return 1.0, Reason(
            REASON_CERTIFICATE,
            "positive",
            1.0,
            {"certificate": course.certificate_name},
        )
    if OutcomeType.UPSKILLING in profile.outcomes:
        return 0.7, None
    if profile.is_career_oriented and course.provides_certificate:
        return 0.8, Reason(REASON_CAREER_RELEVANT, "positive", 0.8)
    return NEUTRAL, None


# ------------------------------------------------------------------ aggregate

#: Relative influence of each rule dimension. Time fit is weighted low on
#: purpose: with 7% duration coverage it is nearly always neutral, and giving it
#: real weight would mostly add noise.
RULE_WEIGHTS: dict[str, float] = {
    "interest": 0.30,
    "level": 0.20,
    "budget": 0.20,
    "outcome": 0.12,
    "prerequisite": 0.08,
    "delivery": 0.06,
    "time": 0.04,
}


def score_rules(course: Course, profile: UserProfile) -> RuleOutcome:
    """Compute the weighted rule score and collect its reason codes.

    Only dimensions that produced a *signal* contribute. Weights are renormalised
    over the contributing subset, so a profile that answered three questions is
    scored on those three rather than being dragged toward 0.5 by four neutrals.
    """
    scorers = (
        ("interest", score_interest_match),
        ("level", score_level_fit),
        ("budget", score_budget_fit),
        ("outcome", score_outcome_fit),
        ("prerequisite", score_prerequisite_fit),
        ("delivery", score_delivery_fit),
        ("time", score_time_fit),
    )

    reasons: list[Reason] = []
    weighted_total = 0.0
    weight_used = 0.0

    for name, scorer in scorers:
        value, reason = scorer(course, profile)
        weight = RULE_WEIGHTS[name]
        if reason is not None:
            reasons.append(reason)
        # A bare-neutral result with no reason carries no information; excluding
        # it from the denominator keeps informative dimensions decisive.
        if reason is None and value == NEUTRAL:
            continue
        weighted_total += value * weight
        weight_used += weight

    score = weighted_total / weight_used if weight_used > 0 else NEUTRAL

    # Sale price is a genuine, checkable incentive worth surfacing.
    if course.sale_price_toman is not None and course.price_toman:
        discount = 1 - float(course.sale_price_toman) / float(course.price_toman)
        if discount >= 0.05:
            reasons.append(
                Reason(
                    REASON_ON_SALE,
                    "positive",
                    0.0,  # Informational: does not alter the fit score.
                    {
                        "discount_percent": round(discount * 100),
                        "sale_price": int(course.sale_price_toman),
                        "original_price": int(course.price_toman),
                    },
                )
            )

    return RuleOutcome(score=_clamp(score), reasons=reasons)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))
