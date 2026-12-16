"""Reading a visitor's own words into structured signals.

Plain rules over the existing Persian normaliser: no model, no network call, a
fraction of a millisecond. The trade-off is deliberate. Rules miss unusual
phrasing, so every reading is returned with the words it came from and the UI
shows it back to the visitor, who can correct it.

The central difficulty in Persian is that the verb that decides the meaning comes
*last*: «پایتون بلدم» and «پایتون بلد نیستم» share everything but the ending. Text
is therefore split into clauses, and each subject is judged by the nearest cue
that follows it, falling back to one that precedes it (the English order).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from common.enums import (
    CertificateImportance,
    DeliveryPreference,
    DifficultyLevel,
    GoalType,
    InterestArea,
)
from engine.nlp.persian import contains_term
from engine.recommender.curriculum import (
    LANGUAGES,
    SKILL_INTERESTS,
    any_term,
    match_key,
    skill_spans,
)
from engine.recommender.taxonomy import INTEREST_KEYWORDS

#: Longest text accepted. A paragraph is plenty, and the embedding model reads
#: only its first 128 tokens anyway.
MAX_LENGTH = 1000


@dataclass(frozen=True, slots=True)
class Reading:
    """One thing understood from the text, and the words it came from."""

    field: str
    value: str
    evidence: str


@dataclass(slots=True)
class TextSignals:
    """Everything extracted from one free-text answer."""

    goal: GoalType | None = None
    level: DifficultyLevel | None = None
    interests: tuple[InterestArea, ...] = ()
    disliked_interests: tuple[InterestArea, ...] = ()
    known_skills: tuple[str, ...] = ()
    unknown_skills: tuple[str, ...] = ()
    wanted_skills: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    language_level: str | None = None
    weekly_hours: float | None = None
    budget_toman: int | None = None
    budget_is_total: bool = False
    delivery: DeliveryPreference | None = None
    certificate: CertificateImportance | None = None
    for_minor: bool = False
    #: Fields the visitor explicitly says replace an earlier answer.
    corrections: frozenset[str] = frozenset()
    readings: list[Reading] = field(default_factory=list)

    @property
    def names_a_subject(self) -> bool:
        return bool(self.interests or self.wanted_skills or self.languages)


# ------------------------------------------------------------------- cleaning

_TAGS = re.compile(r"<[^>]{0,200}>")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
#: Phone, national-id and card numbers: ten or more digits, however grouped.
_LONG_NUMBER = re.compile(r"(?<!\d)\+?\d(?:[\s-]?\d){9,18}(?!\d)")


def clean_free_text(text: str | None) -> str:
    """Make a visitor's text safe and minimal before it is stored.

    Markup and control characters are dropped, and contact details are removed:
    they play no part in a recommendation, so there is no reason to keep them.
    """
    if not text:
        return ""
    out = _CONTROL.sub("", _TAGS.sub(" ", text))
    out = _EMAIL.sub(" ", out)
    # `\d` already covers Persian and Arabic digits.
    out = _LONG_NUMBER.sub(" ", out)
    out = re.sub(r"[ \t]+", " ", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()[:MAX_LENGTH]


# ----------------------------------------------------------------------- cues

_UNKNOWN = (
    "بلد نیستم", "نمی دانم", "نمی دونم", "نمیدونم", "نمیدانم", "آشنا نیستم",
    "آشنایی ندارم", "تجربه ای ندارم", "تجربه ندارم", "سر در نمیارم", "ضعیفم", "ضعف دارم",
    "don't know", "do not know", "dont know", "no experience", "not familiar",
)
_DISLIKE = (
    "علاقه ندارم", "علاقه ای ندارم", "نمی خوام", "نمیخوام", "نمی خواهم", "نمیخواهم",
    "دوست ندارم", "به جز", "بجز", "غیر از", "خوشم نمیاد",
    "don't want", "do not want", "not interested", "don't like", "except",
)
_KNOWN = (
    "بلدم", "بلد هستم", "مسلطم", "مسلط هستم", "تسلط دارم", "کار کردم", "کار کرده ام",
    "کار کرده م", "یاد گرفتم", "یاد گرفته ام", "گذراندم", "گذروندم", "گذرونده ام",
    "گذرانده ام", "آشنا هستم", "آشنام", "آشنایی دارم", "می دانم", "می دونم", "میدونم",
    "تجربه دارم", "سابقه دارم", "خوندم", "خوانده ام",
    "i know", "i already know", "experience with", "experience in", "familiar with",
    "i have learned", "i've learned", "i can use", "good at", "worked with",
)
_WANT = (
    "می خوام", "میخوام", "می خواهم", "میخواهم", "علاقه", "علاقه مندم", "دنبال",
    "یاد بگیرم", "یاد گرفتن", "دوست دارم", "وارد", "قصد دارم", "هدفم", "ادامه بدم",
    "want", "learn", "interested", "looking for", "would like", "become", "study",
)
_CUES: tuple[tuple[str, str], ...] = tuple(
    (kind, term)
    for kind, terms in (
        ("unknown", _UNKNOWN), ("dislike", _DISLIKE), ("known", _KNOWN), ("want", _WANT),
    )
    for term in terms
)

_NEGATED_VERB = re.compile(r"(?:ندارم|نیستم|نیست|نداره|ندارد|نمی ?\w+|نباشه|نباشد)")
_CORRECTION = (
    "در واقع", "اشتباه زدم", "اشتباه انتخاب کردم", "اشتباه وارد کردم", "اشتباهه",
    "تصحیح", "اصلاح می کنم", "منظورم", "برخلاف پاسخ", "actually", "correction", "i meant",
)

_CLAUSES = re.compile(
    r"[!?؟;؛\n]+|\.(?!\d)|[,،](?!\d)|\s(?:ولی|اما|البته|but|however|although)\s"
)

_GOALS: tuple[tuple[GoalType, tuple[str, ...]], ...] = (
    (GoalType.CHANGE_CAREER, (
        "تغییر شغل", "شغلم رو عوض", "شغلم را عوض", "کارم رو عوض", "کارم را عوض",
        "تغییر مسیر شغلی", "change career", "career change", "switch career", "change my job")),
    (GoalType.UPSKILL, (
        "ارتقای تخصص", "ارتقا تخصص", "ارتقای مهارت", "افزایش تخصص", "تخصصم رو", "تخصصم را",
        "حرفه ای تر", "مهارتم رو بیشتر", "مهارتم را بیشتر", "در رشته خودم", "در کار فعلیم",
        "upskill", "upskilling", "level up my skills", "advance in my field")),
    (GoalType.IMMIGRATION, (
        "مهاجرت", "اپلای", "از ایران برم", "immigration", "immigrate", "migrate")),
    (GoalType.START_BUSINESS, (
        "کسب و کار خودم", "کسب و کار شخصی", "بیزینس خودم", "راه اندازی کسب و کار",
        "فروشگاه خودم", "استارتاپ", "start a business", "my own business", "startup")),
    (GoalType.FIND_JOB, (
        "کار پیدا", "شغل پیدا", "پیدا کردن کار", "پیدا کردن شغل", "استخدام", "جویای کار",
        "بیکارم", "وارد بازار کار", "دنبال کار", "دنبال شغل", "اشتغال", "find a job", "get a job", "get hired", "employment")),
    (GoalType.INCREASE_INCOME, (
        "افزایش درآمد", "درآمد بیشتر", "درآمدم", "کسب درآمد", "پول دربیارم",
        "increase income", "increase my income", "earn more", "extra income")),
    (GoalType.PERSONAL_INTEREST, (
        "سرگرمی", "علاقه شخصی", "برای دل خودم", "اوقات فراغت", "hobby", "for fun")),
)

_LEVELS: tuple[tuple[DifficultyLevel, tuple[str, ...]], ...] = (
    (DifficultyLevel.NONE, (
        "از صفر", "هیچ تجربه ای", "بدون تجربه", "بی تجربه", "تجربه ای ندارم", "تجربه ندارم",
        "تجربه ای نداشتم", "تجربه نداشتم", "هیچی بلد نیستم", "هیچ چیز بلد نیستم", "تازه کار",
        "تازه کارم", "complete beginner", "absolute beginner",
        "from scratch", "no experience", "never done")),
    (DifficultyLevel.BEGINNER, (
        "مبتدی", "مبتدی ام", "مبتدیم", "سطح مقدماتی", "در حد مقدماتی", "آشنایی مقدماتی",
        "آشنایی اولیه", "یکم بلدم", "یه کم بلدم", "کمی بلدم", "یک کم بلدم", "beginner")),
    (DifficultyLevel.INTERMEDIATE, (
        "سطح متوسط", "در حد متوسط", "سطحم متوسطه", "سطحم متوسط است", "متوسطم", "intermediate")),
    (DifficultyLevel.ADVANCED, (
        "حرفه ای هستم", "حرفه ایم", "سطح پیشرفته هستم", "سطحم پیشرفته", "در حد پیشرفته",
        "i am advanced", "i'm advanced", "advanced level")),
)
#: Said about one named tool, these mean "not that tool", not "new to the field".
_LEVEL_ABOUT_A_TOOL = frozenset({"تجربه ای ندارم", "تجربه ندارم", "no experience"})

_CEFR = re.compile(r"(?<![a-z0-9])([abc][12])(?![a-z0-9])")

_NUMBER_WORDS = {
    "یک": 1, "یه": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "شیش": 6,
    "هفت": 7, "هشت": 8, "نه": 9, "ده": 10, "دوازده": 12, "پانزده": 15, "پونزده": 15,
    "بیست": 20, "سی": 30,
}
_NUM = (
    r"(?<![\w.])(\d+(?:[./]\d+)?|"
    + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True))
    + r")(?![\d])"
)
_RANGE = rf"{_NUM}(?:\s*(?:تا|الی|-|to|or)\s*{_NUM})?"
_HOUR = r"\s*(?:ساعت|hours?|hrs?)"
_WEEKLY = (
    re.compile(rf"(?:هفته ای|در هفته|هفتگی|هر هفته|per week|a week|weekly)\D{{0,25}}?{_RANGE}{_HOUR}"),
    re.compile(rf"{_RANGE}{_HOUR}\D{{0,15}}?(?:هفته|per week|a week|weekly|each week)"),
)
_DAILY = (
    re.compile(rf"(?:روزی|روزانه|در روز|هر روز|per day|a day|daily)\D{{0,15}}?{_RANGE}{_HOUR}"),
    re.compile(rf"{_RANGE}{_HOUR}\D{{0,10}}?(?:در روز|per day|a day|daily|every day)"),
)
#: "Two hours a day" rarely means seven days; five is the cautious reading, and
#: the UI shows the resulting weekly figure for the visitor to check.
_STUDY_DAYS = 5

_MONEY = re.compile(
    rf"{_RANGE}(\s*و\s*نیم)?\s*(میلیون|ملیون|میلیونی|هزار|million|m(?![a-z]))?"
    r"\s*(تومان|تومن|ریال|toman)?"
)
_MONEY_CONTEXT = (
    "بودجه", "بودجه ام", "بودجم", "هزینه", "شهریه", "budget", "cost", "پرداخت", "خرج", "پول",
)
_NOT_A_BUDGET = ("درآمد", "درآمدم", "حقوق", "حقوقم", "فروشم", "salary", "income")
_TOTAL = ("در مجموع", "مجموعا", "کلا", "روی هم", "کل بودجه", "کل هزینه", "in total", "total")

_ONLINE = ("آنلاین", "مجازی", "غیرحضوری", "غیر حضوری", "از راه دور", "online", "remote", "remotely")
_IN_PERSON = ("حضوری", "سر کلاس", "in person", "in-person", "on site")
_DELIVERY_CONTEXT = (
    "کلاس", "کلاس ها", "دوره", "دوره ها", "شرکت", "آموزش", "باشه", "باشد", "ترجیح", "فقط",
    "به صورت", "بصورت", "می تونم", "می توانم", "یاد بگیرم", "می خوام", "نمی تونم",
    "class", "classes", "course", "courses", "prefer", "only", "study", "learn",
)
_ONLINE_BUSINESS = re.compile(
    r"(?:فروش|فروشگاه|کسب و کار|بیزینس|بازاریابی|تبلیغات|درآمد|shop|store|business|sales) ?(?:آنلاین|online)"
    r"|online (?:shop|store|business|sales|marketing)"
)
_NOT_IN_PERSON = re.compile(r"غیر ?حضوری")

_CERTIFICATE = ("مدرک", "گواهی", "گواهینامه", "سرتیفیکیت", "certificate", "certification")
_CERT_NO = (
    "مهم نیست", "نیاز ندارم", "نیازی ندارم", "لازم نیست", "لازم ندارم", "فرقی نداره",
    "not important", "don't need", "do not need",
)
_CERT_YES = (
    "حتما", "ضروری", "مهمه", "مهم است", "مهم هست", "لازم دارم", "نیاز دارم", "می خوام",
    "میخوام", "می خواهم", "معتبر", "داشته باشه", "داشته باشد", "بگیرم",
    "need", "important", "must", "want",
)

_MINOR = (
    "فرزندم", "پسرم", "دخترم", "بچه ام", "بچم", "کودکم", "نوجوانم",
    "my son", "my daughter", "my child", "my kid",
)

#: Plain wordings a visitor uses that never appear on a course page.
_GENERIC_SUBJECTS: dict[InterestArea, tuple[str, ...]] = {
    InterestArea.PROGRAMMING: ("برنامه نویس", "کد بزنم", "کدنویس", "programming", "developer", "coding"),
    InterestArea.ARTIFICIAL_INTELLIGENCE: ("artificial intelligence",),
    InterestArea.WEB_DESIGN: ("سایت بسازم", "طراح سایت", "وب سایت", "وبسایت", "web design", "website"),
    InterestArea.GRAPHIC_DESIGN: ("گرافیست", "طراح گرافیک", "graphic design", "graphic designer"),
    InterestArea.FOREIGN_LANGUAGES: ("زبان یاد بگیرم", "زبان خارجی", "کلاس زبان"),
    InterestArea.ACCOUNTING: ("حسابدار", "accounting", "accountant"),
    InterestArea.ARCHITECTURE: ("معمار", "مدل سازی سه بعدی", "architecture", "architect"),
    InterestArea.NETWORKING: ("ادمین شبکه", "networking"),
    InterestArea.SECURITY: ("هکر", "cybersecurity"),
    InterestArea.FILMMAKING: ("فیلم بسازم", "فیلم ساز", "filmmaking", "video editing"),
    InterestArea.PHOTOGRAPHY: ("عکاس", "عکس بگیرم", "photographer"),
    InterestArea.ART: ("نقاش", "painting", "drawing"),
    InterestArea.BUSINESS: ("مدیریت", "بازاریاب", "فروشنده", "sales", "business management"),
    InterestArea.FASHION: ("خیاط", "طراح لباس", "مد و لباس", "fashion", "sewing"),
}


# ----------------------------------------------------------------- extraction


def extract_signals(text: str | None) -> TextSignals:
    """Read every supported signal from a free-text answer."""
    signals = TextSignals()
    cleaned = clean_free_text(text)
    if not cleaned:
        return signals

    # Thousands separators would otherwise be read as clause boundaries.
    cleaned = re.sub(r"(?<=\d)[،٬,](?=\d{3})", "", cleaned)
    # Clauses are cut from the original so the evidence shown back to the visitor
    # is their own wording, not the folded form.
    clauses = [(raw.strip(), match_key(raw)) for raw in _CLAUSES.split(cleaned) if raw.strip()]

    subject: dict[InterestArea, int] = {}
    disliked: set[InterestArea] = set()
    buckets: dict[str, list[str]] = {"known": [], "unknown": [], "want": [], "dislike": []}
    corrections: set[str] = set()
    previous_corrects = False
    previous_money = False

    for raw, key in clauses:
        corrects = any_term(key, _CORRECTION)
        before = len(signals.readings)
        spans = skill_spans(key)

        _read_goal(signals, raw, key)
        _read_level(signals, raw, key, names_a_skill=bool(spans))
        _read_time(signals, raw, key)
        _read_budget(signals, raw, key, carried=previous_money)
        _read_delivery(signals, raw, key)
        _read_certificate(signals, raw, key)
        _read_language(signals, raw, key)
        signals.for_minor = signals.for_minor or any_term(key, _MINOR)

        for skill_id, start, end in spans:
            polarity = _polarity_at(key, start, end)
            if skill_id not in buckets[polarity]:
                buckets[polarity].append(skill_id)
                signals.readings.append(Reading(f"skill_{polarity}", skill_id, raw))

        for interest in InterestArea:
            terms = (*INTEREST_KEYWORDS.get(interest, ()), *_GENERIC_SUBJECTS.get(interest, ()))
            for term in dict.fromkeys(match_key(t) for t in terms):
                if not contains_term(key, term):
                    continue
                start = key.find(term)
                polarity = _polarity_at(key, start, start + len(term))
                if polarity == "dislike":
                    disliked.add(interest)
                elif polarity == "want":
                    subject[interest] = subject.get(interest, 0) + 1

        if corrects or previous_corrects:
            corrections |= {r.field for r in signals.readings[before:]}
        previous_corrects = corrects
        previous_money = any(term in key for term in _MONEY_CONTEXT)

    known = tuple(buckets["known"])
    signals.known_skills = known
    signals.unknown_skills = tuple(s for s in buckets["unknown"] if s not in known)
    signals.wanted_skills = tuple(
        s for s in buckets["want"] if s not in known and s not in buckets["dislike"]
    )
    signals.disliked_interests = tuple(i for i in InterestArea if i in disliked)
    signals.interests = _choose_interests(signals, subject, disliked)
    signals.corrections = frozenset(corrections)
    return signals


def _choose_interests(
    signals: TextSignals, subject: dict[InterestArea, int], disliked: set[InterestArea]
) -> tuple[InterestArea, ...]:
    """Pick the fewest interests that explain what the visitor asked for.

    Python belongs to programming and to AI alike. Taking every interest a skill
    touches would turn one wish into four roadmaps, so the interest explaining
    the most evidence is taken first and the next only for what it leaves over.
    """
    if signals.languages:
        subject[InterestArea.FOREIGN_LANGUAGES] = (
            subject.get(InterestArea.FOREIGN_LANGUAGES, 0) + 2
        )
    evidence = list(signals.wanted_skills)
    if not evidence and not subject:
        # Something already known explains where the visitor comes from, not what
        # they want, unless it is all they said.
        evidence = list(signals.unknown_skills or signals.known_skills)

    order = {interest: position for position, interest in enumerate(InterestArea)}
    uncovered = set(evidence)
    chosen: list[InterestArea] = []

    def explains(interest: InterestArea) -> set[str]:
        return {s for s in uncovered if interest in SKILL_INTERESTS.get(s, ())}

    while uncovered:
        options = [i for i in InterestArea if i not in disliked and i not in chosen]
        if not options:
            break
        best = min(options, key=lambda i: (-len(explains(i)), -subject.get(i, 0), order[i]))
        if not explains(best):
            break
        chosen.append(best)
        uncovered -= explains(best)

    covered_by_skill = {i for s in evidence for i in SKILL_INTERESTS.get(s, ())}
    for interest in sorted(subject, key=lambda i: (-subject[i], order[i])):
        # A subject word that only echoes a skill already explained adds nothing.
        if interest not in disliked and interest not in chosen and interest not in covered_by_skill:
            chosen.append(interest)
    return tuple(chosen[:3])


def _polarity_at(key: str, start: int, end: int) -> str:
    """How the visitor relates to the subject at this position."""
    after: list[tuple[int, int, str]] = []
    before: list[tuple[int, int, str]] = []
    for kind, term in _CUES:
        position = key.find(term)
        while position != -1:
            stop = position + len(term)
            if contains_term(key[max(0, position - 1) : stop + 1], term):
                if position >= end:
                    after.append((position, -len(term), kind))
                elif stop <= start:
                    before.append((-stop, -len(term), kind))
            position = key.find(term, position + 1)

    latin = sum(c.isascii() and c.isalpha() for c in key) > len(key) * 0.6
    for group in (before, after) if latin else (after, before):
        if group:
            return min(group)[2]
    return "want"


def _negated_after(key: str, term: str) -> bool:
    tail = key[key.find(term) + len(term) :][:30]
    return bool(_NEGATED_VERB.search(tail))


def _first_term(key: str, terms: tuple[str, ...]) -> str | None:
    return next((t for t in map(match_key, terms) if contains_term(key, t)), None)


def _read_goal(signals: TextSignals, raw: str, key: str) -> None:
    if signals.goal is not None:
        return
    for goal, terms in _GOALS:
        term = _first_term(key, terms)
        if term and not _negated_after(key, term):
            signals.goal = goal
            signals.readings.append(Reading("goal", goal.value, raw))
            return


def _read_level(signals: TextSignals, raw: str, key: str, *, names_a_skill: bool) -> None:
    if signals.level is not None:
        return
    for level, terms in _LEVELS:
        term = _first_term(key, terms)
        if not term:
            continue
        if names_a_skill and term in _LEVEL_ABOUT_A_TOOL:
            continue
        signals.level = level
        signals.readings.append(Reading("current_level", level.value, raw))
        return


def _number(token: str | None) -> float | None:
    if not token:
        return None
    if token in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[token])
    return float(token.replace("/", "."))


def _read_time(signals: TextSignals, raw: str, key: str) -> None:
    if signals.weekly_hours is not None:
        return
    for patterns, factor in ((_WEEKLY, 1), (_DAILY, _STUDY_DAYS)):
        for pattern in patterns:
            match = pattern.search(key)
            if not match:
                continue
            low, high = _number(match.group(1)), _number(match.group(2))
            hours = ((low + high) / 2 if high else low) * factor
            if 0 < hours <= 80:
                signals.weekly_hours = round(hours, 1)
                signals.readings.append(Reading("weekly_time", f"{hours:g}", raw))
                return


def _read_budget(signals: TextSignals, raw: str, key: str, *, carried: bool = False) -> None:
    """``carried``: the previous clause was about money («بودجه‌ام را اشتباه زدم،
    در واقع ۱۰ میلیون است»), so a figure here is the budget too."""
    if signals.budget_toman is not None:
        return
    in_context = carried or any(term in key for term in _MONEY_CONTEXT)
    if any_term(key, _NOT_A_BUDGET) and "بودجه" not in key and "budget" not in key:
        return
    for match in _MONEY.finditer(key):
        low, high, half, scale, unit = match.groups()
        # A bare number is money only when a unit or the sentence says so.
        if not (scale or unit) or not (unit or in_context):
            continue
        amount = _number(high) or _number(low) or 0.0
        if half:
            amount += 0.5
        if scale == "هزار":
            amount *= 1_000
        elif scale:
            amount *= 1_000_000
        if unit == "ریال":
            amount /= 10
        if 100_000 <= amount <= 1_000_000_000:
            signals.budget_toman = int(amount)
            signals.budget_is_total = any_term(key, _TOTAL)
            signals.readings.append(Reading("budget", str(int(amount)), raw))
            return


def _read_delivery(signals: TextSignals, raw: str, key: str) -> None:
    if signals.delivery is not None:
        return
    stripped = _NOT_IN_PERSON.sub("آنلاین", _ONLINE_BUSINESS.sub(" ", key))
    if not any_term(stripped, _DELIVERY_CONTEXT):
        return
    online, in_person = _first_term(stripped, _ONLINE), _first_term(stripped, _IN_PERSON)
    if bool(online) == bool(in_person):
        # Neither, or both in one clause with no safe way to tell them apart.
        return
    negated = _negated_after(stripped, online or in_person or "")
    wants_online = bool(online) != negated
    signals.delivery = DeliveryPreference.ONLINE if wants_online else DeliveryPreference.IN_PERSON
    signals.readings.append(Reading("delivery_preference", signals.delivery.value, raw))


def _read_certificate(signals: TextSignals, raw: str, key: str) -> None:
    if signals.certificate is not None or not any_term(key, _CERTIFICATE):
        return
    if any_term(key, _CERT_NO):
        signals.certificate = CertificateImportance.NOT_IMPORTANT
    elif any_term(key, _CERT_YES):
        signals.certificate = CertificateImportance.ESSENTIAL
    else:
        return
    signals.readings.append(Reading("certificate_importance", signals.certificate.value, raw))


def _read_language(signals: TextSignals, raw: str, key: str) -> None:
    found = False
    for language, terms in LANGUAGES.items():
        term = _first_term(key, terms)
        if not term:
            continue
        start = key.find(term)
        if _polarity_at(key, start, start + len(term)) == "dislike":
            continue
        found = True
        if language not in signals.languages:
            signals.languages = (*signals.languages, language)
            signals.readings.append(Reading("language", language, raw))
    # "B1" alone could be a floor plan; it counts only next to a language.
    if signals.language_level is None and (found or any_term(key, ("زبانم", "زبان", "language"))):
        level = _CEFR.search(key)
        if level:
            signals.language_level = level.group(1).upper()
            signals.readings.append(Reading("language_level", signals.language_level, raw))
