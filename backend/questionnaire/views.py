"""Questionnaire endpoints: definition, session start, answer submission.

Ported from the previous FastAPI build's `app/api/v1/routers/wizard.py`
(the non-recommendation parts — recommendation generation lives in
`recommendations/views.py` since it depends on the recommendation engine).
Anonymous-first: none of these require an account.
"""

from __future__ import annotations

from datetime import datetime, timezone

from django.db import transaction
from django.db.models import Max
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from common.enums import QuestionType
from common.session import resolve_session
from questionnaire.models import Question, QuestionnaireAnswer
from questionnaire.serializers import (
    AnswersSubmitSerializer,
    QuestionnaireSerializer,
    SessionStateSerializer,
)


def latest_answers(session_id) -> tuple[dict[str, list[str]], dict[str, str]]:
    """The newest revision of every answer, as ``(selected values, free text)``."""
    rows = (
        QuestionnaireAnswer.objects.filter(session_id=session_id)
        .order_by("question_key", "-revision")
        .distinct("question_key")
    )
    selected: dict[str, list[str]] = {}
    free_text: dict[str, str] = {}
    for row in rows:
        selected[row.question_key] = list(row.selected_values or [])
        if row.free_text:
            free_text[row.question_key] = row.free_text
    return selected, free_text


class QuestionnaireView(APIView):
    """Return the active questionnaire definition.

    Served from the database rather than hardcoded, so staff can add or
    reword questions without a deploy.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        questions = (
            Question.objects.filter(is_active=True)
            .order_by("display_order")
            .prefetch_related("options")
        )
        payload = [
            {
                "key": q.key,
                "type": q.type,
                "text_fa": q.text_fa,
                "helper_text_fa": q.helper_text_fa,
                "icon": q.icon,
                "display_order": q.display_order,
                "is_required": q.is_required,
                "min_selections": q.min_selections,
                "max_selections": q.max_selections,
                "visible_when": q.visible_when,
                "options": [o for o in q.options.all() if o.is_active],
            }
            for q in questions
        ]
        data = QuestionnaireSerializer({"questions": payload, "total_steps": len(payload)}).data
        return Response(data)


class SessionStartView(APIView):
    """Start or resume a wizard session.

    Idempotent: sending an existing `X-Session-Id` resumes it and returns the
    answers already recorded, which is what makes a half-finished wizard
    resumable across page reloads.
    """

    permission_classes = [AllowAny]
    throttle_scope = "write"

    def post(self, request):
        session = resolve_session(request)

        answers, free_text = latest_answers(session.id)
        data = SessionStateSerializer(
            {
                "session_id": session.id,
                "answers": answers,
                "free_text": free_text,
                "furthest_step": session.furthest_step,
            }
        ).data
        return Response(data, status=201)


class AnswersView(APIView):
    """Record answers for a session.

    Answers are append-only: re-answering inserts a new revision rather than
    mutating the old row, so the analytics on answer changes stay honest.
    """

    permission_classes = [AllowAny]
    throttle_scope = "write"

    @transaction.atomic
    def post(self, request):
        session = resolve_session(request)

        payload = AnswersSubmitSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        answers_in = payload.validated_data["answers"]

        questions = {
            q.key: q
            for q in Question.objects.filter(is_active=True).prefetch_related("options")
        }
        revisions = dict(
            QuestionnaireAnswer.objects.filter(session=session)
            .values_list("question_key")
            .annotate(Max("revision"))
        )

        rows: dict[str, QuestionnaireAnswer] = {}
        for answer in answers_in:
            key = answer["question_key"]
            question = questions.get(key)
            if question is None:
                raise ValidationError(f"پرسش نامعتبر: {key}")
            selected = list(dict.fromkeys(answer.get("selected_values", [])))
            self._check_selection(question, selected)
            rows[key] = QuestionnaireAnswer(
                session=session,
                question_key=key,
                question=question,
                selected_values=selected,
                # Only a free-text question may store prose.
                free_text=(
                    answer.get("free_text") if question.type == QuestionType.FREE_TEXT else None
                ),
                revision=revisions.get(key, 0) + 1,
                time_spent_ms=answer.get("time_spent_ms"),
            )
        QuestionnaireAnswer.objects.bulk_create(rows.values())

        session.furthest_step = max(session.furthest_step, len(answers_in))
        session.last_activity_at = datetime.now(timezone.utc)
        session.save(update_fields=["furthest_step", "last_activity_at"])

        data = SessionStateSerializer(
            {
                "session_id": session.id,
                "answers": {key: row.selected_values for key, row in rows.items()},
                "free_text": {key: row.free_text for key, row in rows.items() if row.free_text},
                "furthest_step": session.furthest_step,
            }
        ).data
        return Response(data)

    @staticmethod
    def _check_selection(question: Question, selected: list[str]) -> None:
        """Reject values the question never offered.

        Anything stored here reaches the analytics and the profile, so a typo or
        a crafted request must stop at the door.
        """
        allowed = {o.value for o in question.options.all() if o.is_active}
        unknown = [value for value in selected if value not in allowed]
        if unknown:
            raise ValidationError(f"گزینه نامعتبر برای پرسش {question.key}")
        if question.max_selections is not None and len(selected) > question.max_selections:
            raise ValidationError(
                f"برای پرسش {question.key} حداکثر {question.max_selections} گزینه مجاز است."
            )
