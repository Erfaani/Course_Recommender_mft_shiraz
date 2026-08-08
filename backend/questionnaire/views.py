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

from common.session import resolve_session
from questionnaire.models import Question, QuestionnaireAnswer
from questionnaire.serializers import (
    AnswersSubmitSerializer,
    QuestionnaireSerializer,
    SessionStateSerializer,
)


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

    def post(self, request):
        session = resolve_session(request)

        existing = QuestionnaireAnswer.objects.filter(session=session).order_by(
            "question_key", "-revision"
        )
        answers: dict[str, list[str]] = {}
        for row in existing:
            answers.setdefault(row.question_key, list(row.selected_values or []))

        data = SessionStateSerializer(
            {
                "session_id": session.id,
                "answers": answers,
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

    @transaction.atomic
    def post(self, request):
        session = resolve_session(request)

        payload = AnswersSubmitSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        answers_in = payload.validated_data["answers"]

        valid_keys = set(Question.objects.filter(is_active=True).values_list("key", flat=True))

        for answer in answers_in:
            if answer["question_key"] not in valid_keys:
                raise ValidationError(f"پرسش نامعتبر: {answer['question_key']}")

            latest_revision = (
                QuestionnaireAnswer.objects.filter(
                    session=session, question_key=answer["question_key"]
                ).aggregate(Max("revision"))["revision__max"]
                or 0
            )
            QuestionnaireAnswer.objects.create(
                session=session,
                question_key=answer["question_key"],
                selected_values=answer.get("selected_values", []),
                free_text=answer.get("free_text"),
                revision=latest_revision + 1,
                time_spent_ms=answer.get("time_spent_ms"),
            )

        session.furthest_step = max(session.furthest_step, len(answers_in))
        session.last_activity_at = datetime.now(timezone.utc)
        session.save(update_fields=["furthest_step", "last_activity_at"])

        answers_out = {a["question_key"]: a.get("selected_values", []) for a in answers_in}
        data = SessionStateSerializer(
            {
                "session_id": session.id,
                "answers": answers_out,
                "furthest_step": session.furthest_step,
            }
        ).data
        return Response(data)
