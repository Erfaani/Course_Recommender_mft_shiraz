"""Mapping between questionnaire interests and the institute's real taxonomy.

The questionnaire offers fourteen product-level interest areas. The institute's
WooCommerce categories are a different, flatter set that mixes subject areas with
delivery formats. This module is the single translation point between the two, so
that upstream re-categorisation never invalidates stored questionnaire answers.

Category names below are the **actual** Persian terms from the live site
(`GET /wp-json/wc/store/v1/products/categories`), recorded during the
integration audit:

    بورس و ارز دیجیتال · تولید محتوا · حسابداری · دوره ها ·
    دوره های برگزاره شده · زبان های خارجی · سمینار-همایش-ورکشاپ ·
    عکاسی و سینما · فن بیان و سخنوری · کامپیوتر و ICT · کوچینگ و مشاوره ·
    معماری · هنر و گرافیک · مد و پوشاک · مدیریت کسب و کار · هوش مصنوعی AI

Note that «دوره ها» (266 courses) is a catch-all bucket and «دوره های برگزاره
شده» (134) holds finished offerings. Neither carries subject meaning, so
interests are additionally matched against course *keywords*, not categories
alone.
"""

from __future__ import annotations

from common.enums import GoalType, InterestArea

#: Interest -> upstream category names that imply it.
#: Only subject-bearing categories appear; the catch-all buckets are excluded
#: deliberately, since matching them would make every interest match everything.
INTEREST_TO_CATEGORY_NAMES: dict[InterestArea, tuple[str, ...]] = {
    # «کامپیوتر و ICT» is absent on purpose. It holds programming, office,
    # network and design courses together, so counting it as an interest hit told
    # every visitor that every computer course matched every computer interest.
    InterestArea.PROGRAMMING: (),
    InterestArea.ARTIFICIAL_INTELLIGENCE: ("هوش مصنوعی AI",),
    InterestArea.WEB_DESIGN: (),
    # «هنر و گرافیک» mixes painting, sewing and graphic software, so keywords
    # decide between art and graphic design.
    InterestArea.GRAPHIC_DESIGN: (),
    InterestArea.FOREIGN_LANGUAGES: ("زبان های خارجی",),
    InterestArea.ACCOUNTING: ("حسابداری",),
    InterestArea.ARCHITECTURE: ("معماری",),
    InterestArea.NETWORKING: (),
    InterestArea.SECURITY: (),
    InterestArea.FILMMAKING: (),
    InterestArea.PHOTOGRAPHY: (),
    InterestArea.ART: (),
    InterestArea.BUSINESS: (
        "مدیریت کسب و کار", "فن بیان و سخنوری", "بورس و ارز دیجیتال", "کوچینگ و مشاوره",
    ),
    InterestArea.FASHION: ("مد و پوشاک",),
}

#: Terms that must never appear in an interest vocabulary.
#:
#: These are marketing boilerplate or subject-neutral words that occur on course
#: pages of *every* subject. Including one produces a false «با حوزه‌های مورد
#: علاقه شما همخوانی دارد» claim — a user-facing statement the engine cannot
#: support, which is precisely what this platform is built to avoid.
#:
#: Every entry here was caught misfiring against the live catalogue:
#:   بازار کار  ("job market")  — «ویژه بازار کار» is a sales phrase; it was the
#:               sole reason an InDesign course matched an accounting profile.
#:   طراحی      ("design")      — matched ICDL and HR-management courses.
#:   دیجیتال    ("digital")     — matched InDesign for a photography interest.
#:
#: `validate_interest_keywords()` enforces this, and a test asserts it.
GENERIC_TERM_DENYLIST: frozenset[str] = frozenset(
    {
        "بازار کار",
        "طراحی",
        "دیجیتال",
        "آموزش",
        "دوره",
        "مدرک",
        "گواهی",
        "حرفه ای",
        "تخصصی",
        "کاربردی",
        "جامع",
        "مقدماتی",
        "پیشرفته",
        "سیستم",
        "مدیریت",
        "پروژه",
        "بین المللی",
    }
)


