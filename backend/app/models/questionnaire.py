"""Questionnaire schema.

The wizard is **data-driven**: questions and options are rows, not code. Adding
a new question is an INSERT plus (optionally) a scoring rule, satisfying the
requirement that the questionnaire be extensible later without touching the
frontend or redeploying the API.

Persian text lives in these rows because it is *content*, authored and edited by
institute staff through the admin dashboard — not source code. Column names,
keys and enum values remain English.
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IntPKMixin, TimestampMixin, pg_enum
from app.domain.enums import QuestionType


class Question(Base, IntPKMixin, TimestampMixin):
    """One step of the recommendation wizard."""

    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("key", name="uq_questions_key"),
        CheckConstraint("min_selections >= 0", name="min_selections_non_negative"),
        CheckConstraint(
            "max_selections IS NULL OR max_selections >= min_selections",
            name="selection_bounds_ordered",
        ),
        Index("ix_questions_active_order", "is_active", "display_order"),
    )

    # Stable machine key referenced by scoring rules and analytics, e.g. "goal".
    # Never renamed, so historical answers stay interpretable.
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    type: Mapped[QuestionType] = mapped_column(
        pg_enum(QuestionType, "question_type"), nullable=False
    )
    text_fa: Mapped[str] = mapped_column(Text, nullable=False)
    helper_text_fa: Mapped[str | None] = mapped_column(Text)
    icon: Mapped[str | None] = mapped_column(String(64))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    min_selections: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    max_selections: Mapped[int | None] = mapped_column(Integer)
    # Optional predicate for branching, e.g. show only when goal != personal
    # interest: {"question_key": "goal", "operator": "not_in", "values": [...]}.
    # Interpreted by `services/questionnaire.py`; an empty object means always.
    visible_when: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    # Relative influence of this question on the final score (0..1). Weights are
    # normalised at scoring time, so they need not sum to any fixed total.
    weight: Mapped[float] = mapped_column(nullable=False, server_default="1.0")

    options: Mapped[list["QuestionOption"]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="QuestionOption.display_order",
        lazy="selectin",
    )


class QuestionOption(Base, IntPKMixin, TimestampMixin):
    """A selectable answer for a question."""

    __tablename__ = "question_options"
    __table_args__ = (
        UniqueConstraint("question_id", "value", name="uq_question_options_question_id_value"),
        Index("ix_question_options_question_order", "question_id", "display_order"),
    )

    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    # Machine value, matching the relevant enum in `models/enums.py` where one
    # exists (e.g. "find_job" for GoalType).
    value: Mapped[str] = mapped_column(String(64), nullable=False)
    label_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    description_fa: Mapped[str | None] = mapped_column(Text)
    icon: Mapped[str | None] = mapped_column(String(64))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    # Selecting this option nudges these signals. Shape:
    #   {"interests": ["programming"], "difficulty_bias": 1,
    #    "skill_slugs": ["python"], "category_slugs": [...]}
    # Keeping it as JSONB lets staff tune the engine from the admin UI without a
    # migration, while `recommender/scoring.py` validates the shape on read.
    signals: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")

    question: Mapped["Question"] = relationship(back_populates="options")


class QuestionnaireAnswer(Base, IntPKMixin, TimestampMixin):
    """A user's answer to one question within one session.

    Answers are append-only: re-answering a question inserts a new row with an
    incremented ``revision`` rather than mutating history, which keeps the
    drop-off and answer-change analytics honest.
    """

    __tablename__ = "questionnaire_answers"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "question_key", "revision", name="uq_answer_session_question_revision"
        ),
        Index("ix_answers_question_key", "question_key"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("user_sessions.id", ondelete="CASCADE"), nullable=False
    )
    # Denormalised from `questions.key` so that answers remain readable even if
    # a question is later deactivated or deleted.
    question_key: Mapped[str] = mapped_column(String(64), nullable=False)
    question_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("questions.id", ondelete="SET NULL")
    )
    # Always a list, even for single-choice, so downstream code has one shape.
    selected_values: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    free_text: Mapped[str | None] = mapped_column(Text)
    numeric_value: Mapped[float | None] = mapped_column()
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    # Milliseconds spent on the step; feeds the "confusing question" report.
    time_spent_ms: Mapped[int | None] = mapped_column(Integer)

    session: Mapped["UserSession"] = relationship(back_populates="answers")  # noqa: F821
