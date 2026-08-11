"""Personalised learning-path generation.

Produces the staged roadmap the brief asks for::

    مرحله اول → مرحله دوم → مرحله سوم → مرحله چهارم

A path is not simply "the top five recommendations in order". Ordering by score
would routinely put an advanced course before its own prerequisite. The ordering
here is a **pedagogical** one, derived from three signals in priority order:

1. **Explicit prerequisite links** between courses, where the extraction found
   them — a real dependency edge.
2. **Difficulty rank** — foundations precede advanced material.
3. **Skill dependency**, via a curated ordering of foundational skills within
   each subject area (e.g. Python before machine learning).

Because the institute publishes duration for only 7% of courses, the path reports
an estimated calendar span **only** when enough of its steps have a real duration.
Inventing "۸ هفته" from nothing would be the kind of confident fabrication this
platform is specifically built to avoid.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from common.enums import DifficultyLevel, InterestArea, difficulty_rank, weekly_hours
from catalog.models import Course
from engine.nlp.persian import normalize
from engine.recommender.dedupe import course_family_key
from engine.recommender.profile import UserProfile

#: Persian ordinal labels for path stages.
STAGE_LABELS_FA: tuple[str, ...] = (
    "مرحله اول",
    "مرحله دوم",
    "مرحله سوم",
    "مرحله چهارم",
    "مرحله پنجم",
    "مرحله ششم",
)

#: Foundational skills that should be learned before others within a subject.
#: Ordered lists: an earlier entry is a prerequisite of later ones. Curated
#: rather than inferred, because a wrong ordering here is actively misleading.
SKILL_PROGRESSION: dict[InterestArea, tuple[tuple[str, ...], ...]] = {
    InterestArea.PROGRAMMING: (
        ("مقدمات", "پایه", "مبانی", "الگوریتم"),
        ("پایتون", "python", "جاوا", "java", "سی شارپ"),
        ("پایگاه داده", "sql", "دیتابیس"),
        ("وب", "django", "جنگو", "api", "فریم ورک"),
    ),
    InterestArea.ARTIFICIAL_INTELLIGENCE: (
        ("پایتون", "python", "مبانی"),
        ("آمار", "ریاضی", "تحلیل داده", "داده کاوی"),
        ("یادگیری ماشین", "machine learning"),
        ("یادگیری عمیق", "deep learning", "شبکه عصبی"),
    ),
    InterestArea.GRAPHIC_DESIGN: (
        ("مبانی", "اصول طراحی", "رنگ"),
        ("فتوشاپ", "photoshop"),
        ("ایلاستریتور", "illustrator", "کورل"),
        ("ایندیزاین", "indesign", "تایپوگرافی", "لوگو"),
    ),
    InterestArea.ACCOUNTING: (
        ("مقدماتی", "پایه", "اصول"),
        ("اکسل", "excel"),
        ("حقوق و دستمزد", "دفترداری"),
        ("مالیاتی", "مالیات", "ارزش افزوده"),
        ("حسابرسی", "جامع", "بازار کار"),
    ),
    InterestArea.WEB_DESIGN: (
        ("html", "css", "مبانی"),
        ("جاوااسکریپت", "javascript"),
        ("وردپرس", "wordpress", "طراحی سایت"),
        ("react", "ری اکت", "فرانت اند"),
    ),
    InterestArea.NETWORKING: (
        ("مبانی شبکه", "network+", "مقدماتی"),
        ("ccna", "سیسکو"),
        ("لینوکس", "linux", "ویندوز سرور"),
        ("ccnp", "امنیت", "مجازی سازی"),
    ),
    InterestArea.PHOTOGRAPHY: (
        ("مبانی", "پایه", "اصول عکاسی"),
        ("نورپردازی", "استودیو"),
        ("لایتروم", "lightroom", "رتوش", "فتوشاپ"),
    ),
    InterestArea.FOREIGN_LANGUAGES: (
        ("a1",),
        ("a2",),
        ("b1",),
        ("b2",),
        ("c1", "ielts", "آیلتس", "تافل"),
    ),
}


@dataclass(slots=True)
class PathStep:
    """One stage of a learning path."""

    step_number: int
    title_fa: str
    course: Course | None
    rationale_fa: str | None = None
    estimated_hours: float | None = None
    is_optional: bool = False


@dataclass(slots=True)
class LearningPathPlan:
    """A generated roadmap, ready to persist."""

    title_fa: str
    summary_fa: str | None
    steps: list[PathStep] = field(default_factory=list)
    total_hours: float | None = None
    total_cost_toman: Decimal | None = None
    estimated_weeks: float | None = None

    @property
    def has_duration_estimate(self) -> bool:
        return self.estimated_weeks is not None


class LearningPathBuilder:
    """Builds a pedagogically ordered path from recommended courses."""

    #: Steps beyond this are more plan than path, and stop being actionable.
    MAX_STEPS = 5
    #: Minimum fraction of steps needing a known duration before a calendar
    #: estimate is published.
    DURATION_COVERAGE_THRESHOLD = 0.6

    def build(
        self, courses: list[Course], profile: UserProfile, *, max_steps: int | None = None
    ) -> LearningPathPlan | None:
        """Order ``courses`` into a learning path for ``profile``.

        Returns ``None`` when there is nothing meaningful to sequence — a
        single-course "roadmap" is noise, and an honest absence is better than a
        decorative diagram.
        """
        limit = max_steps or self.MAX_STEPS
        eligible = self._distinct_families(courses)
        if len(eligible) < 2:
            return None

        ordered = self._order_pedagogically(eligible, profile)[:limit]

        steps: list[PathStep] = []
        for index, course in enumerate(ordered):
            steps.append(
                PathStep(
                    step_number=index + 1,
                    title_fa=self._step_title(course),
                    course=course,
                    rationale_fa=self._rationale(course, index, profile),
                    estimated_hours=course.duration_hours,
                    # Anything past the third stage is a suggestion, not a
                    # commitment; marking it optional keeps the plan credible.
                    is_optional=index >= 3,
                )
            )

        return LearningPathPlan(
            title_fa=self._path_title(profile),
            summary_fa=self._path_summary(profile, len(steps)),
            steps=steps,
            total_hours=self._total_hours(ordered),
            total_cost_toman=self._total_cost(ordered),
            estimated_weeks=self._estimated_weeks(ordered, profile),
        )

    # ------------------------------------------------------------- ordering

    @staticmethod
    def _distinct_families(courses: list[Course]) -> list[Course]:
        """Keep one course per family, preserving input order.

        A path must never list two cohorts of the same course as consecutive
        stages.
        """
        seen: set[str] = set()
        unique: list[Course] = []
        for course in courses:
            key = course_family_key(course.title_fa)
            if key not in seen:
                seen.add(key)
                unique.append(course)
        return unique

    def _order_pedagogically(
        self, courses: list[Course], profile: UserProfile
    ) -> list[Course]:
        """Sort courses into a defensible learning order.

        Sorted on a composite key rather than topologically: the prerequisite
        graph recoverable from this catalogue is sparse (40% coverage, mostly
        prose), so a total order over stable proxies is both simpler and more
        robust than a partial order with mostly missing edges.
        """
        prerequisite_depth = self._prerequisite_depth(courses)

        def sort_key(course: Course) -> tuple[int, int, int, float]:
            return (
                # 1. Explicit dependency depth, where known.
                prerequisite_depth.get(course.id, 0),
                # 2. Difficulty: foundations first.
                difficulty_rank(course.difficulty),
                # 3. Curated skill progression within the subject.
                self._progression_stage(course, profile),
                # 4. Price, as a stable tie-break that favours a cheaper start.
                float(course.effective_price or 0),
            )

        return sorted(courses, key=sort_key)

    @staticmethod
    def _prerequisite_depth(courses: list[Course]) -> dict[int, int]:
        """Depth of each course in the prerequisite graph among ``courses``.

        An edge is inferred when one course's prerequisite text names another
        course in the same set. Only same-set matches count — a prerequisite
        naming a course the institute does not offer cannot be sequenced.
        """
        by_key: dict[str, Course] = {
            normalize(course.title_fa, keep_newlines=False): course for course in courses
        }
        depth: dict[int, int] = {course.id: 0 for course in courses}

        for course in courses:
            for prerequisite in course.prerequisites or []:
                needle = normalize(prerequisite, keep_newlines=False)
                for title, other in by_key.items():
                    if other.id == course.id:
                        continue
                    # Substring match in either direction: prerequisite text is
                    # rarely an exact title ("پیش‌نیاز: فتوشاپ مقدماتی").
                    if title in needle or needle in title:
                        depth[course.id] = max(depth[course.id], depth[other.id] + 1)
        return depth

    @staticmethod
    def _progression_stage(course: Course, profile: UserProfile) -> int:
        """Position of a course within its subject's curated skill progression.

        Returns a large value when unknown, so unclassifiable courses sort after
        classifiable ones rather than jumping to the front of the path.
        """
        haystack = normalize(
            f"{course.title_fa} {' '.join(course.keywords or [])}", keep_newlines=False
        )
        best: int | None = None
        interests = profile.interests or tuple(SKILL_PROGRESSION)

        for interest in interests:
            for stage_index, markers in enumerate(SKILL_PROGRESSION.get(interest, ())):
                if any(normalize(m, keep_newlines=False) in haystack for m in markers):
                    best = stage_index if best is None else min(best, stage_index)
        return best if best is not None else 99

    # ------------------------------------------------------------ narration

    @staticmethod
    def _step_title(course: Course) -> str:
        """Stage title: the course name with its cohort suffix removed."""
        return course_family_key(course.title_fa) or course.title_fa

    @staticmethod
    def _rationale(course: Course, index: int, profile: UserProfile) -> str:
        """Explain why this stage sits here, using only established facts."""
        if index == 0:
            if course.has_prerequisites is False:
                return "این دوره پیش‌نیازی ندارد و نقطه شروع مناسبی برای شماست."
            if profile.current_level in (DifficultyLevel.NONE, DifficultyLevel.BEGINNER):
                return "به عنوان نقطه شروع، مفاهیم پایه را پوشش می‌دهد."
            return "این دوره پایه مسیر یادگیری شما را می‌سازد."
        if course.prerequisites:
            return "این دوره بر مهارت‌های مرحله‌های پیشین بنا شده است."
        if course.difficulty == DifficultyLevel.ADVANCED:
            return "پس از تسلط بر مراحل قبل، این دوره شما را به سطح پیشرفته می‌رساند."
        return "این مرحله مهارت‌های مرحله قبل را تکمیل می‌کند."

    @staticmethod
    def _path_title(profile: UserProfile) -> str:
        if profile.interests:
            from common.labels import INTEREST_LABELS_FA

            primary = INTEREST_LABELS_FA.get(
                profile.interests[0].value, profile.interests[0].value
            )
            return f"مسیر یادگیری {primary}"
        return "مسیر یادگیری پیشنهادی شما"

    @staticmethod
    def _path_summary(profile: UserProfile, step_count: int) -> str:
        from engine.nlp.persian import to_persian_digits

        count = to_persian_digits(str(step_count))
        base = f"این مسیر در {count} مرحله طراحی شده است"
        if profile.current_level in (DifficultyLevel.NONE, DifficultyLevel.BEGINNER):
            return f"{base} و از سطح پایه آغاز می‌شود."
        return f"{base} و با سطح فعلی شما هم‌خوانی دارد."

    # ------------------------------------------------------------ estimates

    @staticmethod
    def _total_hours(courses: list[Course]) -> float | None:
        """Sum of known durations, or ``None`` if none are known."""
        known = [c.duration_hours for c in courses if c.duration_hours]
        return sum(known) if known else None

    @staticmethod
    def _total_cost(courses: list[Course]) -> Decimal | None:
        """Total price of the path. ``None`` unless every step has a price.

        A partial sum presented as a total would understate the real cost, which
        is exactly the kind of error a prospective student would act on.
        """
        prices = [c.effective_price for c in courses]
        if any(price is None for price in prices):
            return None
        return sum(prices, start=Decimal(0))

    def _estimated_weeks(
        self, courses: list[Course], profile: UserProfile
    ) -> float | None:
        """Project calendar duration from total hours and weekly availability.

        Returns ``None`` unless the user stated their availability *and* enough
        steps have a real duration — see the module docstring on why this is not
        estimated from thin air.
        """
        if profile.weekly_time is None or not courses:
            return None

        with_duration = [c for c in courses if c.duration_hours]
        if len(with_duration) / len(courses) < self.DURATION_COVERAGE_THRESHOLD:
            return None

        total = sum(c.duration_hours or 0 for c in with_duration)
        weekly = weekly_hours(profile.weekly_time)
        if weekly <= 0:
            return None
        return round(total / weekly, 1)
