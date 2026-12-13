"""Deterministic roadmap planner.

Works the way an educational adviser does, and in the same order:

1. **Destination.** Which skills does this interest lead to, and did the visitor
   name a more specific one?
2. **Starting point.** What can be skipped because they know it, and what is only
   *assumed* from their level and should be said aloud?
3. **Prerequisites.** Close the gap between the two over the skill graph, taking
   the institute's published prerequisites into account.
4. **Courses.** Pick one active course per skill. A skill nobody teaches becomes
   a reported gap, never an invented course.
5. **Pace.** Cut to what the weekly time allows and keep the rest as "later".
6. **Phases.** Group the steps so each phase has one purpose, and explain every
   step with facts from the catalogue or the graph.

Everything is a pure function of the candidates, the profile and the scores the
engine already computed. There is no model call, no database access and no
randomness, so the same input always gives the same roadmap.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING

from common.enums import CourseFormat, DifficultyLevel, InterestArea, difficulty_rank
from common.labels import DIFFICULTY_LABELS_FA, GOAL_LABELS_FA, WEEKLY_TIME_LABELS_FA
from engine.nlp.persian import normalize, to_persian_digits
from engine.recommender.curriculum import (
    SKILL_INTERESTS,
    SKILLS,
    Track,
    ancestors,
    any_term,
    cefr_rung,
    is_course_product,
    is_for_minors,
    match_key,
    published_outcomes,
    published_requirements,
    skills_taught,
    tracks_for,
)
from engine.recommender.dedupe import course_family_key
from engine.recommender.profile import UserProfile

if TYPE_CHECKING:  # pragma: no cover
    from catalog.models import Course

_NONE, _BEG = DifficultyLevel.NONE, DifficultyLevel.BEGINNER
_INT, _ADV = DifficultyLevel.INTERMEDIATE, DifficultyLevel.ADVANCED

#: Everyday computer use. «بدون تجربه» answers "how experienced are you in this
#: field", not "can you use a computer", so this is mentioned but never planned
#: unless the visitor says they lack it.
_EVERYDAY = "computer_basics"

#: Hours per week -> most steps worth planning ahead. A student with two hours a
#: week is better served by three clear steps than by a list they never finish.
_STEP_CAPS = ((3.0, 3), (5.0, 4), (10.01, 5))
_MAX_STEPS = 6
_DEFAULT_STEPS = 5

DISCLAIMER_FA = (
    "این نقشه بر اساس پاسخ‌های شما و اطلاعات منتشرشده دوره‌ها ساخته شده و تضمینی برای "
    "استخدام، درآمد یا رسیدن به سطح خاصی نیست. پیش از ثبت‌نام، پیش‌نیاز و زمان هر دوره "
    "را با مشاور مجتمع نهایی کنید."
)


# -------------------------------------------------------------------- output


@dataclass(slots=True)
class Requirement:
    """One thing a step builds on, and where the student gets it."""

    name_fa: str
    #: ``in_path`` | ``known`` | ``assumed`` | ``missing``
    status: str
    step_number: int | None = None
    #: True when the institute publishes it, False for general subject knowledge.
    published: bool = False


@dataclass(slots=True)
class PathStep:
    step_number: int
    title_fa: str
    course: "Course | None"
    rationale_fa: str
    estimated_hours: float | None = None
    is_optional: bool = False
    phase_number: int = 1
    skill_fa: str | None = None
    requirements: list[Requirement] = field(default_factory=list)
    alternatives: list["Course"] = field(default_factory=list)
    over_budget: bool = False
    #: Title of another roadmap of the same run that contains this course.
    shared_with_fa: str | None = None


@dataclass(slots=True)
class PathPhase:
    number: int
    title_fa: str
    objective_fa: str
    #: Objectives quoted from the course pages of this phase. May be empty.
    outcomes_fa: list[str] = field(default_factory=list)
    pacing_fa: str | None = None


@dataclass(slots=True)
class PathGap:
    """Something the student needs that no active course covers."""

    name_fa: str
    reason_fa: str
    #: ``prerequisite`` | ``target``
    kind: str


@dataclass(slots=True)
class AssumedSkill:
    """Skipped because of the stated level or text. Shown so it can be refuted."""

    name_fa: str
    #: ``stated`` (the visitor said so) or ``level`` (inferred from their level).
    basis: str
    course: "Course | None" = None


@dataclass(slots=True)
class LearningPathPlan:
    title_fa: str
    summary_fa: str
    steps: list[PathStep]
    total_hours: float | None
    total_cost_toman: Decimal | None
    estimated_weeks: float | None
    interest: str | None = None
    start_level_fa: str | None = None
    target_fa: str = ""
    progression_fa: str = ""
    phases: list[PathPhase] = field(default_factory=list)
    gaps: list[PathGap] = field(default_factory=list)
    assumed: list[AssumedSkill] = field(default_factory=list)
    #: Courses that come after this plan, in order.
    next_courses: list["Course"] = field(default_factory=list)
    #: Packages sold as one product that cover several steps.
    bundles: list["Course"] = field(default_factory=list)
    weekly_plan_fa: str = ""
    notes_fa: list[str] = field(default_factory=list)
    hours_known_steps: int = 0
    disclaimer_fa: str = DISCLAIMER_FA

    @property
    def declared_requirements(self) -> list[str]:
        """Titles of foundations the plan openly says are assumed, not planned."""
        return [course_family_key(a.course.title_fa) for a in self.assumed if a.course]


# ------------------------------------------------------------------- planner


@dataclass(slots=True)
class _Node:
    skill_id: str
    course: "Course"
    needs: tuple[tuple[str, bool], ...]
    optional: bool = False


class LearningPathBuilder:
    """Builds one roadmap per interest. Stateless and safe to share."""

    def plan(
        self,
        candidates: Sequence["Course"],
        profile: UserProfile,
        interest: InterestArea,
        scores: dict[int, float] | None = None,
    ) -> LearningPathPlan | None:
        """Plan the roadmap for one interest.

        Returns ``None`` only when there is nothing to say: no step and no gap.
        """
        eligible = [
            c for c in candidates
            if is_course_product(c.title_fa)
            and (profile.for_minor or not is_for_minors(c.title_fa))
        ]
        if interest is InterestArea.FOREIGN_LANGUAGES:
            return _LanguagePlan(eligible, profile).build()
        return _SkillPlan(eligible, profile, interest, scores or {}).build()

    def infer_interest(self, ranked: Iterable["Course"]) -> InterestArea | None:
        """Guess a subject from the top matches, for a profile that named none."""
        votes: dict[InterestArea, float] = {}
        for position, course in enumerate(ranked):
            for skill_id in skills_taught(course.title_fa):
                for interest in SKILL_INTERESTS.get(skill_id, ()):
                    votes[interest] = votes.get(interest, 0.0) + 1.0 / (position + 1)
        if not votes:
            return None
        order = list(InterestArea)
        return min(votes, key=lambda i: (-votes[i], order.index(i)))


class _SkillPlan:
    """One planning run. Holds the working state the steps above share."""

    def __init__(
        self,
        courses: Sequence["Course"],
        profile: UserProfile,
        interest: InterestArea,
        scores: dict[int, float],
    ) -> None:
        self.courses = courses
        self.profile = profile
        self.interest = interest
        self.scores = scores
        self.level = profile.current_level
        self.by_skill: dict[str, list[Course]] = {}
        for course in courses:
            for skill_id in skills_taught(course.title_fa):
                self.by_skill.setdefault(skill_id, []).append(course)
        self.track = self._choose_track()
        self.substitutes = dict(self.track.substitutes)

        known: set[str] = set()
        for skill_id in profile.known_skills:
            known |= {skill_id, *ancestors(skill_id)}
        self.known = known - set(profile.unknown_skills)

        self.gaps: dict[str, PathGap] = {}
        # Findings of the chain being built, kept only if the chain is accepted.
        self.pending_gaps: list[tuple[str, str, bool]] = []
        self.pending_assumed: list[str] = []
        self.nodes: dict[str, _Node] = {}
        self.order: list[str] = []
        self.assumed: dict[str, str] = {}

    # ------------------------------------------------------ 1. destination

    def _choose_track(self) -> Track:
        tracks = tracks_for(self.interest)
        text = match_key(self.profile.free_text)
        wanted = set(self.profile.wanted_skills)

        def fit(track: Track) -> tuple[int, int]:
            linked = {*track.targets, *track.electives}
            return (
                2 * len(wanted & linked)
                + sum(any_term(text, (hint,)) for hint in track.hints),
                # First track listed is the default, so it wins a tie.
                -tracks.index(track),
            )

        return max(tracks, key=fit)

    def _targets(self) -> list[str]:
        """Skills to aim for, most important first."""
        here = [
            s for s in self.profile.wanted_skills
            if self.interest in SKILL_INTERESTS.get(s, ()) and s not in self.known
        ]
        ordered = list(dict.fromkeys([*here, *self.track.targets]))
        return [s for s in ordered if s not in self.known]

    # --------------------------------------------------- 2. starting point

    def _is_assumed(self, skill_id: str) -> bool:
        """Whether the stated level makes this skill safe to skip, if declared."""
        if skill_id in self.profile.unknown_skills or skill_id in self.profile.wanted_skills:
            return False
        if skill_id == _EVERYDAY:
            return True
        if self.level not in (_INT, _ADV):
            return False
        ceiling = _BEG if self.level == _INT else _INT
        return difficulty_rank(SKILLS[skill_id].level) <= difficulty_rank(ceiling)

    # ----------------------------------------------------------- 4. courses

    def _pick_course(self, skill_id: str) -> "Course | None":
        options = self.by_skill.get(skill_id)
        return max(options, key=self._course_rank) if options else None

    def _course_rank(self, course: "Course") -> tuple:
        ceiling = self.profile.budget_ceiling_toman
        price = course.effective_price
        affordable = ceiling is None or price is None or price <= ceiling
        wants_advanced = self.level in (_INT, _ADV)
        key = match_key(course.title_fa)
        is_advanced = "پیشرفته" in key and "مقدماتی" not in key
        return (
            affordable,
            # A one-day workshop is an introduction, not a stage of a roadmap.
            course.course_format == CourseFormat.COURSE and "کارگاه یک روزه" not in key,
            is_advanced == wants_advanced,
            round(self.scores.get(course.id, 0.0), 2),
            -float(price) if price is not None else 0.0,
            -course.id,
        )

    def _alternatives(self, skill_id: str, chosen: "Course") -> list["Course"]:
        """Other ways to the same skill: another course, or a sibling skill."""
        pool = list(self.by_skill.get(skill_id, ()))
        for other in self.substitutes.get(skill_id, ()):
            pool += self.by_skill.get(other, ())
        planned = {course_family_key(n.course.title_fa) for n in self.nodes.values()}
        seen = {course_family_key(chosen.title_fa), *planned}
        found: list[Course] = []
        for course in sorted(pool, key=self._course_rank, reverse=True):
            family = course_family_key(course.title_fa)
            if family not in seen:
                seen.add(family)
                found.append(course)
        return found[:2]

    # ----------------------------------------------------- 3. prerequisites

    def _needs(self, skill_id: str, course: "Course | None") -> list[tuple[str, bool]]:
        """What a skill builds on, as ``(skill, published by the institute)``."""
        published: list[str] = []
        curated = list(SKILLS[skill_id].needs)
        for group in published_requirements(course) if course is not None else []:
            # A line contradicting the subject order is extraction noise: the
            # Python page mentions AI courses, which come after it.
            options = [s for s in group if s != skill_id and skill_id not in ancestors(s)]
            if not options:
                continue
            published.append(self._easiest(options))
            if len(options) > 1:
                # «وردپرس یا وب دیزاین یک»: the page accepts either, so the
                # graph's own preference no longer binds.
                curated = [s for s in curated if s not in options]
        needs = [(s, True) for s in dict.fromkeys(published)]
        needs += [(s, False) for s in curated if s not in published]
        return needs

    def _easiest(self, options: Sequence[str]) -> str:
        """Of several acceptable foundations, the one the student is closest to."""
        targets = self.track.targets
        return min(
            options,
            key=lambda s: (
                s not in self.known,
                s not in self.nodes,
                s not in self.by_skill,
                targets.index(s) if s in targets else len(targets),
                s,
            ),
        )

    def _chain(self, skill_id: str, visiting: frozenset[str] = frozenset()) -> list[_Node]:
        """New steps needed to reach a skill, foundations first.

        Skills with no course are recorded in ``pending_gaps`` and stepped over.
        """
        if skill_id in self.known or skill_id in self.nodes or skill_id in visiting:
            return []
        course = self._pick_course(skill_id)
        needs = self._needs(skill_id, course)
        chain: list[_Node] = []
        for need, published in needs:
            if need in self.known or need in self.nodes:
                continue
            if self._is_assumed(need):
                self.pending_assumed.append(need)
                continue
            if need not in self.by_skill:
                self.pending_gaps.append((need, skill_id, published))
            taken = {n.skill_id for n in chain}
            chain += [
                n for n in self._chain(need, visiting | {skill_id}) if n.skill_id not in taken
            ]
        if course is not None:
            chain.append(_Node(skill_id, course, tuple(needs)))
        return chain

    def _add(self, skill_id: str, cap: int, *, optional: bool = False) -> bool:
        """Add a target with everything it needs, if it all fits."""
        self.pending_gaps, self.pending_assumed = [], []
        chain = self._chain(skill_id)
        if not chain or len(self.order) + len(chain) > cap:
            return False
        if optional and len(chain) > 1:
            # An extra is not worth dragging in foundations of its own.
            return False
        for node in chain:
            node.optional = optional
            self.nodes[node.skill_id] = node
            self.order.append(node.skill_id)
        for need, wanted_by, published in self.pending_gaps:
            self._record_gap(need, wanted_by, published)
        for need in self.pending_assumed:
            self.assumed.setdefault(need, "level")
        return True

    def _record_gap(self, need: str, wanted_by: str, published: bool) -> None:
        if need in self.gaps:
            return
        step = SKILLS[wanted_by].name_fa
        source = (
            f"در صفحه دوره «{step}» به‌عنوان پیش‌نیاز آمده"
            if published
            else f"برای «{step}» لازم است"
        )
        self.gaps[need] = PathGap(
            name_fa=SKILLS[need].name_fa,
            reason_fa=(
                f"{source}، ولی فعلاً دوره فعالی برای آن در کاتالوگ نیست. "
                "پیش از شروع، راه یادگیری آن را با مشاور هماهنگ کنید."
            ),
            kind="prerequisite",
        )

    # -------------------------------------------------------------- 5. pace

    def _cap(self) -> int:
        hours = self.profile.weekly_hours
        if hours is None:
            return _DEFAULT_STEPS
        return next((steps for limit, steps in _STEP_CAPS if hours < limit), _MAX_STEPS)

    def _too_early(self, skill_id: str) -> bool:
        """An advanced target someone new to the field should see later."""
        if SKILLS[skill_id].level != _ADV or skill_id in self.profile.wanted_skills:
            return False
        if self.level == _NONE:
            return True
        return self.level in (None, _BEG) and len(self.order) < 2

    # ------------------------------------------------------------- assembly

    def build(self) -> LearningPathPlan | None:
        cap = self._cap()
        later: list[str] = []
        skipped: list[str] = []
        missing_targets: list[str] = []

        for target in self._targets():
            if target in self.nodes:
                continue
            if self._is_assumed(target):
                self.assumed.setdefault(target, "level")
                skipped.append(target)
                continue
            resolved = self._with_course(target)
            if resolved is None:
                missing_targets.append(target)
                continue
            if self._too_early(resolved) or not self._add(resolved, cap):
                later.append(resolved)

        # Skipping the basics can leave an experienced student with a single
        # step. Offer the closest skipped ones back as an optional review.
        for target in reversed(skipped):
            if len(self.order) >= 2:
                break
            if target in self.by_skill and self._add(target, cap, optional=True):
                self.assumed.pop(target, None)

        room = min(cap, len(self.order) + 2)
        for elective in self.track.electives:
            if elective not in self.known and not self._is_assumed(elective):
                self._add(elective, room, optional=True)

        for target in missing_targets:
            self.gaps.setdefault(
                target,
                PathGap(
                    name_fa=SKILLS[target].name_fa,
                    reason_fa=(
                        "قدم طبیعی این مسیر است، ولی فعلاً دوره فعالی برای آن در کاتالوگ نیست."
                    ),
                    kind="target",
                ),
            )

        if not self.order and not self.gaps:
            return None
        return self._assemble(later)

    def _with_course(self, target: str) -> str | None:
        """The target itself, or a listed stand-in when nobody teaches it."""
        if target in self.by_skill:
            return target
        return next((s for s in self.substitutes.get(target, ()) if s in self.by_skill), None)

    def _phase_of(self, skill_id: str, phases: dict[str, int]) -> int:
        node = self.nodes[skill_id]
        own = 4 if node.optional else {_INT: 2, _ADV: 3}.get(SKILLS[skill_id].level, 1)
        if node.optional and skill_id in self.track.targets:
            own = 1  # A review of the basics belongs at the start.
        return max([own, *(phases[n] for n, _ in node.needs if n in phases)])

    def _assemble(self, later: list[str]) -> LearningPathPlan:
        # `order` is topological by construction; the phase of a step is never
        # below that of its foundations, so a stable sort keeps it topological.
        raw_phase: dict[str, int] = {}
        remaining = list(self.order)
        while remaining:
            for skill_id in remaining:
                if all(n not in remaining for n, _ in self.nodes[skill_id].needs):
                    raw_phase[skill_id] = self._phase_of(skill_id, raw_phase)
                    remaining.remove(skill_id)
                    break
        final = sorted(self.order, key=lambda s: (raw_phase[s], self.order.index(s)))
        numbering = {p: i for i, p in enumerate(sorted(set(raw_phase.values())), start=1)}
        step_of = {skill_id: i for i, skill_id in enumerate(final, start=1)}

        steps = [
            self._step(skill_id, step_of, numbering[raw_phase[skill_id]]) for skill_id in final
        ]
        phases = [
            self._phase(raw, number, [s for s in final if raw_phase[s] == raw])
            for raw, number in numbering.items()
        ]
        assumed = [
            AssumedSkill(SKILLS[s].name_fa, "stated", self._pick_course(s))
            for s in self.profile.known_skills
            if s in SKILLS and (self.interest in SKILL_INTERESTS.get(s, ()) or self._is_needed(s))
        ] + [
            AssumedSkill(SKILLS[s].name_fa, basis, self._pick_course(s))
            for s, basis in self.assumed.items()
            if s not in self.nodes
        ]
        next_courses = [
            c for s in later if s not in self.nodes and (c := self._pick_course(s)) is not None
        ]
        bundles = [
            c for c in self.courses if any_term(match_key(c.title_fa), self.track.bundles)
        ][:1] if len(steps) >= 2 else []

        plan = LearningPathPlan(
            title_fa=f"نقشه‌راه {self.track.title_fa}",
            summary_fa="",
            steps=steps,
            total_hours=None,
            total_cost_toman=None,
            estimated_weeks=None,
            interest=self.interest.value,
            phases=phases,
            gaps=list(self.gaps.values()),
            assumed=assumed,
            next_courses=next_courses[:3],
            bundles=bundles,
        )
        destination = next((s for s in reversed(final) if not self.nodes[s].optional), None)
        plan.target_fa = SKILLS[destination].aim_fa if destination else ""
        plan.progression_fa = _progression(steps)
        _finish(plan, self.profile, self.track.title_fa)
        return plan

    def _is_needed(self, skill_id: str) -> bool:
        return any(skill_id == need for n in self.nodes.values() for need, _ in n.needs)

    def _step(self, skill_id: str, step_of: dict[str, int], phase: int) -> PathStep:
        node, skill = self.nodes[skill_id], SKILLS[skill_id]
        requirements = []
        for need, published in node.needs:
            if need in step_of:
                status = "in_path"
            elif need in self.known:
                status = "known"
            elif need in self.gaps:
                status = "missing"
            else:
                status = "assumed"
            requirements.append(
                Requirement(SKILLS[need].name_fa, status, step_of.get(need), published)
            )
        ceiling = self.profile.budget_ceiling_toman
        price = node.course.effective_price
        return PathStep(
            step_number=step_of[skill_id],
            title_fa=_stage_title(step_of[skill_id]),
            course=node.course,
            rationale_fa=self._rationale(skill_id, node, step_of),
            estimated_hours=node.course.duration_hours,
            is_optional=node.optional,
            phase_number=phase,
            skill_fa=skill.name_fa,
            requirements=requirements,
            alternatives=self._alternatives(skill_id, node.course),
            over_budget=ceiling is not None and price is not None and price > ceiling,
        )

    def _rationale(self, skill_id: str, node: _Node, step_of: dict[str, int]) -> str:
        """Why this course, why here. Every clause is checked, none is filler."""
        skill = SKILLS[skill_id]
        parts: list[str] = []
        used_by = [
            SKILLS[other].name_fa
            for other, n in sorted(self.nodes.items(), key=lambda kv: step_of[kv[0]])
            if any(need == skill_id for need, _ in n.needs)
        ]
        builds_on = [SKILLS[n].name_fa for n, _ in node.needs if n in step_of]

        if skill_id in self.profile.wanted_skills:
            parts.append(f"خودتان در توضیحتان از «{skill.name_fa}» گفته‌اید.")
        if node.optional and skill_id in self.track.targets:
            parts.append(
                "با سطحی که اعلام کرده‌اید احتمالاً لازم ندارید؛ فقط اگر می‌خواهید پایه را مرور "
                "کنید."
            )
        elif node.optional:
            parts.append("پیش‌نیاز مراحل دیگر نیست، ولی کنار این مسیر به کار می‌آید.")
        if builds_on:
            parts.append(f"روی {_join(builds_on)} بنا می‌شود که در مرحله‌های قبلی همین مسیر آمده.")
        if used_by:
            parts.append(f"پایه‌ای است که برای {_join(used_by)} لازم دارید.")
        elif not node.optional and not builds_on:
            parts.append(f"یکی از مهارت‌های اصلی {self.track.title_fa} است.")
        parts.append(f"تمرکز آن: {skill.aim_fa}.")
        if node.course.has_prerequisites is False:
            parts.append("صفحه دوره می‌گوید پیش‌نیازی ندارد.")
        return " ".join(parts)

    def _phase(self, raw: int, number: int, skill_ids: list[str]) -> PathPhase:
        titles = {1: "پی‌ریزی", 2: "مهارت اصلی", 3: "تخصصی‌تر شدن", 4: "مکمل مسیر"}
        aims = [SKILLS[s].aim_fa for s in skill_ids]
        outcomes: list[str] = []
        for skill_id in skill_ids:
            quota = 4 if len(skill_ids) == 1 else 2
            outcomes += published_outcomes(self.nodes[skill_id].course, quota)

        pacing = None
        if len(skill_ids) > 1:
            independent = not any(
                need in skill_ids for s in skill_ids for need, _ in self.nodes[s].needs
            )
            hours = self.profile.weekly_hours
            if not independent:
                pacing = "دوره‌های این مرحله را به همین ترتیب بگذرانید."
            elif hours is not None and hours >= 8:
                pacing = "دوره‌های این مرحله به هم وابسته نیستند و می‌توانید دو تا را هم‌زمان بردارید."
            else:
                pacing = "دوره‌های این مرحله به هم وابسته نیستند؛ با وقت شما یکی‌یکی بهتر است."
        return PathPhase(number, titles[raw], "؛ ".join(aims) + ".", outcomes[:6], pacing)


# ----------------------------------------------------------------- languages

_CEFR_NAMES = {
    "A1": "شروع زبان: معرفی خود و جمله‌های ساده",
    "A2": "گفتگو درباره موضوع‌های آشنای روزمره",
    "B1": "اداره بیشتر موقعیت‌های سفر و کار",
    "B2": "گفتگوی روان‌تر و فهم متن‌های پیچیده‌تر",
    "C1": "استفاده انعطاف‌پذیر از زبان در کار و تحصیل",
    "C2": "تسلط نزدیک به زبان مادری",
}


class _LanguagePlan:
    """Languages follow the CEFR ladder, so the titles already hold the order."""

    def __init__(self, courses: Sequence["Course"], profile: UserProfile) -> None:
        self.courses = courses
        self.profile = profile

    def _ladder(self, language: str) -> list[tuple[str, int, "Course"]]:
        rungs: dict[tuple[str, int], Course] = {}
        for course in self.courses:
            rung = cefr_rung(course.title_fa)
            if rung is None or language not in match_key(course.title_fa):
                continue
            current = rungs.get(rung)
            if current is None or course.id > current.id:
                rungs[rung] = course
        return [(level, part, rungs[(level, part)]) for level, part in sorted(rungs)]

    def build(self) -> LearningPathPlan | None:
        profile = self.profile
        language = profile.languages[0] if profile.languages else "انگلیسی"
        ladder = self._ladder(language)
        title = f"زبان {language}"
        gaps: list[PathGap] = []
        if not ladder:
            gaps.append(
                PathGap(title, "فعلاً دوره فعالی برای این زبان در کاتالوگ نیست.", "target")
            )

        floor = self._floor()
        reachable = [r for r in ladder if r[0] >= floor]
        if ladder and not reachable:
            gaps.append(
                PathGap(
                    f"{title}، سطح {floor} به بالا",
                    "بالاترین دوره فعال کاتالوگ از سطحی که گفته‌اید پایین‌تر است.",
                    "target",
                )
            )

        hours = profile.weekly_hours
        cap = _DEFAULT_STEPS if hours is None else next(
            (steps for limit, steps in _STEP_CAPS if hours < limit), _MAX_STEPS
        )
        steps: list[PathStep] = []
        phases: list[PathPhase] = []

        placement = self._placement(language)
        novice = floor == "A1" and profile.current_level in (None, _NONE)
        if placement is not None and reachable and not novice:
            phases.append(
                PathPhase(1, "تعیین سطح", "پیدا کردن نقطه شروع درست، پیش از خرج کردن برای دوره.")
            )
            steps.append(
                self._make_step(
                    1, 1, placement, "تعیین سطح",
                    "چون از صفر شروع نمی‌کنید، اول سطح دقیقتان مشخص شود تا دوره تکراری یا "
                    "خیلی سخت برندارید. مراحل بعد ممکن است با نتیجه آن جابه‌جا شوند.",
                )
            )

        chosen = reachable[: cap - len(steps)]
        previous: tuple[str, int] | None = None
        for level, part, course in chosen:
            name = f"{level}.{part}" if part else level
            if not phases or phases[-1].title_fa != f"سطح {level}":
                phases.append(
                    PathPhase(len(phases) + 1, f"سطح {level}", _CEFR_NAMES[level] + ".")
                )
            needs: list[Requirement] = []
            if previous:
                before = f"{previous[0]}.{previous[1]}" if previous[1] else previous[0]
                needs.append(Requirement(f"سطح {before}", "in_path", len(steps)))
                hole = self._hole(previous, (level, part))
                if hole:
                    needs.append(Requirement(f"سطح {hole}", "missing"))
                    gaps.append(
                        PathGap(
                            f"{title} {hole}",
                            f"بین {before} و {name} قرار می‌گیرد و فعلاً گروه فعالی ندارد. زمان "
                            "گروه بعدی را از مجتمع بپرسید.",
                            "prerequisite",
                        )
                    )
                why = f"ادامه مستقیم سطح {before} است."
            else:
                why = (
                    "پایین‌ترین سطح فعال این زبان است و از آن شروع می‌کنید."
                    if novice
                    else f"اولین دوره فعال از سطح {floor} به بالاست."
                )
            steps.append(
                self._make_step(len(steps) + 1, phases[-1].number, course, f"سطح {name}", why, needs)
            )
            previous = (level, part)

        if not steps and not gaps:
            return None
        for phase in phases:
            phase.outcomes_fa = list(
                dict.fromkeys(
                    line
                    for s in steps
                    if s.phase_number == phase.number and s.course
                    for line in published_outcomes(s.course, 2)
                )
            )[:4]
            if sum(s.phase_number == phase.number for s in steps) > 1:
                phase.pacing_fa = "هر سطح روی سطح قبلی بنا می‌شود؛ ترتیب را جابه‌جا نکنید."

        plan = LearningPathPlan(
            title_fa=f"نقشه‌راه {title}",
            summary_fa="",
            steps=steps,
            total_hours=None,
            total_cost_toman=None,
            estimated_weeks=None,
            interest=InterestArea.FOREIGN_LANGUAGES.value,
            phases=phases,
            gaps=gaps,
            next_courses=[r[2] for r in reachable[len(chosen) :]][:3],
        )
        if previous:
            plan.target_fa = f"سطح {previous[0]}: {_CEFR_NAMES[previous[0]]}"
        plan.progression_fa = _progression(steps)
        if not profile.languages:
            plan.notes_fa.append(
                "زبان خاصی ننوشته بودید، پس انگلیسی فرض شد. اگر زبان دیگری می‌خواهید، در بخش "
                "توضیح آزاد بنویسید."
            )
        _finish(plan, profile, title)
        return plan

    def _floor(self) -> str:
        if self.profile.language_level:
            return self.profile.language_level
        return {_INT: "A2", _ADV: "B2"}.get(self.profile.current_level, "A1")

    def _placement(self, language: str) -> "Course | None":
        return next(
            (
                c for c in self.courses
                if "تعیین سطح" in (key := match_key(c.title_fa)) and language in key
            ),
            None,
        )

    @staticmethod
    def _hole(before: tuple[str, int], after: tuple[str, int]) -> str | None:
        """The missing rung between two available ones, if the titles show one."""
        if before[0] == after[0]:
            if after[1] - before[1] <= 1:
                return None
            first, last = before[1] + 1, after[1] - 1
            return f"{after[0]}.{first}" + (f" تا {after[0]}.{last}" if last > first else "")
        levels = list(_CEFR_NAMES)
        between = levels[levels.index(before[0]) + 1 : levels.index(after[0])]
        if between:
            return " و ".join(between)
        if after[1] > 1:
            return f"{after[0]}.1" + (f" تا {after[0]}.{after[1] - 1}" if after[1] > 2 else "")
        return None

    def _make_step(
        self,
        number: int,
        phase: int,
        course: "Course",
        skill_fa: str,
        rationale: str,
        requirements: list[Requirement] | None = None,
    ) -> PathStep:
        ceiling = self.profile.budget_ceiling_toman
        price = course.effective_price
        return PathStep(
            step_number=number,
            title_fa=_stage_title(number),
            course=course,
            rationale_fa=rationale,
            estimated_hours=course.duration_hours,
            phase_number=phase,
            skill_fa=skill_fa,
            requirements=requirements or [],
            over_budget=ceiling is not None and price is not None and price > ceiling,
        )


# -------------------------------------------------------------------- shared


def _progression(steps: list[PathStep]) -> str:
    linked = sum(any(r.status == "in_path" for r in s.requirements) for s in steps)
    if len(steps) < 2:
        return ""
    if linked:
        return (
            "ترتیب بر اساس وابستگی مهارت‌هاست: هر دوره بعد از چیزی می‌آید که به آن نیاز دارد، "
            "و دوره‌های ساده‌تر جلوترند."
        )
    return "دوره‌های این مسیر به هم وابسته نیستند و ترتیب پیشنهادی از ساده به تخصصی است."


def _finish(plan: LearningPathPlan, profile: UserProfile, subject: str) -> None:
    """Totals, pace and notes. Says what is unknown instead of estimating it."""
    core = [s for s in plan.steps if not s.is_optional and s.course]
    plan.start_level_fa = (
        DIFFICULTY_LABELS_FA[profile.current_level] if profile.current_level else None
    )

    prices = [s.course.effective_price for s in core]
    if core and all(p is not None for p in prices):
        plan.total_cost_toman = sum(prices, Decimal(0))

    known_hours = [s.estimated_hours for s in core if s.estimated_hours]
    plan.hours_known_steps = len(known_hours)
    weekly = profile.weekly_hours
    if core and len(known_hours) == len(core):
        plan.total_hours = float(sum(known_hours))
        if weekly:
            plan.estimated_weeks = round(plan.total_hours / weekly, 1)

    plan.weekly_plan_fa = _weekly_plan(plan, profile, len(core))

    over = [s for s in plan.steps if s.over_budget]
    if over:
        plan.notes_fa.append(
            f"{_count(len(over))} دوره این مسیر از بودجه هر دوره‌ای که گفته‌اید گران‌تر است. "
            "حذفش نکردیم چون مسیر بدون آن ناقص می‌ماند؛ شرایط پرداخت را از مجتمع بپرسید."
        )
    ceiling = profile.budget_ceiling_toman
    if (
        profile.budget_is_total and ceiling is not None
        and plan.total_cost_toman is not None and plan.total_cost_toman > ceiling
    ):
        plan.notes_fa.append(
            "جمع شهریه این مسیر از کل بودجه‌ای که نوشته‌اید بیشتر است. از مرحله اول شروع کنید و "
            "بقیه را بعداً بردارید."
        )
    if plan.bundles:
        plan.notes_fa.append(
            f"«{course_family_key(plan.bundles[0].title_fa)}» چند مرحله این مسیر را یک‌جا دارد. "
            "پیش از ثبت‌نام جداگانه، قیمت و سرفصلش را با این نقشه مقایسه کنید."
        )

    if not plan.steps:
        plan.summary_fa = (
            f"برای {subject} فعلاً دوره فعالی که بشود با آن نقشه‌راه ساخت پیدا نشد. "
            "به‌جای پیشنهاد دوره نامرتبط، همین را اعلام می‌کنیم."
        )
        return
    goal = f" با هدف {GOAL_LABELS_FA[profile.goal]}" if profile.goal else ""
    if profile.current_level not in (None, _NONE):
        start = f"از سطح {plan.start_level_fa}"
    elif any(a.basis == "stated" for a in plan.assumed):
        start = "با کنار گذاشتن چیزهایی که بلدید"
    else:
        start = "از پایه"
    plan.summary_fa = (
        f"مسیر {subject}{goal}، {start} در {_count(len(plan.phases))} فاز و "
        f"{_count(len(plan.steps))} مرحله."
    )


def _number(value: float) -> str:
    return to_persian_digits(f"{value:g}").replace(".", "٫")


def _weekly_plan(plan: LearningPathPlan, profile: UserProfile, core: int) -> str:
    weekly = profile.weekly_hours
    if not core:
        return ""
    if weekly is None:
        return "زمان هفتگی‌تان را نگفته‌اید؛ اگر اضافه کنید تعداد مراحل با وقت شما تنظیم می‌شود."
    # Echo the answer as given: a ticked band is not an exact figure.
    hours = (
        f"حدود {_number(weekly)} ساعت"
        if profile.weekly_hours_exact is not None or profile.weekly_time is None
        else WEEKLY_TIME_LABELS_FA[profile.weekly_time]
    )
    if plan.estimated_weeks is not None:
        return (
            f"جمع ساعت اعلام‌شده دوره‌ها {_number(plan.total_hours)} ساعت است؛ با {hours} در هفته "
            f"تقریباً {_number(plan.estimated_weeks)} هفته، بدون احتساب تمرین و فاصله بین گروه‌ها."
        )
    pace = "در هر زمان فقط یک دوره بردارید" if weekly < 8 else "حداکثر دو دوره هم‌زمان بردارید"
    known = plan.hours_known_steps
    coverage = (
        f"مدت {_count(known)} دوره از {_count(core)} دوره منتشر شده"
        if known
        else "مجتمع مدت این دوره‌ها را منتشر نکرده"
    )
    return (
        f"با {hours} در هفته، {pace} و بخشی از وقت را برای تمرین نگه دارید. "
        f"{coverage}، پس زمان کل را تخمین نمی‌زنیم."
    )


def _stage_title(number: int) -> str:
    names = ("اول", "دوم", "سوم", "چهارم", "پنجم", "ششم", "هفتم", "هشتم")
    return f"مرحله {names[number - 1] if number <= len(names) else to_persian_digits(str(number))}"


def _count(number: int) -> str:
    names = ("صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت")
    return names[number] if number < len(names) else to_persian_digits(str(number))


def _join(names: Sequence[str]) -> str:
    quoted = [f"«{normalize(n)}»" for n in names]
    return quoted[0] if len(quoted) == 1 else "، ".join(quoted[:-1]) + " و " + quoted[-1]


def mark_shared_steps(plans: Sequence[LearningPathPlan]) -> None:
    """Note courses that appear in more than one roadmap of the same run.

    Python serves programming and AI alike. Without the note, two roadmaps side
    by side look like an instruction to take it twice.
    """
    first_seen: dict[str, str] = {}
    for plan in plans:
        for step in plan.steps:
            if step.course is None:
                continue
            family = course_family_key(step.course.title_fa)
            if family in first_seen:
                step.shared_with_fa = first_seen[family]
            else:
                first_seen[family] = plan.title_fa


__all__ = [
    "DISCLAIMER_FA",
    "AssumedSkill",
    "LearningPathBuilder",
    "LearningPathPlan",
    "PathGap",
    "PathPhase",
    "PathStep",
    "Requirement",
    "mark_shared_steps",
]
