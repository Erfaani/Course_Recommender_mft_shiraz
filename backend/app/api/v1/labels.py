"""Persian display labels for enum values.

The database stores English enum values; the interface is entirely Persian. This
module is the server-side half of that translation, used where the API returns
ready-to-render text (learning-path titles, explanation sentences, CSV exports).

The frontend holds an equivalent dictionary for client-rendered strings.
``scripts/check_label_parity.py`` compares the two and fails CI on divergence, so
a newly added enum member cannot ship with an untranslated label on one side.
"""

from __future__ import annotations

from app.domain.enums import (
    BudgetBand,
    CourseFormat,
    CourseStatus,
    DeliveryMode,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
    OutcomeType,
    WeeklyTimeBand,
)

INTEREST_LABELS_FA: dict[str, str] = {
    InterestArea.PROGRAMMING.value: "برنامه‌نویسی",
    InterestArea.ARTIFICIAL_INTELLIGENCE.value: "هوش مصنوعی",
    InterestArea.WEB_DESIGN.value: "طراحی سایت",
    InterestArea.GRAPHIC_DESIGN.value: "گرافیک",
    InterestArea.FOREIGN_LANGUAGES.value: "زبان‌های خارجی",
    InterestArea.ACCOUNTING.value: "حسابداری",
    InterestArea.ARCHITECTURE.value: "معماری",
    InterestArea.NETWORKING.value: "شبکه",
    InterestArea.SECURITY.value: "امنیت",
    InterestArea.FILMMAKING.value: "فیلم‌سازی",
    InterestArea.PHOTOGRAPHY.value: "عکاسی",
    InterestArea.ART.value: "هنر",
}

DIFFICULTY_LABELS_FA: dict[str, str] = {
    DifficultyLevel.NONE.value: "بدون تجربه",
    DifficultyLevel.BEGINNER.value: "مبتدی",
    DifficultyLevel.INTERMEDIATE.value: "متوسط",
    DifficultyLevel.ADVANCED.value: "پیشرفته",
}

DELIVERY_MODE_LABELS_FA: dict[str, str] = {
    DeliveryMode.IN_PERSON.value: "حضوری",
    DeliveryMode.ONLINE.value: "آنلاین",
    DeliveryMode.HYBRID.value: "ترکیبی",
    # Shown as "اعلام‌نشده" rather than guessed: 33% of the catalogue publishes
    # no delivery mode, and inventing one would mislead.
    DeliveryMode.UNKNOWN.value: "اعلام‌نشده",
}

DELIVERY_PREFERENCE_LABELS_FA: dict[str, str] = {
    DeliveryPreference.IN_PERSON.value: "حضوری",
    DeliveryPreference.ONLINE.value: "آنلاین",
    DeliveryPreference.NO_PREFERENCE.value: "تفاوتی ندارد",
}

GOAL_LABELS_FA: dict[str, str] = {
    GoalType.FIND_JOB.value: "پیدا کردن شغل",
    GoalType.CHANGE_CAREER.value: "تغییر شغل",
    GoalType.IMMIGRATION.value: "مهاجرت",
    GoalType.INCREASE_INCOME.value: "افزایش درآمد",
    GoalType.START_BUSINESS.value: "راه‌اندازی کسب‌وکار",
    GoalType.PERSONAL_INTEREST.value: "علاقه شخصی",
}

OUTCOME_LABELS_FA: dict[str, str] = {
    OutcomeType.EMPLOYMENT.value: "استخدام",
    OutcomeType.FREELANCING.value: "فریلنسری",
    OutcomeType.IMMIGRATION.value: "مهاجرت",
    OutcomeType.FURTHER_STUDY.value: "ادامه تحصیل",
    OutcomeType.START_BUSINESS.value: "راه‌اندازی کسب‌وکار",
    OutcomeType.UPSKILLING.value: "افزایش مهارت",
}

BUDGET_LABELS_FA: dict[str, str] = {
    BudgetBand.UNDER_5M.value: "کمتر از ۵ میلیون تومان",
    BudgetBand.FROM_5M_TO_10M.value: "۵ تا ۱۰ میلیون تومان",
    BudgetBand.FROM_10M_TO_20M.value: "۱۰ تا ۲۰ میلیون تومان",
    BudgetBand.UNLIMITED.value: "محدودیتی ندارم",
}

WEEKLY_TIME_LABELS_FA: dict[str, str] = {
    WeeklyTimeBand.UNDER_3H.value: "کمتر از ۳ ساعت",
    WeeklyTimeBand.FROM_3H_TO_5H.value: "۳ تا ۵ ساعت",
    WeeklyTimeBand.FROM_5H_TO_10H.value: "۵ تا ۱۰ ساعت",
    WeeklyTimeBand.OVER_10H.value: "بیشتر از ۱۰ ساعت",
}

COURSE_FORMAT_LABELS_FA: dict[str, str] = {
    CourseFormat.COURSE.value: "دوره",
    CourseFormat.WORKSHOP.value: "ورکشاپ",
    CourseFormat.SEMINAR.value: "سمینار",
    CourseFormat.BOOTCAMP.value: "بوت‌کمپ",
}

COURSE_STATUS_LABELS_FA: dict[str, str] = {
    CourseStatus.ACTIVE.value: "فعال",
    CourseStatus.ARCHIVED.value: "برگزار شده",
    CourseStatus.HIDDEN.value: "پنهان",
    CourseStatus.DELETED.value: "حذف شده",
    CourseStatus.DRAFT.value: "پیش‌نویس",
}

#: Every label map, for the parity check and for a single bulk endpoint the
#: frontend can fetch to stay in sync at runtime.
ALL_LABELS: dict[str, dict[str, str]] = {
    "interest": INTEREST_LABELS_FA,
    "difficulty": DIFFICULTY_LABELS_FA,
    "delivery_mode": DELIVERY_MODE_LABELS_FA,
    "delivery_preference": DELIVERY_PREFERENCE_LABELS_FA,
    "goal": GOAL_LABELS_FA,
    "outcome": OUTCOME_LABELS_FA,
    "budget": BUDGET_LABELS_FA,
    "weekly_time": WEEKLY_TIME_LABELS_FA,
    "course_format": COURSE_FORMAT_LABELS_FA,
    "course_status": COURSE_STATUS_LABELS_FA,
}


def label(kind: str, value: str | None) -> str:
    """Look up a Persian label, falling back to the raw value.

    Never raises: a missing translation degrades to the English enum value rather
    than breaking the response.
    """
    if value is None:
        return ""
    return ALL_LABELS.get(kind, {}).get(value, value)
