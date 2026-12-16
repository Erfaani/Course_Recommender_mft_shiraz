"""Domain enumerations shared by models, serializers and the engine.

Ported 1:1 from the previous FastAPI build's `app/domain/enums.py`. Values are
still lowercase ASCII strings — the exact bytes previously stored by
SQLAlchemy's `pg_enum()` helper — so an existing Postgres database populated
by the old backend loads unchanged under these `CharField(choices=...)`
columns. Persian labels stay out of here; they live in the frontend and in
`common/labels.py`.
"""

from __future__ import annotations

from django.db import models

# --------------------------------------------------------------------- courses


class CourseStatus(models.TextChoices):
    ACTIVE = "active"
    ARCHIVED = "archived"
    HIDDEN = "hidden"
    DELETED = "deleted"
    DRAFT = "draft"


class DifficultyLevel(models.TextChoices):
    NONE = "none"
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


_DIFFICULTY_RANK: dict[str, int] = {
    DifficultyLevel.NONE: 0,
    DifficultyLevel.BEGINNER: 1,
    DifficultyLevel.INTERMEDIATE: 2,
    DifficultyLevel.ADVANCED: 3,
}


def difficulty_rank(level: str) -> int:
    return _DIFFICULTY_RANK[level]


class DeliveryMode(models.TextChoices):
    IN_PERSON = "in_person"
    ONLINE = "online"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


class CourseFormat(models.TextChoices):
    COURSE = "course"
    WORKSHOP = "workshop"
    SEMINAR = "seminar"
    BOOTCAMP = "bootcamp"


# ------------------------------------------------------------- questionnaire


class GoalType(models.TextChoices):
    FIND_JOB = "find_job"
    CHANGE_CAREER = "change_career"
    UPSKILL = "upskill"
    IMMIGRATION = "immigration"
    INCREASE_INCOME = "increase_income"
    START_BUSINESS = "start_business"
    PERSONAL_INTEREST = "personal_interest"


class CertificateImportance(models.TextChoices):
    ESSENTIAL = "essential"
    NICE_TO_HAVE = "nice_to_have"
    NOT_IMPORTANT = "not_important"


class BudgetBand(models.TextChoices):
    UNDER_3M = "under_3m"
    FROM_3M_TO_6M = "from_3m_to_6m"
    FROM_6M_TO_10M = "from_6m_to_10m"
    FROM_10M_TO_20M = "from_10m_to_20m"
    UNLIMITED = "unlimited"


# Bracket boundaries were re-derived from the live catalogue's actual price
# distribution (132 priced, active courses; median ~5.7M, 90th percentile
# ~18.4M), not chosen as round numbers first: the original 5M/10M/20M split
# put 78% of the catalogue in its bottom two bands and only 6% above 20M.
# These bands split it roughly 20/35/24/16/6.
_BUDGET_CEILING: dict[str, int | None] = {
    BudgetBand.UNDER_3M: 3_000_000,
    BudgetBand.FROM_3M_TO_6M: 6_000_000,
    BudgetBand.FROM_6M_TO_10M: 10_000_000,
    BudgetBand.FROM_10M_TO_20M: 20_000_000,
    BudgetBand.UNLIMITED: None,
}


def budget_ceiling_toman(band: str) -> int | None:
    return _BUDGET_CEILING[band]


class WeeklyTimeBand(models.TextChoices):
    UNDER_3H = "under_3h"
    FROM_3H_TO_5H = "from_3h_to_5h"
    FROM_5H_TO_10H = "from_5h_to_10h"
    OVER_10H = "over_10h"


_WEEKLY_HOURS: dict[str, float] = {
    WeeklyTimeBand.UNDER_3H: 2.0,
    WeeklyTimeBand.FROM_3H_TO_5H: 4.0,
    WeeklyTimeBand.FROM_5H_TO_10H: 7.5,
    WeeklyTimeBand.OVER_10H: 12.0,
}


def weekly_hours(band: str) -> float:
    return _WEEKLY_HOURS[band]


class DeliveryPreference(models.TextChoices):
    IN_PERSON = "in_person"
    ONLINE = "online"
    NO_PREFERENCE = "no_preference"


class InterestArea(models.TextChoices):
    PROGRAMMING = "programming"
    ARTIFICIAL_INTELLIGENCE = "artificial_intelligence"
    WEB_DESIGN = "web_design"
    GRAPHIC_DESIGN = "graphic_design"
    FOREIGN_LANGUAGES = "foreign_languages"
    ACCOUNTING = "accounting"
    ARCHITECTURE = "architecture"
    NETWORKING = "networking"
    SECURITY = "security"
    FILMMAKING = "filmmaking"
    PHOTOGRAPHY = "photography"
    ART = "art"
    # About a third of the active catalogue belongs to these two, and no
    # questionnaire option reached it before.
    BUSINESS = "business"
    FASHION = "fashion"


class QuestionType(models.TextChoices):
    SINGLE_CHOICE = "single_choice"
    MULTI_CHOICE = "multi_choice"
    SCALE = "scale"
    FREE_TEXT = "free_text"


# ------------------------------------------------------------ identity & ops


class UserRole(models.TextChoices):
    GUEST = "guest"
    USER = "user"
    EDITOR = "editor"
    ADMIN = "admin"


_ROLE_RANK: dict[str, int] = {
    UserRole.GUEST: 0,
    UserRole.USER: 1,
    UserRole.EDITOR: 2,
    UserRole.ADMIN: 3,
}


def role_satisfies(actual: str, minimum: str) -> bool:
    return _ROLE_RANK[actual] >= _ROLE_RANK[minimum]


class SyncStrategy(models.TextChoices):
    WP_REST = "wp_rest"
    WC_REST = "wc_rest"
    SCRAPE = "scrape"


class SyncTrigger(models.TextChoices):
    SCHEDULED = "scheduled"
    MANUAL = "manual"
    WEBHOOK = "webhook"


class SyncRunStatus(models.TextChoices):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class FeedbackKind(models.TextChoices):
    RELEVANT = "relevant"
    NOT_RELEVANT = "not_relevant"
    ENROLLED = "enrolled"
    RATING = "rating"
    COMMENT = "comment"
