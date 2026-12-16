"""Persian display labels for enum values.

Ported from the previous FastAPI build's `app/api/v1/labels.py`. The
database stores English enum values; the interface is entirely Persian. This
module is the server-side half of that translation, used where the API
returns ready-to-render text (learning-path titles, explanation sentences).
The frontend holds an equivalent dictionary for client-rendered strings.
"""

from __future__ import annotations

from common.enums import (
    BudgetBand,
    CertificateImportance,
    CourseFormat,
    CourseStatus,
    DeliveryMode,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
    WeeklyTimeBand,
)

INTEREST_LABELS_FA: dict[str, str] = {
    InterestArea.PROGRAMMING: "برنامه‌نویسی",
    InterestArea.ARTIFICIAL_INTELLIGENCE: "هوش مصنوعی",
    InterestArea.WEB_DESIGN: "طراحی سایت",
    InterestArea.GRAPHIC_DESIGN: "گرافیک",
    InterestArea.FOREIGN_LANGUAGES: "زبان‌های خارجی",
    InterestArea.ACCOUNTING: "حسابداری",
    InterestArea.ARCHITECTURE: "معماری",
    InterestArea.NETWORKING: "شبکه",
    InterestArea.SECURITY: "امنیت",
    InterestArea.FILMMAKING: "فیلم‌سازی",
    InterestArea.PHOTOGRAPHY: "عکاسی",
    InterestArea.ART: "هنر",
    InterestArea.BUSINESS: "مدیریت و کسب‌وکار",
    InterestArea.FASHION: "طراحی لباس و دوخت",
}

DIFFICULTY_LABELS_FA: dict[str, str] = {
    DifficultyLevel.NONE: "بدون تجربه",
    DifficultyLevel.BEGINNER: "مبتدی",
    DifficultyLevel.INTERMEDIATE: "متوسط",
    DifficultyLevel.ADVANCED: "پیشرفته",
}

DELIVERY_MODE_LABELS_FA: dict[str, str] = {
    DeliveryMode.IN_PERSON: "حضوری",
    DeliveryMode.ONLINE: "آنلاین",
    DeliveryMode.HYBRID: "ترکیبی",
    # Shown as "اعلام‌نشده" rather than guessed: a third of the catalogue
    # publishes no delivery mode, and inventing one would mislead.
    DeliveryMode.UNKNOWN: "اعلام‌نشده",
}

DELIVERY_PREFERENCE_LABELS_FA: dict[str, str] = {
    DeliveryPreference.IN_PERSON: "حضوری",
    DeliveryPreference.ONLINE: "آنلاین",
    DeliveryPreference.NO_PREFERENCE: "تفاوتی ندارد",
}

GOAL_LABELS_FA: dict[str, str] = {
    GoalType.FIND_JOB: "پیدا کردن شغل",
    GoalType.CHANGE_CAREER: "تغییر شغل",
    GoalType.UPSKILL: "ارتقای تخصص",
    GoalType.IMMIGRATION: "مهاجرت",
    GoalType.INCREASE_INCOME: "افزایش درآمد",
    GoalType.START_BUSINESS: "راه‌اندازی کسب‌وکار",
    GoalType.PERSONAL_INTEREST: "علاقه شخصی",
}

CERTIFICATE_IMPORTANCE_LABELS_FA: dict[str, str] = {
    CertificateImportance.ESSENTIAL: "حتماً باید گواهی‌نامه داشته باشد",
    CertificateImportance.NICE_TO_HAVE: "تا حدی مهم است",
    CertificateImportance.NOT_IMPORTANT: "مهم نیست",
}

BUDGET_LABELS_FA: dict[str, str] = {
    BudgetBand.UNDER_3M: "کمتر از ۳ میلیون تومان",
    BudgetBand.FROM_3M_TO_6M: "۳ تا ۶ میلیون تومان",
    BudgetBand.FROM_6M_TO_10M: "۶ تا ۱۰ میلیون تومان",
    BudgetBand.FROM_10M_TO_20M: "۱۰ تا ۲۰ میلیون تومان",
    BudgetBand.UNLIMITED: "محدودیتی ندارم",
}

WEEKLY_TIME_LABELS_FA: dict[str, str] = {
    WeeklyTimeBand.UNDER_3H: "کمتر از ۳ ساعت",
    WeeklyTimeBand.FROM_3H_TO_5H: "۳ تا ۵ ساعت",
    WeeklyTimeBand.FROM_5H_TO_10H: "۵ تا ۱۰ ساعت",
    WeeklyTimeBand.OVER_10H: "بیشتر از ۱۰ ساعت",
}

COURSE_FORMAT_LABELS_FA: dict[str, str] = {
    CourseFormat.COURSE: "دوره",
    CourseFormat.WORKSHOP: "ورکشاپ",
    CourseFormat.SEMINAR: "سمینار",
    CourseFormat.BOOTCAMP: "بوت‌کمپ",
}

COURSE_STATUS_LABELS_FA: dict[str, str] = {
    CourseStatus.ACTIVE: "فعال",
    CourseStatus.ARCHIVED: "برگزار شده",
    CourseStatus.HIDDEN: "پنهان",
    CourseStatus.DELETED: "حذف شده",
    CourseStatus.DRAFT: "پیش‌نویس",
}

#: Every label map, for a single bulk endpoint the frontend can fetch to stay
#: in sync at runtime (`GET /api/v1/labels`).
ALL_LABELS: dict[str, dict[str, str]] = {
    "interest": INTEREST_LABELS_FA,
    "difficulty": DIFFICULTY_LABELS_FA,
    "delivery_mode": DELIVERY_MODE_LABELS_FA,
    "delivery_preference": DELIVERY_PREFERENCE_LABELS_FA,
    "goal": GOAL_LABELS_FA,
    "certificate_importance": CERTIFICATE_IMPORTANCE_LABELS_FA,
    "budget": BUDGET_LABELS_FA,
    "weekly_time": WEEKLY_TIME_LABELS_FA,
    "course_format": COURSE_FORMAT_LABELS_FA,
    "course_status": COURSE_STATUS_LABELS_FA,
}


def label(kind: str, value: str | None) -> str:
    """Look up a Persian label, falling back to the raw value.

    Never raises: a missing translation degrades to the English enum value
    rather than breaking the response.
    """
    if value is None:
        return ""
    return ALL_LABELS.get(kind, {}).get(value, value)
