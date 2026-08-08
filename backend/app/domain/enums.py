"""Domain enumerations shared by the ORM, services and API schemas.

Values are stored as lowercase ASCII strings in PostgreSQL native enums.
Persian labels live exclusively in the presentation layer (frontend i18n
dictionaries), keeping the database and all internal code English-only.
"""

from __future__ import annotations

from enum import Enum


class StrEnum(str, Enum):
    """`str`-backed enum whose ``str()`` is the bare value.

    Python 3.11 ships ``enum.StrEnum``, but declaring our own keeps the model
    layer importable on 3.10 runtimes and makes the intent explicit.
    """

    def __str__(self) -> str:
        return self.value


# --------------------------------------------------------------------- courses


class CourseStatus(StrEnum):
    """Lifecycle of a locally stored course record."""

    ACTIVE = "active"  # Published upstream, eligible for recommendation.
    ARCHIVED = "archived"  # Past offering ("دوره های برگزاره شده"): analytics only.
    HIDDEN = "hidden"  # Manually suppressed by an administrator.
    DELETED = "deleted"  # Vanished upstream; soft-deleted for audit history.
    DRAFT = "draft"  # Upstream status is not `publish`.


class DifficultyLevel(StrEnum):
    """Inferred course difficulty, aligned 1:1 with the questionnaire's levels."""

    NONE = "none"  # بدون تجربه — assumes zero background.
    BEGINNER = "beginner"  # مبتدی
    INTERMEDIATE = "intermediate"  # متوسط
    ADVANCED = "advanced"  # پیشرفته

    @property
    def rank(self) -> int:
        return _DIFFICULTY_RANK[self]


_DIFFICULTY_RANK: dict[DifficultyLevel, int] = {
    DifficultyLevel.NONE: 0,
    DifficultyLevel.BEGINNER: 1,
    DifficultyLevel.INTERMEDIATE: 2,
    DifficultyLevel.ADVANCED: 3,
}


class DeliveryMode(StrEnum):
    """How a course is delivered. Maps to the شیوه برگزاری question."""

    IN_PERSON = "in_person"  # حضوری
    ONLINE = "online"  # آنلاین
    HYBRID = "hybrid"  # ترکیبی
    UNKNOWN = "unknown"  # Not stated upstream — must not disqualify a course.


class CourseFormat(StrEnum):
    """Upstream offering type, inferred from category and title."""

    COURSE = "course"  # دوره
    WORKSHOP = "workshop"  # ورکشاپ
    SEMINAR = "seminar"  # سمینار / همایش
    BOOTCAMP = "bootcamp"


# ------------------------------------------------------------- questionnaire


class GoalType(StrEnum):
    """هدف شما چیست؟"""

    FIND_JOB = "find_job"  # پیدا کردن شغل
    CHANGE_CAREER = "change_career"  # تغییر شغل
    IMMIGRATION = "immigration"  # مهاجرت
    INCREASE_INCOME = "increase_income"  # افزایش درآمد
    START_BUSINESS = "start_business"  # راه‌اندازی کسب‌وکار
    PERSONAL_INTEREST = "personal_interest"  # علاقه شخصی


class OutcomeType(StrEnum):
    """هدف نهایی شما چیست؟ (multi-select)"""

    EMPLOYMENT = "employment"  # استخدام
    FREELANCING = "freelancing"  # فریلنسری
    IMMIGRATION = "immigration"  # مهاجرت
    FURTHER_STUDY = "further_study"  # ادامه تحصیل
    START_BUSINESS = "start_business"  # راه‌اندازی کسب‌وکار
    UPSKILLING = "upskilling"  # افزایش مهارت


class BudgetBand(StrEnum):
    """بودجه شما چقدر است؟ Bounds are in Iranian Toman."""

    UNDER_5M = "under_5m"  # کمتر از ۵ میلیون تومان
    FROM_5M_TO_10M = "from_5m_to_10m"  # ۵ تا ۱۰ میلیون تومان
    FROM_10M_TO_20M = "from_10m_to_20m"  # ۱۰ تا ۲۰ میلیون تومان
    UNLIMITED = "unlimited"  # محدودیتی ندارم

    @property
    def ceiling_toman(self) -> int | None:
        """Upper bound in Toman, or ``None`` when unconstrained."""
        return _BUDGET_CEILING[self]


