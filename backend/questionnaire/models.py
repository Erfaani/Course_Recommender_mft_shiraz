"""Questionnaire schema.

Ported from the previous FastAPI build's `app/models/questionnaire.py`. The
wizard is **data-driven**: questions and options are rows, not code. Adding a
new question is an INSERT plus (optionally) a scoring rule — the frontend
wizard (`frontend/src/components/wizard/wizard.tsx`) renders whatever it is
given and needs no deploy to pick up a new or reworded step.

Persian text lives in these rows because it is *content*, authored and edited
by institute staff — not source code. Column names, keys and enum values
remain English.
"""

from __future__ import annotations

from django.db import models

from accounts.models import UserSession
from common.enums import QuestionType
from common.models import TimestampedModel


class Question(TimestampedModel):
    """One step of the recommendation wizard."""

    # Stable machine key referenced by scoring rules and analytics, e.g. "goal".
    # Never renamed, so historical answers stay interpretable.
    key = models.CharField(max_length=64, unique=True)
    type = models.CharField(max_length=16, choices=QuestionType.choices)
    text_fa = models.TextField()
    helper_text_fa = models.TextField(null=True, blank=True)
    icon = models.CharField(max_length=64, null=True, blank=True)
    display_order = models.IntegerField(default=0)
    is_required = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    min_selections = models.IntegerField(default=1)
    max_selections = models.IntegerField(null=True, blank=True)
    # Optional predicate for branching, e.g. show only when goal != personal
    # interest: {"question_key": "goal", "operator": "not_in", "values": [...]}.
    # An empty object means always visible.
    visible_when = models.JSONField(default=dict, blank=True)
    # Relative influence of this question on the final score (0..1). Weights
    # are normalised at scoring time, so they need not sum to any fixed total.
    weight = models.FloatField(default=1.0)

    class Meta:
        db_table = "questions"
        indexes = [
            models.Index(fields=["is_active", "display_order"], name="ix_questions_active_order")
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(min_selections__gte=0), name="min_selections_non_negative"
            ),
            models.CheckConstraint(
                check=(
                    models.Q(max_selections__isnull=True)
                    | models.Q(max_selections__gte=models.F("min_selections"))
                ),
                name="selection_bounds_ordered",
            ),
        ]
        ordering = ["display_order"]

    def __str__(self) -> str:  # pragma: no cover
        return self.key


class QuestionOption(TimestampedModel):
    """A selectable answer for a question."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options")
    # Machine value, matching the relevant enum in `common/enums.py` where one
    # exists (e.g. "find_job" for GoalType).
    value = models.CharField(max_length=64)
    label_fa = models.CharField(max_length=255)
    description_fa = models.TextField(null=True, blank=True)
    icon = models.CharField(max_length=64, null=True, blank=True)
    display_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # Selecting this option nudges these signals. Shape:
    #   {"interests": ["programming"], "difficulty_bias": 1,
    #    "skill_slugs": ["python"], "category_slugs": [...]}
    # Kept as JSON so staff can tune the engine from the admin UI without a
    # migration, while `engine/recommender` validates the shape on read.
    signals = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "question_options"
        constraints = [
            models.UniqueConstraint(
                fields=["question", "value"], name="uq_question_options_question_id_value"
            )
        ]
        indexes = [
            models.Index(
                fields=["question", "display_order"], name="ix_qopt_question_order"
            )
        ]
        ordering = ["display_order"]

    def __str__(self) -> str:  # pragma: no cover
        return f"{self.question.key}:{self.value}"


class QuestionnaireAnswer(TimestampedModel):
    """A user's answer to one question within one session.

    Answers are append-only: re-answering a question inserts a new row with an
    incremented ``revision`` rather than mutating history, which keeps the
    drop-off and answer-change analytics honest.
    """

    session = models.ForeignKey(UserSession, on_delete=models.CASCADE, related_name="answers")
    # Denormalised from `question.key` so answers remain readable even if a
    # question is later deactivated or deleted.
    question_key = models.CharField(max_length=64, db_index=True)
    question = models.ForeignKey(
        Question, null=True, blank=True, on_delete=models.SET_NULL
    )
    # Always a list, even for single-choice, so downstream code has one shape.
    selected_values = models.JSONField(default=list, blank=True)
    free_text = models.TextField(null=True, blank=True)
    numeric_value = models.FloatField(null=True, blank=True)
    revision = models.IntegerField(default=1)
    # Milliseconds spent on the step; feeds the "confusing question" report.
    time_spent_ms = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "questionnaire_answers"
        constraints = [
            models.UniqueConstraint(
                fields=["session", "question_key", "revision"],
                name="uq_answer_session_question_revision",
            )
        ]