#: Interest -> Persian and English keywords that identify a matching course.
#: This is the primary matching signal, because the upstream categories are too
#: coarse to separate (for example) programming from networking.
#:
#: Terms must be *discriminative*: a keyword that appears on courses outside its
#: own subject makes the engine claim an interest match it cannot justify. Prefer
#: a specific multi-word phrase ("نقاشی دیجیتال") over a generic head word
#: ("دیجیتال"). See GENERIC_TERM_DENYLIST above.
INTEREST_KEYWORDS: dict[InterestArea, tuple[str, ...]] = {
    InterestArea.PROGRAMMING: (
        "برنامه نویسی", "برنامه‌نویسی", "پایتون", "python", "جاوا", "java",
        "سی شارپ", "c#", "کدنویسی", "شیءگرا", "شی گرا", "الگوریتم",
        "دات نت", ".net", "php", "جاوااسکریپت", "javascript", "کاتلین",
        "اندروید", "android", "flutter", "فلاتر", "پایگاه داده", "sql",
        "دیتابیس", "django", "جنگو", "react", "ری اکت",
    ),
    InterestArea.ARTIFICIAL_INTELLIGENCE: (
        "هوش مصنوعی", "یادگیری ماشین", "machine learning", "یادگیری عمیق",
        "deep learning", "شبکه عصبی", "داده کاوی", "data science", "علم داده",
        "chatgpt", "چت جی پی تی", "ai", "پردازش زبان طبیعی", "بینایی ماشین",
        "تحلیل داده", "پاوربی آی", "power bi",
    ),
    InterestArea.WEB_DESIGN: (
        "طراحی سایت", "طراحی وب", "وردپرس", "wordpress", "html", "css",
        "فرانت اند", "front end", "بک اند", "back end", "ui", "ux",
        "طراحی رابط", "تجربه کاربری", "فیگما", "figma", "بوت استرپ",
    ),
    InterestArea.GRAPHIC_DESIGN: (
        "گرافیک", "فتوشاپ", "photoshop", "ایلاستریتور", "illustrator",
        "ایندیزاین", "indesign", "کورل", "corel", "تایپوگرافی", "طراحی حروف",
        "لوگو", "بسته بندی", "طراحی کاراکتر", "نقاشی دیجیتال", "افترافکت",
        "after effect", "پریمیر", "premiere", "انیمیشن", "موشن گرافیک",
    ),
    InterestArea.FOREIGN_LANGUAGES: (
        "زبان انگلیسی", "زبان آلمانی", "زبان فرانسه", "زبان ترکی",
        "زبان عربی", "زبان اسپانیایی", "ielts", "آیلتس", "tofel", "تافل",
        "مکالمه", "گرامر", "english", "german", "french", "آموزش زبان",
    ),
    InterestArea.ACCOUNTING: (
        "حسابداری", "مالیاتی", "مالیات", "حسابرسی", "حقوق و دستمزد",
        "اکسل", "excel", "سپیدار", "هلو", "رافع", "پارسیان", "صورت مالی",
        "بهای تمام شده", "دفترداری", "ارزش افزوده",
        # "بازار کار" deliberately absent: see GENERIC_TERM_DENYLIST.
    ),
    InterestArea.ARCHITECTURE: (
        "معماری", "دکوراسیون", "اتوکد", "autocad", "تری دی مکس", "3ds max",
        "راینو", "rhino", "رویت", "revit", "اسکچاپ", "sketchup", "نقشه کشی",
        "طراحی داخلی", "لومion", "lumion", "vray", "وی ری",
    ),
    InterestArea.NETWORKING: (
        "شبکه", "network", "سیسکو", "cisco", "ccna", "ccnp", "mikrotik",
        "میکروتیک", "لینوکس", "linux", "ویندوز سرور", "windows server",
        "مجازی سازی", "vmware", "aws", "آژور", "azure", "devops", "دواپس",
    ),
    InterestArea.SECURITY: (
        "امنیت", "security", "هک", "hack", "نفوذ", "پنتست", "pentest",
        "ceh", "کالی", "kali", "رمزنگاری", "فارنزیک", "سایبری", "cyber",
    ),
    InterestArea.FILMMAKING: (
        "فیلم سازی", "فیلمسازی", "فیلم نامه", "فیلمنامه", "کارگردانی",
        "تدوین", "سینما", "بازیگری", "صدابرداری", "نورپردازی", "دکوپاژ",
        "مستند", "تیزر", "پریمیر", "davinci", "داوینچی",
    ),
    InterestArea.PHOTOGRAPHY: (
        "عکاسی", "photography", "لایتروم", "lightroom", "پرتره", "استودیو",
        "نورپردازی", "رتوش", "عکاسی صناعی", "مستند نگاری",
        # "دیجیتال" deliberately absent: see GENERIC_TERM_DENYLIST.
    ),
    InterestArea.ART: (
        "نقاشی", "هنر", "خطاطی", "خوشنویسی", "سوزن دوزی",
        "سوزن‌دوزی", "صنایع دستی", "سفال",
        "مجسمه", "موسیقی", "کیف و کفش", "چرم",
        # Bare "طراحی" deliberately absent: see GENERIC_TERM_DENYLIST. Art
        # courses are identified by their medium instead.
    ),
    InterestArea.BUSINESS: (
        "بازاریابی", "مارکتینگ", "marketing", "فروش", "برند", "تبلیغات",
        "منابع انسانی", "hrm", "کسب و کار", "mba", "dba", "crm", "مذاکره",
        "رفتار سازمانی", "فن بیان", "سخنوری", "کوچینگ", "ms project",
        "کنترل پروژه", "iso 9001", "okr", "بورس", "ارز دیجیتال", "رمز ارز",
        "سرمایه گذاری", "اینستاگرام",
    ),
    InterestArea.FASHION: (
        "طراحی لباس", "خیاطی", "دوخت", "الگوسازی", "الگو و دوخت", "ضخیم دوزی",
        "نازکدوزی", "مانتو دوزی", "سوزن دوزی", "لباس شب", "مد و پوشاک",
        "clo 3d", "marvelous", "مارولس", "اسکیس",
    ),
}

