"""Course catalogue ORM models.

Design notes
------------
* Every field the institute's site *may* expose is nullable. The upstream
  WordPress install populates only a handful of fields structurally; the rest
  are recovered from Persian prose by the NLP pipeline and are therefore
  best-effort. ``NULL`` means "unknown", never "zero" — the recommender treats
  the two very differently (see ``recommender/rules.py``).
* ``raw_payload`` retains the verbatim upstream JSON so that re-extraction
  after an NLP improvement never requires re-crawling the institute's site.
* Prices are stored as ``NUMERIC(14, 0)`` in Iranian Toman. Toman has no
  practical subunit, and integer maths avoids float drift in budget filters.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IntPKMixin, TimestampMixin, pg_enum
from app.domain.enums import (
    CourseFormat,
    CourseStatus,
    DeliveryMode,
    DifficultyLevel,
)

# --------------------------------------------------------- association tables

course_skills = Table(
    "course_skills",
    Base.metadata,
    Column(
        "course_id", BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("skill_id", BigInteger, ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True),
    # Confidence of the NLP extraction that produced this link, so that
    # administrators can review low-certainty associations in the dashboard.
    Column("confidence", Float, nullable=False, server_default="1.0"),
    # Set when a human confirms the link, which protects it from being replaced
    # on the next extraction pass.
    Column("is_curated", Boolean, nullable=False, server_default="false"),
)

course_tags = Table(
    "course_tags",
    Base.metadata,
    Column(
        "course_id", BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("tag_id", BigInteger, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

course_categories = Table(
    "course_categories",
    Base.metadata,
    Column(
        "course_id", BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    ),
    Column(
        "category_id",
        BigInteger,
        ForeignKey("categories.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    # WooCommerce assigns several categories per product; exactly one is marked
    # primary so the UI has a stable label to display on a card.
    Column("is_primary", Boolean, nullable=False, server_default="false"),
)


# ------------------------------------------------------------------ taxonomies


class Department(Base, IntPKMixin, TimestampMixin):
    """Organisational unit of the institute (e.g. IT, Accounting, Languages).

    Departments are a platform-side grouping layered over the upstream
    categories: the institute's WooCommerce taxonomy is flat and mixes
    subject areas with delivery formats, which is too coarse for reporting.
    """

    __tablename__ = "departments"

    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name_fa: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    categories: Mapped[list["Category"]] = relationship(back_populates="department")
    courses: Mapped[list["Course"]] = relationship(back_populates="department")


class Category(Base, IntPKMixin, TimestampMixin):
    """Mirror of a WordPress ``product_cat`` term, plus platform metadata."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("wp_term_id", name="uq_categories_wp_term_id"),
        Index("ix_categories_parent_id", "parent_id"),
    )

    wp_term_id: Mapped[int | None] = mapped_column(Integer)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # WordPress returns percent-encoded Persian slugs; we keep the decoded form
    # for human-readable URLs and admin search.
    slug_decoded: Mapped[str | None] = mapped_column(String(255), index=True)
    name_fa: Mapped[str] = mapped_column(String(255), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id", ondelete="SET NULL")
    )
    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="SET NULL")
    )
    upstream_count: Mapped[int | None] = mapped_column(Integer)
    # Archived categories hold finished offerings that must never be
    # recommended, only counted in analytics.
    is_archive_bucket: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    is_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    icon: Mapped[str | None] = mapped_column(String(64))

    parent: Mapped["Category | None"] = relationship(remote_side="Category.id", backref="children")
    department: Mapped["Department | None"] = relationship(back_populates="categories")
    courses: Mapped[list["Course"]] = relationship(
        secondary=course_categories, back_populates="categories"
    )


class Skill(Base, IntPKMixin, TimestampMixin):
    """A teachable competency, extracted from course text or curated by staff.

    ``canonical_id`` collapses synonyms ("پایتون", "Python", "python3") onto a
    single row so that similarity and analytics are not fragmented by spelling.
    """

    __tablename__ = "skills"

    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    name_fa: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    canonical_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("skills.id", ondelete="SET NULL"), index=True
    )
    aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    # Market demand weight (0..1) used to bias career-oriented goals.
    demand_weight: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.5")

    canonical: Mapped["Skill | None"] = relationship(remote_side="Skill.id")
    courses: Mapped[list["Course"]] = relationship(
        secondary=course_skills, back_populates="skills"
    )


