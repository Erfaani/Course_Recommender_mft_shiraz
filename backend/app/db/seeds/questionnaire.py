"""Questionnaire seed data.

The wizard is data-driven: these rows *are* the questionnaire. Adding a question
later means appending a definition here (or inserting through the admin UI) —
no frontend or backend deploy is required, which is the extensibility the brief
asks for.

All learner-facing strings are Persian because they are **content**, authored by
institute staff. Every key, value and enum stays English, so the database, the
API and the engine remain language-neutral.

The ``signals`` payload on each option is what connects an answer to the
recommendation engine. It is validated on read by ``recommender/scoring.py``, so a
staff member editing an option through the dashboard cannot silently break
scoring.
"""

from __future__ import annotations

from typing import Any

from app.domain.enums import QuestionType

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
        "display_order": 2,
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
        "display_order": 3,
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
                "value": "under_5m",
                "label_fa": "کمتر از ۵ میلیون تومان",
                "icon": "coins",
                "signals": {"budget_ceiling": 5000000},
            },
            {
                "value": "from_5m_to_10m",
                "label_fa": "۵ تا ۱۰ میلیون تومان",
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
        # Set honestly: the institute publishes course length for only ~7% of
        # its catalogue, so this answer refines ranking but never filters.
        # See docs/wordpress-integration.md §5.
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
        "key": "final_outcomes",
        "type": QuestionType.MULTI_CHOICE,
        "text_fa": "هدف نهایی شما چیست؟",
        "helper_text_fa": "می‌توانید چند گزینه را انتخاب کنید.",
        "icon": "flag",
        "display_order": 7,
        "is_required": False,
        "min_selections": 1,
        "max_selections": 4,
        "weight": 1.0,
        "options": [
            {"value": "employment", "label_fa": "استخدام", "icon": "building",
             "signals": {"prefer_certificate": True}},
            {"value": "freelancing", "label_fa": "فریلنسری", "icon": "laptop",
             "signals": {"prefer_portfolio": True}},
            {"value": "immigration", "label_fa": "مهاجرت", "icon": "plane",
             "signals": {"prefer_certificate": True}},
            {"value": "further_study", "label_fa": "ادامه تحصیل", "icon": "graduation-cap",
             "signals": {"prefer_certificate": True}},
            {"value": "start_business", "label_fa": "راه‌اندازی کسب‌وکار", "icon": "store",
             "signals": {"prefer_portfolio": True}},
            {"value": "upskilling", "label_fa": "افزایش مهارت", "icon": "trending-up",
             "signals": {}},
        ],
    },
]


async def seed_questionnaire(session: Any) -> int:
    """Insert or update the questionnaire definition.

    Idempotent: safe to run on every deploy. Existing questions are matched by
    ``key`` and updated in place, so re-seeding never orphans the stored answers
    that reference those keys.

    Returns:
        Number of questions written.
    """
    from sqlalchemy import select

    from app.models.questionnaire import Question, QuestionOption

    written = 0
    for definition in QUESTIONNAIRE:
        question = await session.scalar(
            select(Question).where(Question.key == definition["key"])
        )
        if question is None:
            question = Question(key=definition["key"])
            session.add(question)

        question.type = definition["type"]
        question.text_fa = definition["text_fa"]
        question.helper_text_fa = definition.get("helper_text_fa")
        question.icon = definition.get("icon")
        question.display_order = definition["display_order"]
        question.is_required = definition.get("is_required", True)
        question.is_active = True
        question.min_selections = definition.get("min_selections", 1)
        question.max_selections = definition.get("max_selections")
        question.weight = definition.get("weight", 1.0)
        question.visible_when = definition.get("visible_when", {})
        await session.flush()

        existing_options = {
            option.value: option
            for option in (
                await session.scalars(
                    select(QuestionOption).where(
                        QuestionOption.question_id == question.id
                    )
                )
            ).all()
        }

        for order, option_def in enumerate(definition["options"], start=1):
            option = existing_options.get(option_def["value"])
            if option is None:
                option = QuestionOption(
                    question_id=question.id, value=option_def["value"]
                )
                session.add(option)
            option.label_fa = option_def["label_fa"]
            option.description_fa = option_def.get("description_fa")
            option.icon = option_def.get("icon")
            option.display_order = order
            option.is_active = True
            option.signals = option_def.get("signals", {})

        # Options removed from the definition are deactivated rather than
        # deleted, so historical answers referencing them stay resolvable.
        defined_values = {o["value"] for o in definition["options"]}
        for value, option in existing_options.items():
            if value not in defined_values:
                option.is_active = False

        written += 1

    await session.flush()
    return written
