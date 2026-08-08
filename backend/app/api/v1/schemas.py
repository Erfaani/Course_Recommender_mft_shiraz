"""API request/response schemas.

Kept separate from the ORM models on purpose: the wire format is a contract with
the frontend and must be able to evolve independently of the database. Prices are
serialised as integers (Toman has no subunit) and every optional course field is
explicitly nullable — the client must render "unknown" rather than a zero.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.domain.enums import (
    CourseFormat,
    CourseStatus,
    DeliveryMode,
    DifficultyLevel,
    FeedbackKind,
    QuestionType,
    UserRole,
)

T = TypeVar("T")


class APIModel(BaseModel):
    """Base schema with ORM attribute reading enabled."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class Page(APIModel, Generic[T]):
    """Cursor-free paginated envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.page_size))


# ------------------------------------------------------------- questionnaire


class QuestionOptionOut(APIModel):
    value: str
    label_fa: str
    description_fa: str | None = None
    icon: str | None = None


class QuestionOut(APIModel):
    key: str
    type: QuestionType
    text_fa: str
    helper_text_fa: str | None = None
    icon: str | None = None
    display_order: int
    is_required: bool
    min_selections: int
    max_selections: int | None = None
    #: Branching predicate; empty means always shown.
    visible_when: dict[str, Any] = Field(default_factory=dict)
    options: list[QuestionOptionOut] = Field(default_factory=list)


class QuestionnaireOut(APIModel):
    """The full wizard definition, fetched once by the client."""

    questions: list[QuestionOut]
    #: Total steps, so the client can render progress before loading them all.
    total_steps: int


class AnswerIn(APIModel):
    question_key: str = Field(min_length=1, max_length=64)
    #: Always a list, even for single-choice, so the client has one shape.
    selected_values: list[str] = Field(default_factory=list, max_length=20)
    free_text: str | None = Field(default=None, max_length=2000)
    time_spent_ms: int | None = Field(default=None, ge=0, le=3_600_000)


class SessionStartOut(APIModel):
    session_id: uuid.UUID
    #: Echoed back so a resumed session can restore prior answers.
    answers: dict[str, list[str]] = Field(default_factory=dict)
    furthest_step: int = 0


class AnswersSubmitIn(APIModel):
    session_id: uuid.UUID | None = None
    answers: list[AnswerIn] = Field(min_length=1, max_length=40)


# -------------------------------------------------------------------- course


class CategoryOut(APIModel):
    slug: str
    name_fa: str
    icon: str | None = None


class SkillOut(APIModel):
    slug: str
    name_fa: str


class ScheduleOut(APIModel):
    label: str | None = None
    start_date: date | None = None
    start_date_jalali: str | None = None
    weekdays: list[int] = Field(default_factory=list)
    start_time: str | None = None
    end_time: str | None = None
    is_open_for_registration: bool = True


class CourseCardOut(APIModel):
    """Compact course representation for lists and recommendation cards."""

    id: int
    slug: str
    title_fa: str
    summary: str | None = None
    url: str
    image_url: str | None = None

    # Nullable throughout: see docs/wordpress-integration.md for measured
    # coverage. The client must omit a field rather than display a placeholder.
    price_toman: int | None = None
    sale_price_toman: int | None = None
    is_free: bool = False
    duration_hours: float | None = None
    difficulty: DifficultyLevel
    difficulty_label_fa: str
    delivery_mode: DeliveryMode
    delivery_label_fa: str
    course_format: CourseFormat
    provides_certificate: bool | None = None
    primary_category: CategoryOut | None = None

    @field_serializer("price_toman", "sale_price_toman")
    def _serialize_price(self, value: Any) -> int | None:
        """Emit prices as plain integers rather than Decimal strings."""
        return None if value is None else int(value)


class CourseDetailOut(CourseCardOut):
    """Full course representation for the detail view."""

    description_text: str | None = None
    learning_objectives: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    target_audience: list[str] = Field(default_factory=list)
    has_prerequisites: bool | None = None
    instructor_name: str | None = None
    certificate_name: str | None = None
    min_age: int | None = None
    max_age: int | None = None
    sessions_count: int | None = None
    categories: list[CategoryOut] = Field(default_factory=list)
    skills: list[SkillOut] = Field(default_factory=list)
    schedules: list[ScheduleOut] = Field(default_factory=list)
    gallery: list[str] = Field(default_factory=list)
    status: CourseStatus


# ------------------------------------------------------------ recommendation


class ReasonOut(APIModel):
    """A machine-readable justification plus its rendered Persian sentence."""

    code: str
    polarity: str
    #: Rendered server-side so every client shows identical wording.
    text_fa: str
    detail: dict[str, Any] = Field(default_factory=dict)


class RecommendationItemOut(APIModel):
    rank: int
    #: 0..100, shown on the card as the match percentage.
    match_percent: int
    course: CourseCardOut
    reasons: list[ReasonOut] = Field(default_factory=list)
    explanation_fa: str | None = None
    #: Score breakdown, exposed for transparency and admin debugging.
    signals: dict[str, float] = Field(default_factory=dict)
    #: Other cohorts of the same course, collapsed by de-duplication.
    other_cohorts: list[CourseCardOut] = Field(default_factory=list)


class LearningPathStepOut(APIModel):
    step_number: int
    title_fa: str
    rationale_fa: str | None = None
    estimated_hours: float | None = None
    is_optional: bool = False
    course: CourseCardOut | None = None


class LearningPathOut(APIModel):
    title_fa: str
    summary_fa: str | None = None
    total_hours: float | None = None
    total_cost_toman: int | None = None
    #: ``None`` when too few steps have a published duration to project honestly.
    estimated_weeks: float | None = None
    steps: list[LearningPathStepOut] = Field(default_factory=list)


class RecommendationOut(APIModel):
    run_id: uuid.UUID
    items: list[RecommendationItemOut]
    learning_path: LearningPathOut | None = None
    #: Fraction of the questionnaire answered; the UI explains low confidence.
    profile_completeness: float
    #: True when constraints were relaxed to avoid an empty result page.
    used_fallback: bool = False
    #: How many courses the hard filters removed, for the empty-state message.
    filtered_out_count: int = 0
    total_candidates: int = 0
    generated_at: datetime


class RecommendationRequestIn(APIModel):
    session_id: uuid.UUID
    top_n: int | None = Field(default=None, ge=1, le=20)
    include_learning_path: bool = True
    #: Regenerate rather than return a cached run for the same answers.
    force_refresh: bool = False


# ------------------------------------------------------------------ feedback


class FeedbackIn(APIModel):
    session_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    course_id: int | None = None
    kind: FeedbackKind
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=4000)


class EventIn(APIModel):
    """Client-side engagement event."""

    session_id: uuid.UUID | None = None
    course_id: int | None = None
    event_type: str = Field(min_length=1, max_length=32)
    context: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------- auth


class LoginIn(APIModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)


class RegisterIn(LoginIn):
    full_name: str | None = Field(default=None, max_length=255)
    #: Claims an anonymous wizard session, preserving answers on sign-up.
    session_id: uuid.UUID | None = None


class TokenOut(APIModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshIn(APIModel):
    refresh_token: str = Field(min_length=16, max_length=512)


class UserOut(APIModel):
    public_id: uuid.UUID
    email: str
    full_name: str | None = None
    role: UserRole
    is_active: bool


# --------------------------------------------------------------------- admin


class SyncRunOut(APIModel):
    id: int
    strategy: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int | None = None
    courses_discovered: int
    courses_created: int
    courses_updated: int
    courses_unchanged: int
    courses_deleted: int
    courses_failed: int
    http_requests: int
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None


class SyncTriggerIn(APIModel):
    #: Re-examine every course, ignoring the incremental watermark. Use after an
    #: extraction improvement.
    full: bool = False


class CourseUpdateIn(APIModel):
    """Administrator edit to extracted metadata.

    Any field set here is added to ``Course.curated_fields`` and thereafter
    protected from being overwritten by synchronisation.
    """

    title_fa: str | None = Field(default=None, min_length=1, max_length=500)
    summary: str | None = None
    difficulty: DifficultyLevel | None = None
    delivery_mode: DeliveryMode | None = None
    duration_hours: float | None = Field(default=None, gt=0, le=2000)
    sessions_count: int | None = Field(default=None, gt=0, le=400)
    price_toman: int | None = Field(default=None, ge=0)
    has_prerequisites: bool | None = None
    prerequisites: list[str] | None = None
    learning_objectives: list[str] | None = None
    instructor_name: str | None = None
    provides_certificate: bool | None = None
    admin_hidden: bool | None = None


class FeedbackItemOut(APIModel):
    """One feedback entry, for the admin review queue."""

    id: int
    kind: FeedbackKind
    rating: int | None = None
    comment: str | None = None
    is_reviewed: bool
    admin_note: str | None = None
    created_at: datetime
    course_id: int | None = None
    #: Denormalised so the list needs no per-row lookup client-side.
    course_title_fa: str | None = None
    run_id: uuid.UUID | None = None


class FeedbackReviewIn(APIModel):
    is_reviewed: bool = True
    admin_note: str | None = Field(default=None, max_length=2000)


class SettingOut(APIModel):
    """An editable setting with both its current and default value."""

    key: str
    value: Any = None
    #: Environment default, shown so an administrator can see what they changed.
    default_value: Any = None
    is_overridden: bool = False
    value_type: str
    description: str = ""
    updated_at: datetime | None = None


class SettingUpdateIn(APIModel):
    key: str = Field(min_length=1, max_length=120)
    value: Any = None


class SyncItemLogOut(APIModel):
    """Per-course outcome within a synchronisation run."""

    id: int
    course_id: int | None = None
    wp_post_id: int | None = None
    url: str | None = None
    action: str
    #: Column-level diff: {"price_toman": {"old": ..., "new": ...}}
    changed_fields: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    source: str | None = None
    created_at: datetime


class AnalyticsOverviewOut(APIModel):
    """Headline metrics for the admin dashboard."""

    total_courses: int
    active_courses: int
    archived_courses: int
    courses_missing_price: int
    courses_missing_duration: int
    courses_needing_curation: int
    total_sessions: int
    completed_sessions: int
    completion_rate: float
    total_recommendations: int
    feedback_positive: int
    feedback_negative: int
    recommendation_success_rate: float | None = None
    last_sync_at: datetime | None = None
    last_sync_status: str | None = None
    vector_index_size: int = 0


class NamedCountOut(APIModel):
    label: str
    value: str
    count: int
    #: Share of the total, pre-computed so charts need no client-side maths.
    percentage: float = 0.0


class AIInsightsOut(APIModel):
    """Aggregated behavioural insight for administrators."""

    most_requested_interests: list[NamedCountOut] = Field(default_factory=list)
    most_recommended_courses: list[NamedCountOut] = Field(default_factory=list)
    popular_goals: list[NamedCountOut] = Field(default_factory=list)
    popular_categories: list[NamedCountOut] = Field(default_factory=list)
    trending_interests: list[NamedCountOut] = Field(default_factory=list)
    budget_distribution: list[NamedCountOut] = Field(default_factory=list)
    level_distribution: list[NamedCountOut] = Field(default_factory=list)
    #: Interests users ask for that the catalogue serves poorly — the most
    #: commercially actionable output, since it names courses worth creating.
    unmet_demand: list[NamedCountOut] = Field(default_factory=list)
    #: Questions with the highest abandonment, for wizard tuning.
    drop_off_by_step: list[NamedCountOut] = Field(default_factory=list)


class HealthOut(APIModel):
    status: str
    version: str
    environment: str
    database: bool
    vector_store: bool
    embedding_model: str
    llm_provider: str
    courses_indexed: int = 0