#: Interests that a career-focused goal reasonably implies, used to broaden a
#: sparse profile rather than to override what the user actually selected.
GOAL_AFFINITY: dict[GoalType, tuple[InterestArea, ...]] = {
    GoalType.FIND_JOB: (
        InterestArea.PROGRAMMING,
        InterestArea.ACCOUNTING,
        InterestArea.GRAPHIC_DESIGN,
        InterestArea.NETWORKING,
    ),
    GoalType.CHANGE_CAREER: (
        InterestArea.PROGRAMMING,
        InterestArea.ARTIFICIAL_INTELLIGENCE,
        InterestArea.ACCOUNTING,
    ),
    # Deepening a current field: the cross-field skills most roles now ask for.
    GoalType.UPSKILL: (
        InterestArea.ARTIFICIAL_INTELLIGENCE,
        InterestArea.PROGRAMMING,
    ),
    GoalType.IMMIGRATION: (InterestArea.FOREIGN_LANGUAGES,),
    GoalType.INCREASE_INCOME: (
        InterestArea.PROGRAMMING,
        InterestArea.ARTIFICIAL_INTELLIGENCE,
        InterestArea.WEB_DESIGN,
    ),
    GoalType.START_BUSINESS: (
        InterestArea.GRAPHIC_DESIGN,
        InterestArea.WEB_DESIGN,
    ),
    GoalType.PERSONAL_INTEREST: (
        InterestArea.ART,
        InterestArea.PHOTOGRAPHY,
        InterestArea.FILMMAKING,
    ),
}

#: Categories that carry no subject meaning and must not drive interest matching.
NON_SUBJECT_CATEGORY_NAMES: frozenset[str] = frozenset(
    {"دوره ها", "دوره های برگزاره شده", "دوره های برگزار شده", "سمینار-همایش-ورکشاپ"}
)