_BUDGET_CEILING: dict[BudgetBand, int | None] = {
    BudgetBand.UNDER_5M: 5_000_000,
    BudgetBand.FROM_5M_TO_10M: 10_000_000,
    BudgetBand.FROM_10M_TO_20M: 20_000_000,
    BudgetBand.UNLIMITED: None,
}


class WeeklyTimeBand(StrEnum):
    """در هفته چند ساعت زمان دارید؟"""

    UNDER_3H = "under_3h"  # کمتر از ۳ ساعت
    FROM_3H_TO_5H = "from_3h_to_5h"  # ۳ تا ۵ ساعت
    FROM_5H_TO_10H = "from_5h_to_10h"  # ۵ تا ۱۰ ساعت
    OVER_10H = "over_10h"  # بیشتر از ۱۰ ساعت

    @property
    def hours_per_week(self) -> float:
        """Representative midpoint, used to project course completion time."""
        return _WEEKLY_HOURS[self]


_WEEKLY_HOURS: dict[WeeklyTimeBand, float] = {
    WeeklyTimeBand.UNDER_3H: 2.0,
    WeeklyTimeBand.FROM_3H_TO_5H: 4.0,
    WeeklyTimeBand.FROM_5H_TO_10H: 7.5,
    WeeklyTimeBand.OVER_10H: 12.0,
}


class DeliveryPreference(StrEnum):
    """شیوه برگزاری مورد علاقه شما چیست؟"""

    IN_PERSON = "in_person"  # حضوری
    ONLINE = "online"  # آنلاین
    NO_PREFERENCE = "no_preference"  # تفاوتی ندارد


class InterestArea(StrEnum):
    """به چه حوزه‌هایی علاقه دارید؟ (multi-select)

    These are product-level interest buckets, deliberately decoupled from the
    institute's WooCommerce categories so that upstream re-categorisation does
    not invalidate stored questionnaire answers. The mapping between the two
    lives in ``app/recommender/taxonomy.py``.
    """

    PROGRAMMING = "programming"  # برنامه‌نویسی
    ARTIFICIAL_INTELLIGENCE = "artificial_intelligence"  # هوش مصنوعی
    WEB_DESIGN = "web_design"  # طراحی سایت
    GRAPHIC_DESIGN = "graphic_design"  # گرافیک
    FOREIGN_LANGUAGES = "foreign_languages"  # زبان‌های خارجی
    ACCOUNTING = "accounting"  # حسابداری
    ARCHITECTURE = "architecture"  # معماری
    NETWORKING = "networking"  # شبکه
    SECURITY = "security"  # امنیت
    FILMMAKING = "filmmaking"  # فیلم‌سازی
    PHOTOGRAPHY = "photography"  # عکاسی
    ART = "art"  # هنر


class QuestionType(StrEnum):
    """Widget used to render a questionnaire step.

    Stored in the database so new questions can be introduced by inserting
    rows, with no frontend or backend deploy required.
    """

    SINGLE_CHOICE = "single_choice"
    MULTI_CHOICE = "multi_choice"
    SCALE = "scale"
    FREE_TEXT = "free_text"


# ------------------------------------------------------------ identity & ops


class UserRole(StrEnum):
    GUEST = "guest"  # Anonymous wizard user, identified by session token only.
    USER = "user"
    EDITOR = "editor"  # May curate course metadata, may not change settings.
    ADMIN = "admin"


class SyncStrategy(StrEnum):
    """Which acquisition path produced a given synchronisation run."""

    WP_REST = "wp_rest"  # wp/v2 — always available.
    WC_REST = "wc_rest"  # wc/v3 — requires consumer credentials.
    SCRAPE = "scrape"  # HTML fallback, and the only source of price data.


class SyncTrigger(StrEnum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"
    WEBHOOK = "webhook"


class SyncRunStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"  # Completed, but some courses failed individually.
    FAILED = "failed"


class FeedbackKind(StrEnum):
    RELEVANT = "relevant"  # Thumbs up on a recommendation.
    NOT_RELEVANT = "not_relevant"
    ENROLLED = "enrolled"  # Strongest positive signal available.
    RATING = "rating"
    COMMENT = "comment"
