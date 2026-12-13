"""Course catalogue models.

Ported from the previous FastAPI build's `app/models/course.py`. Design notes
carried over unchanged:

* Every field the institute's site *may* expose is nullable. Only a handful of
  fields are structured upstream; the rest are recovered from Persian prose by
  the NLP pipeline and are therefore best-effort. ``NULL`` means "unknown",
  never "zero" — the recommender treats the two very differently
  (see ``engine/recommender/rules.py``).
* ``raw_payload`` retains the verbatim upstream JSON so re-extraction after an
  NLP improvement never requires re-crawling the institute's site.
* Prices are stored as an integer-precision decimal in Iranian Toman. Toman
  has no practical subunit, and integer maths avoids float drift in budget
  filters.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.postgres.indexes import GinIndex
from django.db import models

from common.enums import CourseFormat, CourseStatus, DeliveryMode, DifficultyLevel
from common.models import TimestampedModel

# ------------------------------------------------------------------ taxonomies


class Department(TimestampedModel):
    """Organisational unit of the institute (e.g. IT, Accounting, Languages).

    A platform-side grouping layered over the upstream categories: the
    institute's WooCommerce taxonomy is flat and mixes subject areas with
    delivery formats, which is too coarse for reporting.
    """

    slug = models.SlugField(max_length=120, unique=True)
    name_fa = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    display_order = models.IntegerField(default=0)

    class Meta:
        db_table = "departments"

    def __str__(self) -> str:  # pragma: no cover
        return self.name_fa


class Category(TimestampedModel):
    """Mirror of a WordPress ``product_cat`` term, plus platform metadata."""

    wp_term_id = models.IntegerField(null=True, blank=True)
    slug = models.CharField(max_length=255, unique=True)
    # WordPress returns percent-encoded Persian slugs; the decoded form is kept
    # for human-readable URLs and admin search.
    slug_decoded = models.CharField(max_length=255, null=True, blank=True, db_index=True)
    name_fa = models.CharField(max_length=255)
    name_en = models.CharField(max_length=255, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children"
    )
    department = models.ForeignKey(
        Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="categories"
    )
    upstream_count = models.IntegerField(null=True, blank=True)
    # Archived categories hold finished offerings that must never be
    # recommended, only counted in analytics.
    is_archive_bucket = models.BooleanField(default=False)
    is_visible = models.BooleanField(default=True)
    icon = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        db_table = "categories"
        constraints = [
            models.UniqueConstraint(fields=["wp_term_id"], name="uq_categories_wp_term_id"),
        ]
        indexes = [models.Index(fields=["parent"], name="ix_categories_parent_id")]

    def __str__(self) -> str:  # pragma: no cover
        return self.name_fa


class Skill(TimestampedModel):
    """A teachable competency, extracted from course text or curated by staff.

    ``canonical`` collapses synonyms ("پایتون", "Python", "python3") onto a
    single row so similarity and analytics are not fragmented by spelling.
    """

    slug = models.SlugField(max_length=160, unique=True)
    name_fa = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, null=True, blank=True)
    canonical = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, db_index=True
    )
    aliases = models.JSONField(default=list, blank=True)
    # Market demand weight (0..1) used to bias career-oriented goals.
    demand_weight = models.FloatField(default=0.5)

    class Meta:
        db_table = "skills"

    def __str__(self) -> str:  # pragma: no cover
        return self.name_fa


class Tag(TimestampedModel):
    """Mirror of a WordPress ``product_tag`` term."""

    wp_term_id = models.IntegerField(unique=True, null=True, blank=True)
    slug = models.CharField(max_length=255, unique=True)
    name_fa = models.CharField(max_length=255)

    class Meta:
        db_table = "tags"

    def __str__(self) -> str:  # pragma: no cover
        return self.name_fa


# --------------------------------------------------------- association tables


class CourseCategory(models.Model):
    """Through table for `Course.categories`.

    WooCommerce assigns several categories per product; exactly one is marked
    primary so the UI has a stable label to display on a card.
    """

    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    is_primary = models.BooleanField(default=False)

    class Meta:
        db_table = "course_categories"
        constraints = [
            models.UniqueConstraint(
                fields=["course", "category"], name="uq_course_categories_pair"
            )
        ]


class CourseSkill(models.Model):
    """Through table for `Course.skills`."""

    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE)
    # Confidence of the NLP extraction that produced this link, so staff can
    # review low-certainty associations in the dashboard.
    confidence = models.FloatField(default=1.0)
    # Set when a human confirms the link, protecting it from replacement on
    # the next extraction pass.
    is_curated = models.BooleanField(default=False)

    class Meta:
        db_table = "course_skills"
        constraints = [
            models.UniqueConstraint(fields=["course", "skill"], name="uq_course_skills_pair")
        ]


class CourseTag(models.Model):
    """Through table for `Course.tags`."""

    course = models.ForeignKey("Course", on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        db_table = "course_tags"
        constraints = [
            models.UniqueConstraint(fields=["course", "tag"], name="uq_course_tags_pair")
        ]


# ---------------------------------------------------------------------- course


class Course(TimestampedModel):
    """A single course offering mirrored from the institute's site."""

    # ------------------------------------------------------------- provenance
    wp_post_id = models.IntegerField()
    slug = models.CharField(max_length=255, db_index=True)
    url = models.TextField()
    # SHA-256 of the normalised upstream payload. Lets a sync run skip both the
    # database write and the (expensive) re-embedding when nothing changed.
    content_hash = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    wp_modified_at = models.DateTimeField(null=True, blank=True)
    raw_payload = models.JSONField(null=True, blank=True)

    # ------------------------------------------------------------------ core
    title_fa = models.CharField(max_length=500)
    title_en = models.CharField(max_length=500, null=True, blank=True)
    subtitle = models.CharField(max_length=500, null=True, blank=True)
    summary = models.TextField(null=True, blank=True)  # Upstream excerpt.
    description_html = models.TextField(null=True, blank=True)
    # Tag-stripped, hazm-normalised text: the single input to the NLP pipeline.
    description_text = models.TextField(null=True, blank=True)

    department = models.ForeignKey(
        Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="courses"
    )

    # ------------------------------------------------- extracted attributes
    learning_objectives = models.JSONField(default=list, blank=True)
    prerequisites = models.JSONField(default=list, blank=True)
    target_audience = models.JSONField(default=list, blank=True)
    keywords = models.JSONField(default=list, blank=True)
    syllabus = models.JSONField(default=list, blank=True)

    # Tri-state on purpose: False means the page explicitly says none are
    # required, NULL means the page is silent.
    has_prerequisites = models.BooleanField(null=True, blank=True)
    difficulty = models.CharField(
        max_length=16, choices=DifficultyLevel.choices, default=DifficultyLevel.BEGINNER
    )
    difficulty_confidence = models.FloatField(default=0.0)
    course_format = models.CharField(
        max_length=16, choices=CourseFormat.choices, default=CourseFormat.COURSE
    )
    delivery_mode = models.CharField(
        max_length=16, choices=DeliveryMode.choices, default=DeliveryMode.UNKNOWN
    )

    duration_hours = models.FloatField(null=True, blank=True)
    duration_weeks = models.FloatField(null=True, blank=True)
    sessions_count = models.IntegerField(null=True, blank=True)
    session_length_hours = models.FloatField(null=True, blank=True)

    min_age = models.IntegerField(null=True, blank=True)
    max_age = models.IntegerField(null=True, blank=True)

    # ----------------------------------------------------------------- money
    price_toman = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    sale_price_toman = models.DecimalField(
        max_digits=14, decimal_places=0, null=True, blank=True
    )
    is_free = models.BooleanField(default=False)
    installments_available = models.BooleanField(null=True, blank=True)

    # ------------------------------------------------------------- logistics
    instructor_name = models.CharField(max_length=255, null=True, blank=True)
    instructor_bio = models.TextField(null=True, blank=True)
    provides_certificate = models.BooleanField(null=True, blank=True)
    certificate_name = models.CharField(max_length=500, null=True, blank=True)
    capacity = models.IntegerField(null=True, blank=True)

    # ------------------------------------------------------------- lifecycle
    status = models.CharField(
        max_length=16, choices=CourseStatus.choices, default=CourseStatus.ACTIVE, db_index=True
    )
    # Set by an administrator; survives sync runs, unlike `status`.
    admin_hidden = models.BooleanField(default=False)
    # True once staff have edited extracted metadata. The sync writer then
    # preserves curated columns instead of overwriting them.
    is_curated = models.BooleanField(default=False)
    curated_fields = models.JSONField(default=list, blank=True)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    # --------------------------------------------------------------- signals
    # Denormalised counters, refreshed by the analytics service. Kept on the
    # row so ranking never needs an aggregate query in the hot path.
    view_count = models.IntegerField(default=0)
    recommend_count = models.IntegerField(default=0)
    click_count = models.IntegerField(default=0)
    positive_feedback_count = models.IntegerField(default=0)
    negative_feedback_count = models.IntegerField(default=0)
    popularity_score = models.FloatField(default=0.0)

    # ------------------------------------------------------------- embedding
    embedding_model = models.CharField(max_length=200, null=True, blank=True)
    # Hash of the text that was embedded, so re-embedding is skipped when the
    # course changed in a way that does not affect its semantics.
    embedding_hash = models.CharField(max_length=64, null=True, blank=True)
    embedded_at = models.DateTimeField(null=True, blank=True)

    # -------------------------------------------------------- relationships
    categories = models.ManyToManyField(
        Category, through=CourseCategory, related_name="courses", blank=True
    )
    skills = models.ManyToManyField(Skill, through=CourseSkill, related_name="courses", blank=True)
    tags = models.ManyToManyField(Tag, through=CourseTag, related_name="courses", blank=True)

    class Meta:
        db_table = "courses"
        constraints = [
            models.UniqueConstraint(fields=["wp_post_id"], name="uq_courses_wp_post_id"),
            models.CheckConstraint(
                check=models.Q(price_toman__isnull=True) | models.Q(price_toman__gte=0),
                name="price_non_negative",
            ),
            models.CheckConstraint(
                check=models.Q(duration_hours__isnull=True) | models.Q(duration_hours__gt=0),
                name="duration_positive",
            ),
            models.CheckConstraint(
                check=(
                    models.Q(min_age__isnull=True)
                    | models.Q(max_age__isnull=True)
                    | models.Q(min_age__lte=models.F("max_age"))
                ),
                name="age_range_ordered",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "difficulty"], name="ix_courses_status_difficulty"),
            models.Index(fields=["price_toman"], name="ix_courses_price"),
            # Trigram index for fuzzy Persian title search. Requires the
            # `pg_trgm` extension, created by migration 0001 (and the Postgres init script).
            GinIndex(fields=["title_fa"], name="ix_courses_title_trgm", opclasses=["gin_trgm_ops"]),
        ]

    def __str__(self) -> str:  # pragma: no cover
        return self.title_fa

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
            self.status == CourseStatus.ACTIVE
            and not self.admin_hidden
            and self.deleted_at is None
        )


