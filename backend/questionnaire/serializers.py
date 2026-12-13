"""Wizard wire contracts.

Ported from the previous FastAPI build's `app/api/v1/schemas.py`
(questionnaire section).
"""

from __future__ import annotations

from rest_framework import serializers

from engine.nlp.freetext import MAX_LENGTH, clean_free_text


class QuestionOptionSerializer(serializers.Serializer):
    value = serializers.CharField()
    label_fa = serializers.CharField()
    description_fa = serializers.CharField(allow_null=True, required=False)
    icon = serializers.CharField(allow_null=True, required=False)


class QuestionSerializer(serializers.Serializer):
    key = serializers.CharField()
    type = serializers.CharField()
    text_fa = serializers.CharField()
    helper_text_fa = serializers.CharField(allow_null=True, required=False)
    icon = serializers.CharField(allow_null=True, required=False)
    display_order = serializers.IntegerField()
    is_required = serializers.BooleanField()
    min_selections = serializers.IntegerField()
    max_selections = serializers.IntegerField(allow_null=True, required=False)
    # Branching predicate; empty means always shown.
    visible_when = serializers.JSONField()
    options = QuestionOptionSerializer(many=True)


class QuestionnaireSerializer(serializers.Serializer):
    """The full wizard definition, fetched once by the client."""

    questions = QuestionSerializer(many=True)
    # Total steps, so the client can render progress before loading them all.
    total_steps = serializers.IntegerField()


class AnswerInSerializer(serializers.Serializer):
    question_key = serializers.CharField(min_length=1, max_length=64)
    # Always a list, even for single-choice, so the client has one shape.
    selected_values = serializers.ListField(
        child=serializers.CharField(max_length=64), default=list, max_length=20
    )
    free_text = serializers.CharField(
        max_length=MAX_LENGTH,
        allow_null=True,
        allow_blank=True,
        required=False,
        error_messages={"max_length": "متن نباید بیشتر از {max_length} نویسه باشد."},
    )
    time_spent_ms = serializers.IntegerField(min_value=0, max_value=3_600_000, required=False, allow_null=True)

    def validate_free_text(self, value: str | None) -> str | None:
        # Cleaned before storage, so markup and contact details never land in
        # the database at all.
        return clean_free_text(value) or None


class AnswersSubmitSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    answers = AnswerInSerializer(many=True, min_length=1, max_length=40)


class SessionStateSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    # Echoed back so a resumed session can restore prior answers.
    answers = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))
    # Kept apart from `answers` so existing clients see an unchanged shape.
    free_text = serializers.DictField(child=serializers.CharField(), default=dict)
    furthest_step = serializers.IntegerField(default=0)