class Tag(Base, IntPKMixin, TimestampMixin):
    """Mirror of a WordPress ``product_tag`` term."""

    __tablename__ = "tags"

    wp_term_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    slug: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name_fa: Mapped[str] = mapped_column(String(255), nullable=False)

    courses: Mapped[list["Course"]] = relationship(secondary=course_tags, back_populates="tags")


# ---------------------------------------------------------------------- course


class Course(Base, IntPKMixin, TimestampMixin):
    """A single course offering mirrored from the institute's site."""

    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("wp_post_id", name="uq_courses_wp_post_id"),
        CheckConstraint(
            "price_toman IS NULL OR price_toman >= 0", name="price_non_negative"
        ),
        CheckConstraint(
            "duration_hours IS NULL OR duration_hours > 0", name="duration_positive"
        ),
        CheckConstraint(
            "min_age IS NULL OR max_age IS NULL OR min_age <= max_age", name="age_range_ordered"
        ),
        Index("ix_courses_status_difficulty", "status", "difficulty"),
        Index("ix_courses_price", "price_toman"),
        # Trigram index for fuzzy Persian title search; created in migration.
        Index(
            "ix_courses_title_trgm",
            "title_fa",
            postgresql_using="gin",
            postgresql_ops={"title_fa": "gin_trgm_ops"},
        ),
    )

    # ------------------------------------------------------------- provenance
    wp_post_id: Mapped[int] = mapped_column(Integer, nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # SHA-256 of the normalised upstream payload. Lets a sync run skip both the
    # database write and the (expensive) re-embedding when nothing changed.
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    wp_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_payload: Mapped[dict | None] = mapped_column(JSONB)

    # ------------------------------------------------------------------ core
    title_fa: Mapped[str] = mapped_column(String(500), nullable=False)
    title_en: Mapped[str | None] = mapped_column(String(500))
    subtitle: Mapped[str | None] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)  # Upstream excerpt.
    description_html: Mapped[str | None] = mapped_column(Text)
    # Tag-stripped, hazm-normalised text: the single input to the NLP pipeline.
    description_text: Mapped[str | None] = mapped_column(Text)

    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="SET NULL")
    )

    # ------------------------------------------------- extracted attributes
    # JSONB arrays of Persian strings, recovered from prose bullet lists.
    learning_objectives: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    prerequisites: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    target_audience: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    keywords: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    syllabus: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, server_default="[]")

    # `has_prerequisites` is tri-state on purpose: FALSE means the page
    # explicitly says none are required, NULL means the page is silent.
    has_prerequisites: Mapped[bool | None] = mapped_column(Boolean)
    difficulty: Mapped[DifficultyLevel] = mapped_column(
        pg_enum(DifficultyLevel, "difficulty_level"),
        nullable=False,
        server_default=DifficultyLevel.BEGINNER.value,
    )
    difficulty_confidence: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="0.0"
    )
    course_format: Mapped[CourseFormat] = mapped_column(
        pg_enum(CourseFormat, "course_format"),
        nullable=False,
        server_default=CourseFormat.COURSE.value,
    )
    delivery_mode: Mapped[DeliveryMode] = mapped_column(
        pg_enum(DeliveryMode, "delivery_mode"),
        nullable=False,
        server_default=DeliveryMode.UNKNOWN.value,
    )

    duration_hours: Mapped[float | None] = mapped_column(Float)
    duration_weeks: Mapped[float | None] = mapped_column(Float)
    sessions_count: Mapped[int | None] = mapped_column(Integer)
    session_length_hours: Mapped[float | None] = mapped_column(Float)

    min_age: Mapped[int | None] = mapped_column(Integer)
    max_age: Mapped[int | None] = mapped_column(Integer)

    # ----------------------------------------------------------------- money
    price_toman: Mapped[Decimal | None] = mapped_column(Numeric(14, 0))
    sale_price_toman: Mapped[Decimal | None] = mapped_column(Numeric(14, 0))
    is_free: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    installments_available: Mapped[bool | None] = mapped_column(Boolean)

    # ------------------------------------------------------------- logistics
    instructor_name: Mapped[str | None] = mapped_column(String(255))
    instructor_bio: Mapped[str | None] = mapped_column(Text)
    provides_certificate: Mapped[bool | None] = mapped_column(Boolean)
    certificate_name: Mapped[str | None] = mapped_column(String(500))
    capacity: Mapped[int | None] = mapped_column(Integer)

    # ------------------------------------------------------------- lifecycle
    status: Mapped[CourseStatus] = mapped_column(
        pg_enum(CourseStatus, "course_status"),
        nullable=False,
        server_default=CourseStatus.ACTIVE.value,
        index=True,
    )
    # Set by an administrator; survives sync runs, unlike `status`.
    admin_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # True once staff have edited extracted metadata. The sync writer then
    # preserves curated columns instead of overwriting them.
    is_curated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    curated_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # --------------------------------------------------------------- signals
    # Denormalised counters, refreshed by the analytics service. Kept on the row
    # so that ranking never needs an aggregate query in the hot path.
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    recommend_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    click_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    positive_feedback_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    negative_feedback_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    popularity_score: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.0")

    # ------------------------------------------------------------- embedding
    embedding_model: Mapped[str | None] = mapped_column(String(200))
    # Hash of the text that was embedded, so re-embedding is skipped when the
    # course changed in a way that does not affect its semantics.
    embedding_hash: Mapped[str | None] = mapped_column(String(64))
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # -------------------------------------------------------- relationships
    department: Mapped["Department | None"] = relationship(back_populates="courses")
    categories: Mapped[list["Category"]] = relationship(
        secondary=course_categories, back_populates="courses", lazy="selectin"
    )
    skills: Mapped[list["Skill"]] = relationship(
        secondary=course_skills, back_populates="courses", lazy="selectin"
    )
    tags: Mapped[list["Tag"]] = relationship(
        secondary=course_tags, back_populates="courses", lazy="selectin"
    )
    schedules: Mapped[list["Schedule"]] = relationship(
        back_populates="course", cascade="all, delete-orphan", lazy="selectin"
    )
    media: Mapped[list["CourseMedia"]] = relationship(
        back_populates="course", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def effective_price(self) -> Decimal | None:
        """Price a student would actually pay, honouring an active sale."""
        if self.is_free:
            return Decimal(0)
        if self.sale_price_toman is not None:
            return self.sale_price_toman
        return self.price_toman

    @property
    def is_recommendable(self) -> bool:
        return (
            self.status is CourseStatus.ACTIVE
            and not self.admin_hidden
            and self.deleted_at is None
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Course id={self.id} wp={self.wp_post_id} title={self.title_fa[:32]!r}>"


class Schedule(Base, IntPKMixin, TimestampMixin):
    """A concrete run of a course (cohort/term).

    Separated from ``Course`` because one course is offered repeatedly, and a
    recommendation must be able to say "the next cohort starts on ...".
    """

    __tablename__ = "schedules"
    __table_args__ = (
        Index("ix_schedules_course_start", "course_id", "start_date"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date",
            name="schedule_dates_ordered",
        ),
    )

    course_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str | None] = mapped_column(String(255))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    # Original Jalali (Persian calendar) string as published, retained verbatim
    # because the conversion to Gregorian is lossy for partial dates.
    start_date_jalali: Mapped[str | None] = mapped_column(String(32))
    # ISO weekday numbers (1=Monday). Persian day names are mapped on ingest.
    weekdays: Mapped[list[int]] = mapped_column(JSONB, nullable=False, server_default="[]")
    start_time: Mapped[str | None] = mapped_column(String(16))
    end_time: Mapped[str | None] = mapped_column(String(16))
    weekly_hours: Mapped[float | None] = mapped_column(Float)
    delivery_mode: Mapped[DeliveryMode | None] = mapped_column(
        pg_enum(DeliveryMode, "delivery_mode", create_type=False)
    )
    location: Mapped[str | None] = mapped_column(String(255))
    seats_available: Mapped[int | None] = mapped_column(Integer)
    is_open_for_registration: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    raw_text: Mapped[str | None] = mapped_column(Text)

    course: Mapped["Course"] = relationship(back_populates="schedules")


class CourseMedia(Base, IntPKMixin, TimestampMixin):
    """Images, gallery entries and downloadable files attached to a course."""

    __tablename__ = "course_media"
    __table_args__ = (
        UniqueConstraint("course_id", "url", name="uq_course_media_course_id_url"),
    )

    course_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    # "featured" | "gallery" | "attachment"
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    file_name: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    course: Mapped["Course"] = relationship(back_populates="media")