class Schedule(TimestampedModel):
    """A concrete run of a course (cohort/term).

    Separated from ``Course`` because one course is offered repeatedly, and a
    recommendation must be able to say "the next cohort starts on ...".
    """

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="schedules")
    label = models.CharField(max_length=255, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    # Original Jalali (Persian calendar) string as published, retained
    # verbatim because the conversion to Gregorian is lossy for partial dates.
    start_date_jalali = models.CharField(max_length=32, null=True, blank=True)
    # ISO weekday numbers (1=Monday). Persian day names are mapped on ingest.
    weekdays = models.JSONField(default=list, blank=True)
    start_time = models.CharField(max_length=16, null=True, blank=True)
    end_time = models.CharField(max_length=16, null=True, blank=True)
    weekly_hours = models.FloatField(null=True, blank=True)
    delivery_mode = models.CharField(
        max_length=16, choices=DeliveryMode.choices, null=True, blank=True
    )
    location = models.CharField(max_length=255, null=True, blank=True)
    seats_available = models.IntegerField(null=True, blank=True)
    is_open_for_registration = models.BooleanField(default=True)
    raw_text = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "schedules"
        indexes = [
            models.Index(fields=["course", "start_date"], name="ix_schedules_course_start")
        ]
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(end_date__isnull=True)
                    | models.Q(start_date__isnull=True)
                    | models.Q(end_date__gte=models.F("start_date"))
                ),
                name="schedule_dates_ordered",
            ),
        ]


class CourseMedia(TimestampedModel):
    """Images, gallery entries and downloadable files attached to a course."""

    KIND_FEATURED = "featured"
    KIND_GALLERY = "gallery"
    KIND_ATTACHMENT = "attachment"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="media")
    kind = models.CharField(max_length=32)
    url = models.TextField()
    alt_text = models.CharField(max_length=500, null=True, blank=True)
    mime_type = models.CharField(max_length=120, null=True, blank=True)
    file_name = models.CharField(max_length=255, null=True, blank=True)
    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    display_order = models.IntegerField(default=0)

    class Meta:
        db_table = "course_media"
        constraints = [
            models.UniqueConstraint(
                fields=["course", "url"], name="uq_course_media_course_id_url"
            )
        ]
