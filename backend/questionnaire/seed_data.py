"""Questionnaire seed data.

Ported from the previous FastAPI build's `app/db/seeds/questionnaire.py`,
data unchanged. The wizard is data-driven: these rows *are* the
questionnaire. Adding a question later means appending a definition here (or
inserting through Django Admin) — no frontend or backend deploy is required.

All learner-facing strings are Persian because they are **content**,
authored by institute staff. Every key, value and enum stays English, so the
database, the API and the engine remain language-neutral.

The `signals` payload on each option is documented as feeding the
recommendation engine, but as of this file nothing in `engine/recommender/`
actually reads it - the engine works off the raw `value` strings via
`engine/recommender/profile.py`'s hardcoded question-key constants and enum
coercion instead. Kept here as-authored metadata (harmless, and may yet be
wired up), but don't rely on it: a new question is only "connected" once it
has an enum in `common/enums.py`, a field on `UserProfile`, and a scorer or
filter in `engine/recommender/rules.py` that reads that field.
"""

from __future__ import annotations

from typing import Any

from common.enums import QuestionType
from questionnaire.models import Question, QuestionOption

#: Question definitions, in wizard order.
#:
#: Shape:
#:   key            stable machine identifier, referenced by scoring + analytics
#:   type           widget to render
#:   text_fa        the question as shown
#:   options        (value, label_fa, description_fa, icon, signals)
QUESTIONNAIRE: list[dict[str, Any]] = [
    {
        "key": "goal",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "هدف شما چیست؟",
        "helper_text_fa": "مهم‌ترین دلیل شما برای شرکت در یک دوره آموزشی چیست؟",
        "icon": "target",
        "display_order": 1,
        "is_required": True,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 1.0,
        "options": [
            {
                "value": "find_job",
                "label_fa": "پیدا کردن شغل",
                "description_fa": "می‌خواهم مهارتی یاد بگیرم که به استخدام من کمک کند.",
                "icon": "briefcase",
                "signals": {"career_focus": True, "prefer_certificate": True},
            },
            {
                "value": "change_career",
                "label_fa": "تغییر شغل",
                "description_fa": "قصد دارم مسیر شغلی خود را عوض کنم.",
                "icon": "repeat",
                "signals": {"career_focus": True, "prefer_beginner": True},
            },
            {
                "value": "upskill",
                "label_fa": "ارتقای تخصص",
                "description_fa": "در رشته‌ی فعلی‌ام کار می‌کنم و می‌خواهم مهارتم را عمیق‌تر و به‌روزتر کنم.",
                "icon": "graduation-cap",
                "signals": {"career_focus": True},
            },
            {
                "value": "immigration",
                "label_fa": "مهاجرت",
                "description_fa": "برای مهاجرت به مهارت یا مدرک معتبر نیاز دارم.",
                "icon": "plane",
                "signals": {
                    "prefer_certificate": True,
                    "interests": ["foreign_languages"],
                },
            },
            {
                "value": "increase_income",
                "label_fa": "افزایش درآمد",
                "description_fa": "می‌خواهم با مهارت جدید درآمد بیشتری داشته باشم.",
                "icon": "trending-up",
                "signals": {"career_focus": True},
            },
            {
                "value": "start_business",
                "label_fa": "راه‌اندازی کسب‌وکار",
                "description_fa": "می‌خواهم کسب‌وکار خودم را شروع کنم.",
                "icon": "rocket",
                "signals": {"career_focus": True},
            },
            {
                "value": "personal_interest",
                "label_fa": "علاقه شخصی",
                "description_fa": "فقط برای یادگیری و لذت شخصی.",
                "icon": "heart",
                "signals": {"career_focus": False},
            },
        ],
    },
    {
        "key": "current_level",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "سطح فعلی شما چیست؟",
        "helper_text_fa": "میزان تجربه شما در حوزه‌ای که می‌خواهید یاد بگیرید.",
        "icon": "bar-chart",
        "display_order": 3,
        "is_required": True,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 1.0,
        "options": [
            {
                "value": "none",
                "label_fa": "بدون تجربه",
                "description_fa": "تا حالا در این حوزه کار نکرده‌ام.",
                "icon": "circle",
                "signals": {"difficulty_target": "none", "require_no_prerequisites": True},
            },
            {
                "value": "beginner",
                "label_fa": "مبتدی",
                "description_fa": "با مفاهیم پایه آشنا هستم.",
                "icon": "circle-dot",
                "signals": {"difficulty_target": "beginner"},
            },
            {
                "value": "intermediate",
                "label_fa": "متوسط",
                "description_fa": "تجربه عملی دارم و می‌خواهم پیشرفت کنم.",
                "icon": "circle-half",
                "signals": {"difficulty_target": "intermediate"},
            },
            {
                "value": "advanced",
                "label_fa": "پیشرفته",
                "description_fa": "به دنبال مهارت‌های تخصصی و پیشرفته هستم.",
                "icon": "circle-check",
                "signals": {"difficulty_target": "advanced"},
            },
        ],
    },
    {
        "key": "interests",
        "type": QuestionType.MULTI_CHOICE,
        "text_fa": "به چه حوزه‌هایی علاقه دارید؟",
        "helper_text_fa": "می‌توانید چند گزینه را انتخاب کنید.",
        "icon": "sparkles",
        "display_order": 2,
        "is_required": True,
        "min_selections": 1,
        "max_selections": 5,
        "weight": 1.5,  # The strongest topical signal the wizard collects.
        "options": [
            {"value": "programming", "label_fa": "برنامه‌نویسی", "icon": "code",
             "signals": {"interests": ["programming"]}},
            {"value": "artificial_intelligence", "label_fa": "هوش مصنوعی", "icon": "brain",
             "signals": {"interests": ["artificial_intelligence"]}},
            {"value": "web_design", "label_fa": "طراحی سایت", "icon": "layout",
             "signals": {"interests": ["web_design"]}},
            {"value": "graphic_design", "label_fa": "گرافیک", "icon": "palette",
             "signals": {"interests": ["graphic_design"]}},
            {"value": "foreign_languages", "label_fa": "زبان‌های خارجی", "icon": "languages",
             "signals": {"interests": ["foreign_languages"]}},
            {"value": "accounting", "label_fa": "حسابداری", "icon": "calculator",
             "signals": {"interests": ["accounting"]}},
            {"value": "architecture", "label_fa": "معماری", "icon": "ruler",
             "signals": {"interests": ["architecture"]}},
            {"value": "networking", "label_fa": "شبکه", "icon": "network",
             "signals": {"interests": ["networking"]}},
            {"value": "security", "label_fa": "امنیت", "icon": "shield",
             "signals": {"interests": ["security"]}},
            {"value": "filmmaking", "label_fa": "فیلم‌سازی", "icon": "film",
             "signals": {"interests": ["filmmaking"]}},
            {"value": "photography", "label_fa": "عکاسی", "icon": "camera",
             "signals": {"interests": ["photography"]}},
            {"value": "art", "label_fa": "هنر", "icon": "brush",
             "signals": {"interests": ["art"]}},
            {"value": "business", "label_fa": "مدیریت و کسب‌وکار", "icon": "briefcase",
             "signals": {"interests": ["business"]}},
            {"value": "fashion", "label_fa": "طراحی لباس و دوخت", "icon": "scissors",
             "signals": {"interests": ["fashion"]}},
        ],
    },
    {
        "key": "budget",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "بودجه شما چقدر است؟",
        "helper_text_fa": "بودجه‌ای که برای یک دوره در نظر گرفته‌اید.",
        "icon": "wallet",
        "display_order": 4,
        "is_required": True,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 1.2,
        "options": [
            {
                "value": "under_3m",
                "label_fa": "کمتر از ۳ میلیون تومان",
                "icon": "coins",
                "signals": {"budget_ceiling": 3000000},
            },
            {
                "value": "from_3m_to_6m",
                "label_fa": "۳ تا ۶ میلیون تومان",
                "icon": "coins",
                "signals": {"budget_ceiling": 6000000},
            },
            {
                "value": "from_6m_to_10m",
                "label_fa": "۶ تا ۱۰ میلیون تومان",
                "icon": "coins",
                "signals": {"budget_ceiling": 10000000},
            },
            {
                "value": "from_10m_to_20m",
                "label_fa": "۱۰ تا ۲۰ میلیون تومان",
                "icon": "coins",
                "signals": {"budget_ceiling": 20000000},
            },
            {
                "value": "unlimited",
                "label_fa": "محدودیتی ندارم",
                "icon": "infinity",
                "signals": {"budget_ceiling": None},
            },
        ],
    },
    {
        "key": "weekly_time",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "در هفته چند ساعت زمان دارید؟",
        # Set honestly: the institute publishes course length for only a
        # small fraction of its catalogue, so this answer refines ranking
        # but never filters. See docs/wordpress-integration.md.
        "helper_text_fa": "زمانی که می‌توانید در هفته به یادگیری اختصاص دهید.",
        "icon": "clock",
        "display_order": 5,
        "is_required": False,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 0.5,
        "options": [
            {"value": "under_3h", "label_fa": "کمتر از ۳ ساعت", "icon": "clock",
             "signals": {"weekly_hours": 2}},
            {"value": "from_3h_to_5h", "label_fa": "۳ تا ۵ ساعت", "icon": "clock",
             "signals": {"weekly_hours": 4}},
            {"value": "from_5h_to_10h", "label_fa": "۵ تا ۱۰ ساعت", "icon": "clock",
             "signals": {"weekly_hours": 7.5}},
            {"value": "over_10h", "label_fa": "بیشتر از ۱۰ ساعت", "icon": "clock",
             "signals": {"weekly_hours": 12}},
        ],
    },
    {
        "key": "delivery_preference",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "شیوه برگزاری مورد علاقه شما چیست؟",
        "helper_text_fa": "اگر تفاوتی برای شما ندارد، گزینه سوم را انتخاب کنید.",
        "icon": "monitor",
        "display_order": 6,
        "is_required": False,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 0.8,
        "options": [
            {"value": "in_person", "label_fa": "حضوری", "icon": "users",
             "signals": {"delivery": "in_person"}},
            {"value": "online", "label_fa": "آنلاین", "icon": "wifi",
             "signals": {"delivery": "online"}},
            {"value": "no_preference", "label_fa": "تفاوتی ندارد", "icon": "shuffle",
             "signals": {"delivery": None}},
        ],
    },
    {
        # Replaces the old "final_outcomes" question ("هدف نهایی شما چیست؟"),
        # which duplicated question 1 ("goal"/"هدف شما چیست؟") almost word for
        # word - both offered "مهاجرت" and "راه‌اندازی کسب‌وکار" as options,
        # and "employment"/"find_job" meant the same thing under different
        # labels. The one piece of real, distinct signal it fed the engine
        # (whether a recognised certificate matters) is asked directly here
        # instead of inferred indirectly through career-goal categories.
        "key": "certificate_importance",
        "type": QuestionType.SINGLE_CHOICE,
        "text_fa": "داشتن گواهی پایان دوره برایتان چقدر مهم است؟",
        "helper_text_fa": "برخی دوره‌ها گواهی معتبر ارائه می‌دهند؛ این به اولویت‌بندی پیشنهادها کمک می‌کند.",
        "icon": "award",
        "display_order": 7,
        "is_required": False,
        "min_selections": 1,
        "max_selections": 1,
        "weight": 1.0,
        "options": [
            {"value": "essential", "label_fa": "حتماً باید گواهی‌نامه داشته باشد", "icon": "patch-check",
             "signals": {}},
            {"value": "nice_to_have", "label_fa": "تا حدی مهم است", "icon": "award",
             "signals": {}},
            {"value": "not_important", "label_fa": "مهم نیست", "icon": "dash-circle",
             "signals": {}},
        ],
    },
    {
        # Optional by design. The questionnaire works without it, and it works
        # without the questionnaire when it names a subject. Parsed by
        # `engine/nlp/freetext.py` with rules, not with a language model.
        "key": "about_you",
        "type": QuestionType.FREE_TEXT,
        "text_fa": "چیز دیگری هست که باید بدانیم؟",
        "helper_text_fa": (
            "اختیاری است. مثلاً بنویسید چه چیزی را از قبل بلدید، دنبال چه ابزاری هستید یا "
            "چه محدودیتی دارید. لطفاً شماره تماس یا اطلاعات هویتی ننویسید."
        ),
        "icon": "chat",
        "display_order": 8,
        "is_required": False,
        "min_selections": 0,
        "max_selections": None,
        "weight": 1.0,
        "options": [],
    },
]