#: Short Persian terms that are nonetheless highly discriminative.
#:
#: The length heuristic in :func:`validate_interest_keywords` exists to prompt
#: review, not to forbid short words — and because :func:`contains_term` matches
#: whole words, a short term cannot match inside a longer one. Each entry here is
#: a reviewed exception:
#:
#:   هلو  Holoo, an Iranian accounting software product
#:   هک   "hack" — unambiguous in a course catalogue
#:   هنر  "art" — the subject word itself; there is no longer synonym
#:   چرم  "leather" — a specific craft material
SHORT_TERM_ALLOWLIST: frozenset[str] = frozenset({"هلو", "هک", "هنر", "چرم"})


def validate_interest_keywords() -> list[str]:
    """Check every interest vocabulary for non-discriminative terms.

    Returns a list of problems, empty when the vocabularies are clean. Called by a
    test rather than at import time, so a vocabulary edit fails CI with a clear
    message instead of breaking startup.

    Two classes of problem are detected:

    1. A term on :data:`GENERIC_TERM_DENYLIST` — known marketing boilerplate that
       appears on courses of every subject.
    2. A short Persian term not on :data:`SHORT_TERM_ALLOWLIST`, which is usually
       a head word rather than a subject. Latin tokens are exempt: "sql", "ai",
       "c#" and "ccna" are all short *and* highly specific.
    """
    problems: list[str] = []

    for interest, terms in INTEREST_KEYWORDS.items():
        for term in terms:
            normalized = term.strip()

            if normalized in GENERIC_TERM_DENYLIST:
                problems.append(
                    f"{interest.value}: '{term}' is on the generic-term denylist; "
                    "it appears on courses of every subject and would produce a "
                    "false interest-match claim."
                )

            is_latin = all(character.isascii() for character in normalized)
            if (
                not is_latin
                and len(normalized) < 4
                and normalized not in SHORT_TERM_ALLOWLIST
            ):
                problems.append(
                    f"{interest.value}: '{term}' is short for a Persian term. If it "
                    "is genuinely discriminative, add it to SHORT_TERM_ALLOWLIST "
                    "with a note; otherwise prefer a fuller phrase."
                )

    return problems


def keywords_for_interests(interests: list[InterestArea]) -> set[str]:
    """Collect the keyword vocabulary implied by a set of interests."""
    vocabulary: set[str] = set()
    for interest in interests:
        vocabulary.update(INTEREST_KEYWORDS.get(interest, ()))
    return vocabulary


def category_names_for_interests(interests: list[InterestArea]) -> set[str]:
    """Collect subject-bearing upstream category names for a set of interests."""
    names: set[str] = set()
    for interest in interests:
        names.update(INTEREST_TO_CATEGORY_NAMES.get(interest, ()))
    return names - NON_SUBJECT_CATEGORY_NAMES


def interest_query_text(interests: list[InterestArea], goals: list[GoalType]) -> str:
    """Build a Persian text query for semantic retrieval from a user's profile.

    The embedding model is multilingual and sentence-level, so it performs better
    against a natural-language description than against a bag of enum names.
    """
    fragments: list[str] = []
    for interest in interests:
        keywords = INTEREST_KEYWORDS.get(interest, ())
        # Take the leading, most representative terms for each interest.
        fragments.extend(keywords[:6])
    # A goal only widens the query when the visitor named no subject. Mixing
    # "find a job" vocabulary into an explicit photography query used to pull in
    # programming and accounting.
    for goal in goals if not interests else ():
        for implied in GOAL_AFFINITY.get(goal, ())[:2]:
            fragments.extend(INTEREST_KEYWORDS.get(implied, ())[:3])
    # De-duplicate while preserving order.
    seen: set[str] = set()
    ordered = [f for f in fragments if not (f in seen or seen.add(f))]
    return "آموزش " + "، ".join(ordered[:40])
