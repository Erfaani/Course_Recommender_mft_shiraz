"""Questionnaire and recommendation endpoints.

Anonymous-first: none of these require an account. A visitor gets a session id,
answers questions, and receives recommendations. If they later register, the
session is claimed and their history is preserved.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUserOptional, DbSession, SessionDep
from app.api.v1.labels import label
from app.api.v1.schemas import (
    AnswersSubmitIn,
    CourseCardOut,
    EventIn,
    FeedbackIn,
    LearningPathOut,
    LearningPathStepOut,
    QuestionnaireOut,
    QuestionOut,
    RecommendationItemOut,
    RecommendationOut,
    RecommendationRequestIn,
    SessionStartOut,
)
from app.api.v1.serializers import course_to_card
from app.domain.enums import FeedbackKind
from app.models.course import Course
from app.models.questionnaire import Question, QuestionnaireAnswer
from app.models.recommendation import Feedback
from app.models.sync import CourseViewEvent
from app.services.recommendation_service import RecommendationService

router = APIRouter(tags=["wizard"])


@router.get("/questionnaire", response_model=QuestionnaireOut)
async def get_questionnaire(db: DbSession) -> QuestionnaireOut:
    """Return the active questionnaire definition.

    Served from the database rather than hardcoded, so staff can add or reword
    questions without a deploy.
    """
    questions = list(
        (
            await db.scalars(
                select(Question)
                .where(Question.is_active.is_(True))
                .order_by(Question.display_order)
                .options(selectinload(Question.options))
            )
        ).all()
    )
    payload = [
        QuestionOut.model_validate(
            {
                **{
                    field: getattr(question, field)
                    for field in (
                        "key", "type", "text_fa", "helper_text_fa", "icon",
                        "display_order", "is_required", "min_selections",
                        "max_selections", "visible_when",
                    )
                },
                "options": [
                    option for option in question.options if option.is_active
                ],
            }
        )
        for question in questions
    ]
    return QuestionnaireOut(questions=payload, total_steps=len(payload))


@router.post("/sessions", response_model=SessionStartOut, status_code=status.HTTP_201_CREATED)
async def start_session(db: DbSession, session: SessionDep) -> SessionStartOut:
    """Start or resume a wizard session.

    Idempotent: sending an existing ``X-Session-Id`` resumes it and returns the
    answers already recorded, which is what makes a half-finished wizard
    resumable across page reloads.
    """
    existing = (
        await db.scalars(
            select(QuestionnaireAnswer)
            .where(QuestionnaireAnswer.session_id == session.id)
            .order_by(
                QuestionnaireAnswer.question_key, QuestionnaireAnswer.revision.desc()
            )
        )
    ).all()

    answers: dict[str, list[str]] = {}
    for row in existing:
        answers.setdefault(row.question_key, list(row.selected_values or []))

    return SessionStartOut(
        session_id=session.id, answers=answers, furthest_step=session.furthest_step
    )


@router.post("/answers", response_model=SessionStartOut)
async def submit_answers(
    payload: AnswersSubmitIn, db: DbSession, session: SessionDep
) -> SessionStartOut:
    """Record answers for a session.

    Answers are append-only: re-answering inserts a new revision rather than
    mutating the old row, so the analytics on answer changes stay honest.
    """
    valid_keys = set(
        (
            await db.scalars(
                select(Question.key).where(Question.is_active.is_(True))
            )
        ).all()
    )

    for answer in payload.answers:
        if answer.question_key not in valid_keys:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"پرسش نامعتبر: {answer.question_key}",
            )

        latest = await db.scalar(
            select(QuestionnaireAnswer.revision)
            .where(
                QuestionnaireAnswer.session_id == session.id,
                QuestionnaireAnswer.question_key == answer.question_key,
            )
            .order_by(QuestionnaireAnswer.revision.desc())
            .limit(1)
        )
        db.add(
            QuestionnaireAnswer(
                session_id=session.id,
                question_key=answer.question_key,
                selected_values=answer.selected_values,
                free_text=answer.free_text,
                revision=(latest or 0) + 1,
                time_spent_ms=answer.time_spent_ms,
            )
        )

    session.furthest_step = max(session.furthest_step, len(payload.answers))
    session.last_activity_at = datetime.now(UTC)
    await db.flush()

    answers = {a.question_key: a.selected_values for a in payload.answers}
    return SessionStartOut(
        session_id=session.id, answers=answers, furthest_step=session.furthest_step
    )


@router.post("/recommendations", response_model=RecommendationOut)
async def create_recommendations(
    payload: RecommendationRequestIn,
    db: DbSession,
    session: SessionDep,
    user: CurrentUserOptional,
) -> RecommendationOut:
    """Generate recommendations for a completed (or partial) questionnaire."""
    if payload.session_id != session.id:
        # Guard against a client sending someone else's session id in the body.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="شناسه نشست مطابقت ندارد."
        )

    service = RecommendationService(db)
    bundle = await service.recommend(
        session,
        top_n=payload.top_n,
        include_learning_path=payload.include_learning_path,
    )

    if not bundle.result.items:
        # An honest empty state beats padding the list with poor matches.
        session.is_completed = True
        session.completed_at = datetime.now(UTC)
        return RecommendationOut(
            run_id=bundle.run.id,
            items=[],
            learning_path=None,
            profile_completeness=bundle.profile.completeness,
            used_fallback=bundle.result.used_fallback,
            filtered_out_count=bundle.result.filtered_out_count,
            total_candidates=bundle.result.candidate_count,
            generated_at=bundle.run.created_at or datetime.now(UTC),
        )

    items: list[RecommendationItemOut] = []
    for rank, scored in enumerate(bundle.result.items, start=1):
        reasons = RecommendationService.render_reasons(
            [reason.to_dict() for reason in scored.reasons]
        )
        bullets = bundle.explanations.get(scored.course.id, [])
        items.append(
            RecommendationItemOut(
                rank=rank,
                match_percent=scored.match_percent,
                course=course_to_card(scored.course),
                reasons=reasons,
                explanation_fa="\n".join(bullets) if bullets else None,
                signals={
                    "semantic": round(scored.semantic_score, 3),
                    "content": round(scored.content_score, 3),
                    "rule": round(scored.rule_score, 3),
                    "popularity": round(scored.popularity_score, 3),
                },
                other_cohorts=[
                    course_to_card(alt)
                    for alt in bundle.result.alternates.get(scored.course.id, [])[:3]
                ],
            )
        )

    path_out = None
    if bundle.plan is not None:
        path_out = LearningPathOut(
            title_fa=bundle.plan.title_fa,
            summary_fa=bundle.plan.summary_fa,
            total_hours=bundle.plan.total_hours,
            total_cost_toman=(
                int(bundle.plan.total_cost_toman)
                if bundle.plan.total_cost_toman is not None
                else None
            ),
            estimated_weeks=bundle.plan.estimated_weeks,
            steps=[
                LearningPathStepOut(
                    step_number=step.step_number,
                    title_fa=step.title_fa,
                    rationale_fa=step.rationale_fa,
                    estimated_hours=step.estimated_hours,
                    is_optional=step.is_optional,
                    course=course_to_card(step.course) if step.course else None,
                )
                for step in bundle.plan.steps
            ],
        )

    session.is_completed = True
    session.completed_at = datetime.now(UTC)

    return RecommendationOut(
        run_id=bundle.run.id,
        items=items,
        learning_path=path_out,
        profile_completeness=bundle.profile.completeness,
        used_fallback=bundle.result.used_fallback,
        filtered_out_count=bundle.result.filtered_out_count,
        total_candidates=bundle.result.candidate_count,
        generated_at=bundle.run.created_at or datetime.now(UTC),
    )


@router.post("/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def submit_feedback(
    payload: FeedbackIn, db: DbSession, session: SessionDep, user: CurrentUserOptional
) -> None:
    """Record feedback on a recommendation.

    This is the platform's only ground-truth signal, so it also updates the
    course's denormalised counters that feed the popularity component.
    """
    db.add(
        Feedback(
            session_id=session.id,
            user_id=user.id if user else None,
            run_id=payload.run_id,
            course_id=payload.course_id,
            kind=payload.kind,
            rating=payload.rating,
            comment=payload.comment,
        )
    )

    if payload.course_id:
        course = await db.get(Course, payload.course_id)
        if course is not None:
            if payload.kind in (FeedbackKind.RELEVANT, FeedbackKind.ENROLLED):
                course.positive_feedback_count += 1
            elif payload.kind is FeedbackKind.NOT_RELEVANT:
                course.negative_feedback_count += 1
    await db.flush()


@router.post("/events", status_code=status.HTTP_204_NO_CONTENT)
async def track_event(payload: EventIn, db: DbSession, session: SessionDep) -> None:
    """Record a lightweight engagement event for analytics."""
    db.add(
        CourseViewEvent(
            course_id=payload.course_id,
            session_id=str(session.id),
            event_type=payload.event_type[:32],
            occurred_at=datetime.now(UTC),
            context=payload.context,
        )
    )
    if payload.course_id and payload.event_type in ("outbound_click", "detail_view"):
        course = await db.get(Course, payload.course_id)
        if course is not None:
            if payload.event_type == "outbound_click":
                course.click_count += 1
            else:
                course.view_count += 1
    await db.flush()