def seed_questionnaire() -> int:
    """Insert or update the questionnaire definition.

    Idempotent: safe to run on every deploy. Existing questions are matched
    by `key` and updated in place, so re-seeding never orphans the stored
    answers that reference those keys.

    Returns:
        Number of questions written.
    """
    written = 0
    for definition in QUESTIONNAIRE:
        # `update_or_create` sets every field as part of one INSERT (or
        # UPDATE), rather than `get_or_create` + attribute assignment + a
        # second `save()`: that two-step form inserts a bare row with only
        # `key` set first, which fails outright for a genuinely new
        # question - `type` has no usable default against the database's
        # native `question_type` enum column, so the very first `save()`
        # trips a `NOT NULL`/invalid-enum-value error before this function
        # ever gets to set the real value.
        question, _ = Question.objects.update_or_create(
            key=definition["key"],
            defaults={
                "type": definition["type"],
                "text_fa": definition["text_fa"],
                "helper_text_fa": definition.get("helper_text_fa"),
                "icon": definition.get("icon"),
                "display_order": definition["display_order"],
                "is_required": definition.get("is_required", True),
                "is_active": True,
                "min_selections": definition.get("min_selections", 1),
                "max_selections": definition.get("max_selections"),
                "weight": definition.get("weight", 1.0),
                "visible_when": definition.get("visible_when", {}),
            },
        )

        existing_options = {o.value: o for o in QuestionOption.objects.filter(question=question)}

        for order, option_def in enumerate(definition["options"], start=1):
            option = existing_options.get(option_def["value"])
            if option is None:
                option = QuestionOption(question=question, value=option_def["value"])
            option.label_fa = option_def["label_fa"]
            option.description_fa = option_def.get("description_fa")
            option.icon = option_def.get("icon")
            option.display_order = order
            option.is_active = True
            option.signals = option_def.get("signals", {})
            option.save()

        # Options removed from the definition are deactivated rather than
        # deleted, so historical answers referencing them stay resolvable.
        defined_values = {o["value"] for o in definition["options"]}
        for value, option in existing_options.items():
            if value not in defined_values and option.is_active:
                option.is_active = False
                option.save(update_fields=["is_active"])

        written += 1

    # A question removed from this list (e.g. replaced by a new key, as
    # "final_outcomes" was by "certificate_importance") must stop being
    # served, the same way a removed *option* is deactivated above -
    # otherwise the old row just sits at `is_active=True` forever, since
    # nothing above ever touches a key this run's definitions don't mention.
    defined_keys = {d["key"] for d in QUESTIONNAIRE}
    Question.objects.filter(is_active=True).exclude(key__in=defined_keys).update(is_active=False)

    return written
