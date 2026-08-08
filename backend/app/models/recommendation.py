"""Recommendation, learning-path and feedback models.

Every recommendation run is persisted in full — the inputs, the per-signal score
breakdown, the engine version and the weights in force at the time. This is what
makes the system auditable: when a student asks why they were shown a course
six months ago, the answer is reconstructible, and when weights are retuned the
effect on outcomes is measurable against real history.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IntPKMixin, TimestampMixin, pg_enum
from app.domain.enums import FeedbackKind


class RecommendationRun(Base, TimestampMixin):
    """One execution of the recommendation engine for one session."""

    __tablename__ = "recommendation_runs"
    __table_args__ = (
        Index("ix_recommendation_runs_session", "session_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("user_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )

    # Frozen copy of the derived user profile that produced these results, so a
    # run stays explainable after the user edits their answers.
    profile_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    # Weights actually applied, copied from settings at run time.
    weights_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    engine_version: Mapped[str] = mapped_column(String(32), nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(200))

    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    returned_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Number of courses removed by hard rule filters; a high value signals an
    # over-constrained profile and is surfaced in AI Insights.
    filtered_out_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # True when hard filters eliminated everything and constraints were relaxed
    # to avoid showing an empty result page.
    used_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    items: Mapped[list["RecommendationItem"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="RecommendationItem.rank",
        lazy="selectin",
    )
    learning_path: Mapped["LearningPath | None"] = relationship(
        back_populates="run", cascade="all, delete-orphan", uselist=False
    )


class RecommendationItem(Base, IntPKMixin, TimestampMixin):
    """A single recommended course within a run, with its full score breakdown."""

    __tablename__ = "recommendation_items"
    __table_args__ = (
        UniqueConstraint("run_id", "course_id", name="uq_recommendation_items_run_id_course_id"),
        CheckConstraint("score >= 0 AND score <= 1", name="score_in_unit_range"),
        CheckConstraint("rank >= 1", name="rank_positive"),
        Index("ix_recommendation_items_course", "course_id", "created_at"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("recommendation_runs.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    rank: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Blended confidence in 0..1; the UI renders this as a match percentage.
    score: Mapped[float] = mapped_column(Float, nullable=False)
    semantic_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0")
    content_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0")
    rule_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0")
    popularity_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0")
    # Structured, machine-readable justifications. Each entry is
    # {"code": "budget_fit", "polarity": "positive", "weight": 0.3, "detail": {...}}
    # The Persian sentence shown to the user is rendered from `code` in the
    # frontend dictionary, keeping stored data language-neutral.
    reason_codes: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default="[]")
    # Optional prose explanation, produced locally by default.
    explanation_fa: Mapped[str | None] = mapped_column(Text)
    explanation_source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="local"
    )

    # Engagement, recorded via the events endpoint.
    was_viewed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    was_clicked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    clicked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped["RecommendationRun"] = relationship(back_populates="items")
    course: Mapped["Course"] = relationship(lazy="selectin")  # noqa: F821


class LearningPath(Base, IntPKMixin, TimestampMixin):
    """An ordered roadmap of courses generated alongside a recommendation run."""

    __tablename__ = "learning_paths"

    run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    title_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    summary_fa: Mapped[str | None] = mapped_column(Text)
    total_hours: Mapped[float | None] = mapped_column(Float)
    total_cost_toman: Mapped[float | None] = mapped_column(Float)
    # Projected calendar duration given the user's declared weekly availability.
    estimated_weeks: Mapped[float | None] = mapped_column(Float)

    run: Mapped["RecommendationRun"] = relationship(back_populates="learning_path")
    steps: Mapped[list["LearningPathStep"]] = relationship(
        back_populates="path",
        cascade="all, delete-orphan",
        order_by="LearningPathStep.step_number",
        lazy="selectin",
    )


class LearningPathStep(Base, IntPKMixin, TimestampMixin):
    """One stage of a learning path (مرحله اول, مرحله دوم, ...)."""

    __tablename__ = "learning_path_steps"
    __table_args__ = (
        UniqueConstraint("path_id", "step_number", name="uq_path_steps_path_id_step_number"),
        CheckConstraint("step_number >= 1", name="step_number_positive"),
    )

    path_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("learning_paths.id", ondelete="CASCADE"), nullable=False
    )
    step_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Nullable: a stage may describe a competency the institute does not yet
    # offer a course for, which is itself a useful signal for the institute.
    course_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="SET NULL")
    )
    title_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    rationale_fa: Mapped[str | None] = mapped_column(Text)
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    estimated_hours: Mapped[float | None] = mapped_column(Float)

    path: Mapped["LearningPath"] = relationship(back_populates="steps")
    course: Mapped["Course | None"] = relationship(lazy="selectin")  # noqa: F821


class Feedback(Base, IntPKMixin, TimestampMixin):
    """User feedback on a recommendation.

    This is the platform's only ground-truth signal, and drives both the
    popularity component of ranking and the success-rate metric in AI Insights.
    """

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint(
            "rating IS NULL OR (rating >= 1 AND rating <= 5)", name="rating_in_range"
        ),
        Index("ix_feedback_course_kind", "course_id", "kind"),
    )

    session_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("user_sessions.id", ondelete="SET NULL")
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("recommendation_runs.id", ondelete="SET NULL")
    )
    course_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="SET NULL")
    )
    kind: Mapped[FeedbackKind] = mapped_column(
        pg_enum(FeedbackKind, "feedback_kind"), nullable=False
    )
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(Text)
    # Staff moderation workflow for the admin "User Feedback" screen.
    is_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    reviewed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    admin_note: Mapped[str | None] = mapped_column(Text)
