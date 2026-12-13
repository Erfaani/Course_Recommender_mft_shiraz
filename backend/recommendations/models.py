"""Recommendation, learning-path and feedback models.

Ported from the previous FastAPI build's `app/models/recommendation.py`.
Every recommendation run is persisted in full — the inputs, the per-signal
score breakdown, the engine version and the weights in force at the time.
This is what makes the system auditable: when a student asks why they were
shown a course six months ago, the answer is reconstructible, and when
weights are retuned the effect on outcomes is measurable against real
history.
"""

from __future__ import annotations

from django.db import models

from accounts.models import User, UserSession
from catalog.models import Course
from common.enums import FeedbackKind, InterestArea
from common.models import TimestampedModel, UUIDPKModel


class RecommendationRun(UUIDPKModel, TimestampedModel):
    """One execution of the recommendation engine for one session."""

    session = models.ForeignKey(UserSession, on_delete=models.CASCADE, related_name="runs")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    # Frozen copy of the derived user profile that produced these results, so a
    # run stays explainable after the user edits their answers.
    profile_snapshot = models.JSONField(default=dict, blank=True)
    # Weights actually applied, copied from settings at run time.
    weights_snapshot = models.JSONField(default=dict, blank=True)
    engine_version = models.CharField(max_length=32)
    embedding_model = models.CharField(max_length=200, null=True, blank=True)

    candidate_count = models.IntegerField(default=0)
    returned_count = models.IntegerField(default=0)
    # Number of courses removed by hard rule filters; a high value signals an
    # over-constrained profile and is surfaced in AI Insights.
    filtered_out_count = models.IntegerField(default=0)
    duration_ms = models.IntegerField(null=True, blank=True)
    # True when hard filters eliminated everything and constraints were
    # relaxed to avoid showing an empty result page.
    used_fallback = models.BooleanField(default=False)

    class Meta:
        db_table = "recommendation_runs"
        indexes = [
            models.Index(fields=["session", "created_at"], name="ix_recommendation_runs_session")
        ]


class RecommendationItem(TimestampedModel):
    """A single recommended course within a run, with its full score breakdown."""

    run = models.ForeignKey(RecommendationRun, on_delete=models.CASCADE, related_name="items")
    course = models.ForeignKey(Course, on_delete=models.CASCADE)
    rank = models.SmallIntegerField()
    # Blended confidence in 0..1; the UI renders this as a match percentage.
    score = models.FloatField()
    semantic_score = models.FloatField(default=0.0)
    content_score = models.FloatField(default=0.0)
    rule_score = models.FloatField(default=0.0)
    popularity_score = models.FloatField(default=0.0)
    # Structured, machine-readable justifications. Each entry is
    # {"code": "budget_fit", "polarity": "positive", "weight": 0.3, "detail": {...}}
    # The Persian sentence shown to the user is rendered from `code` in the
    # frontend dictionary, keeping stored data language-neutral.
    reason_codes = models.JSONField(default=list, blank=True)
    # Optional prose explanation, produced locally by default.
    explanation_fa = models.TextField(null=True, blank=True)
    explanation_source = models.CharField(max_length=32, default="local")

    # Engagement, recorded via the events endpoint.
    was_viewed = models.BooleanField(default=False)
    was_clicked = models.BooleanField(default=False)
    clicked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "recommendation_items"
        ordering = ["rank"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "course"], name="uq_recommendation_items_run_id_course_id"
            ),
            models.CheckConstraint(
                check=models.Q(score__gte=0) & models.Q(score__lte=1), name="score_in_unit_range"
            ),
            models.CheckConstraint(check=models.Q(rank__gte=1), name="rank_positive"),
        ]
        indexes = [
            models.Index(fields=["course", "created_at"], name="ix_recommendation_items_course")
        ]


class LearningPath(TimestampedModel):
    """An ordered roadmap of courses generated alongside a recommendation run.

    One run produces one path **per selected interest** (a user who picked
    "هوش مصنوعی", "برنامه‌نویسی" and "هنر" gets three distinct roadmaps), so
    that a single path never threads unrelated subjects together as if one
    followed pedagogically from the other. ``interest`` records which
    interest a path was built for; ``None`` marks the fallback single mixed
    path built when a profile carries no interest signal at all.
    """

    run = models.ForeignKey(
        RecommendationRun, on_delete=models.CASCADE, related_name="learning_paths"
    )
    interest = models.CharField(
        max_length=32, choices=InterestArea.choices, null=True, blank=True
    )
    sort_order = models.SmallIntegerField(default=0)
    title_fa = models.CharField(max_length=255)
    summary_fa = models.TextField(null=True, blank=True)
    total_hours = models.FloatField(null=True, blank=True)
    total_cost_toman = models.FloatField(null=True, blank=True)
    # Projected calendar duration given the user's declared weekly availability.
    estimated_weeks = models.FloatField(null=True, blank=True)
    # Phases, gaps, assumptions and notes of the plan. JSON because it is only
    # ever written and read whole; see `recommendations.services.plan_details`.
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "learning_paths"
        ordering = ["sort_order", "id"]


class LearningPathStep(TimestampedModel):
    """One stage of a learning path (مرحله اول, مرحله دوم, ...)."""

    path = models.ForeignKey(LearningPath, on_delete=models.CASCADE, related_name="steps")
    step_number = models.SmallIntegerField()
    phase_number = models.SmallIntegerField(default=1)
    # Nullable: a stage may describe a competency the institute does not yet
    # offer a course for, which is itself a useful signal for the institute.
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL)
    title_fa = models.CharField(max_length=255)
    rationale_fa = models.TextField(null=True, blank=True)
    is_optional = models.BooleanField(default=False)
    estimated_hours = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "learning_path_steps"
        ordering = ["step_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["path", "step_number"], name="uq_path_steps_path_id_step_number"
            ),
            models.CheckConstraint(check=models.Q(step_number__gte=1), name="step_number_positive"),
        ]


class Feedback(TimestampedModel):
    """User feedback on a recommendation.

    This is the platform's only ground-truth signal, and drives both the
    popularity component of ranking and the success-rate metric in AI Insights.
    """

    session = models.ForeignKey(
        UserSession, null=True, blank=True, on_delete=models.SET_NULL
    )
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    run = models.ForeignKey(
        RecommendationRun, null=True, blank=True, on_delete=models.SET_NULL
    )
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=16, choices=FeedbackKind.choices)
    rating = models.SmallIntegerField(null=True, blank=True)
    comment = models.TextField(null=True, blank=True)
    # Staff moderation workflow for the admin "User Feedback" screen.
    is_reviewed = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    admin_note = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "feedback"
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(rating__isnull=True)
                    | (models.Q(rating__gte=1) & models.Q(rating__lte=5))
                ),
                name="rating_in_range",
            )
        ]
        indexes = [models.Index(fields=["course", "kind"], name="ix_feedback_course_kind")]
