"""Initial schema.

Creates the full catalogue, questionnaire, recommendation, identity and
operational schema: 25 tables, 10 native enum types, plus the
PostgreSQL extensions the schema depends on.

The operations below are explicit rather than a `metadata.create_all()` call.
That matters for two reasons: an explicit migration is reviewable as a diff, and
it works under `alembic upgrade head --sql`, which is how a schema change is
inspected before being applied to production. `create_all` needs a live
connection to introspect and emits nothing in offline mode.

Enum types are created up front, before any table. Several are shared between
tables — `delivery_mode` by both `courses` and `schedules`, `sync_strategy` by
both `sync_runs` and `sync_item_logs` — so allowing inline creation would make the
second table fail with "type already exists".

Labels are the enum **values** (`'active'`), not member names (`'ACTIVE'`), which
is what `app.db.base.pg_enum` enforces. The partial index at the end depends on
this: it filters `WHERE status = 'active'` in raw SQL.

Revision ID: 0001
Revises: None
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

#: Native enum types, created before the tables that reference them.
ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("course_format", ('course', 'workshop', 'seminar', 'bootcamp',)),
    ("course_status", ('active', 'archived', 'hidden', 'deleted', 'draft',)),
    ("delivery_mode", ('in_person', 'online', 'hybrid', 'unknown',)),
    ("difficulty_level", ('none', 'beginner', 'intermediate', 'advanced',)),
    ("feedback_kind", ('relevant', 'not_relevant', 'enrolled', 'rating', 'comment',)),
    ("question_type", ('single_choice', 'multi_choice', 'scale', 'free_text',)),
    ("sync_run_status", ('running', 'success', 'partial', 'failed',)),
    ("sync_strategy", ('wp_rest', 'wc_rest', 'scrape',)),
    ("sync_trigger", ('scheduled', 'manual', 'webhook',)),
    ("user_role", ('guest', 'user', 'editor', 'admin',)),
)


def upgrade() -> None:
    # pg_trgm powers fuzzy Persian title search (the GIN index below); unaccent
    # supports search normalisation. Both ship with PostgreSQL as contrib modules.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")

    for type_name, labels in ENUM_TYPES:
        postgresql.ENUM(*labels, name=type_name).create(op.get_bind(), checkfirst=True)

    op.create_table('departments',
    sa.Column('slug', sa.String(length=120), nullable=False),
    sa.Column('name_fa', sa.String(length=200), nullable=False),
    sa.Column('name_en', sa.String(length=200), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('display_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_departments')),
    sa.UniqueConstraint('slug', name=op.f('uq_departments_slug'))
    )
    op.create_index(op.f('ix_departments_created_at'), 'departments', ['created_at'], unique=False)
    op.create_table('questions',
    sa.Column('key', sa.String(length=64), nullable=False),
    sa.Column('type', postgresql.ENUM('single_choice', 'multi_choice', 'scale', 'free_text', name='question_type', create_type=False), nullable=False),
    sa.Column('text_fa', sa.Text(), nullable=False),
    sa.Column('helper_text_fa', sa.Text(), nullable=True),
    sa.Column('icon', sa.String(length=64), nullable=True),
    sa.Column('display_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('is_required', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('min_selections', sa.Integer(), server_default='1', nullable=False),
    sa.Column('max_selections', sa.Integer(), nullable=True),
    sa.Column('visible_when', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('weight', sa.Float(), server_default='1.0', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('max_selections IS NULL OR max_selections >= min_selections', name=op.f('ck_questions_selection_bounds_ordered')),
    sa.CheckConstraint('min_selections >= 0', name=op.f('ck_questions_min_selections_non_negative')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_questions')),
    sa.UniqueConstraint('key', name='uq_questions_key')
    )
    op.create_index('ix_questions_active_order', 'questions', ['is_active', 'display_order'], unique=False)
    op.create_index(op.f('ix_questions_created_at'), 'questions', ['created_at'], unique=False)
    op.create_table('skills',
    sa.Column('slug', sa.String(length=160), nullable=False),
    sa.Column('name_fa', sa.String(length=200), nullable=False),
    sa.Column('name_en', sa.String(length=200), nullable=True),
    sa.Column('canonical_id', sa.BigInteger(), nullable=True),
    sa.Column('aliases', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('demand_weight', sa.Float(), server_default='0.5', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['canonical_id'], ['skills.id'], name=op.f('fk_skills_canonical_id_skills'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_skills')),
    sa.UniqueConstraint('slug', name=op.f('uq_skills_slug'))
    )
    op.create_index(op.f('ix_skills_canonical_id'), 'skills', ['canonical_id'], unique=False)
    op.create_index(op.f('ix_skills_created_at'), 'skills', ['created_at'], unique=False)
    op.create_table('tags',
    sa.Column('wp_term_id', sa.Integer(), nullable=True),
    sa.Column('slug', sa.String(length=255), nullable=False),
    sa.Column('name_fa', sa.String(length=255), nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tags')),
    sa.UniqueConstraint('slug', name=op.f('uq_tags_slug')),
    sa.UniqueConstraint('wp_term_id', name=op.f('uq_tags_wp_term_id'))
    )
    op.create_index(op.f('ix_tags_created_at'), 'tags', ['created_at'], unique=False)
    op.create_table('users',
    sa.Column('public_id', sa.UUID(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('hashed_password', sa.String(length=255), nullable=True),
    sa.Column('full_name', sa.String(length=255), nullable=True),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('role', postgresql.ENUM('guest', 'user', 'editor', 'admin', name='user_role', create_type=False), server_default='user', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('is_email_verified', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('locale', sa.String(length=8), server_default='fa', nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failed_login_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('phone', name=op.f('uq_users_phone')),
    sa.UniqueConstraint('public_id', name=op.f('uq_users_public_id'))
    )
    op.create_index(op.f('ix_users_created_at'), 'users', ['created_at'], unique=False)
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_table('categories',
    sa.Column('wp_term_id', sa.Integer(), nullable=True),
    sa.Column('slug', sa.String(length=255), nullable=False),
    sa.Column('slug_decoded', sa.String(length=255), nullable=True),
    sa.Column('name_fa', sa.String(length=255), nullable=False),
    sa.Column('name_en', sa.String(length=255), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('parent_id', sa.BigInteger(), nullable=True),
    sa.Column('department_id', sa.BigInteger(), nullable=True),
    sa.Column('upstream_count', sa.Integer(), nullable=True),
    sa.Column('is_archive_bucket', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('is_visible', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('icon', sa.String(length=64), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['department_id'], ['departments.id'], name=op.f('fk_categories_department_id_departments'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['parent_id'], ['categories.id'], name=op.f('fk_categories_parent_id_categories'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_categories')),
    sa.UniqueConstraint('slug', name=op.f('uq_categories_slug')),
    sa.UniqueConstraint('wp_term_id', name='uq_categories_wp_term_id')
    )
    op.create_index(op.f('ix_categories_created_at'), 'categories', ['created_at'], unique=False)
    op.create_index('ix_categories_parent_id', 'categories', ['parent_id'], unique=False)
    op.create_index(op.f('ix_categories_slug_decoded'), 'categories', ['slug_decoded'], unique=False)
    op.create_table('courses',
    sa.Column('wp_post_id', sa.Integer(), nullable=False),
    sa.Column('slug', sa.String(length=255), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=True),
    sa.Column('wp_modified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('raw_payload', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('title_fa', sa.String(length=500), nullable=False),
    sa.Column('title_en', sa.String(length=500), nullable=True),
    sa.Column('subtitle', sa.String(length=500), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('description_html', sa.Text(), nullable=True),
    sa.Column('description_text', sa.Text(), nullable=True),
    sa.Column('department_id', sa.BigInteger(), nullable=True),
    sa.Column('learning_objectives', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('prerequisites', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('target_audience', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('keywords', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('syllabus', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('has_prerequisites', sa.Boolean(), nullable=True),
    sa.Column('difficulty', postgresql.ENUM('none', 'beginner', 'intermediate', 'advanced', name='difficulty_level', create_type=False), server_default='beginner', nullable=False),
    sa.Column('difficulty_confidence', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('course_format', postgresql.ENUM('course', 'workshop', 'seminar', 'bootcamp', name='course_format', create_type=False), server_default='course', nullable=False),
    sa.Column('delivery_mode', postgresql.ENUM('in_person', 'online', 'hybrid', 'unknown', name='delivery_mode', create_type=False), server_default='unknown', nullable=False),
    sa.Column('duration_hours', sa.Float(), nullable=True),
    sa.Column('duration_weeks', sa.Float(), nullable=True),
    sa.Column('sessions_count', sa.Integer(), nullable=True),
    sa.Column('session_length_hours', sa.Float(), nullable=True),
    sa.Column('min_age', sa.Integer(), nullable=True),
    sa.Column('max_age', sa.Integer(), nullable=True),
    sa.Column('price_toman', sa.Numeric(precision=14, scale=0), nullable=True),
    sa.Column('sale_price_toman', sa.Numeric(precision=14, scale=0), nullable=True),
    sa.Column('is_free', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('installments_available', sa.Boolean(), nullable=True),
    sa.Column('instructor_name', sa.String(length=255), nullable=True),
    sa.Column('instructor_bio', sa.Text(), nullable=True),
    sa.Column('provides_certificate', sa.Boolean(), nullable=True),
    sa.Column('certificate_name', sa.String(length=500), nullable=True),
    sa.Column('capacity', sa.Integer(), nullable=True),
    sa.Column('status', postgresql.ENUM('active', 'archived', 'hidden', 'deleted', 'draft', name='course_status', create_type=False), server_default='active', nullable=False),
    sa.Column('admin_hidden', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('is_curated', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('curated_fields', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('view_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('recommend_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('click_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('positive_feedback_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('negative_feedback_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('popularity_score', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('embedding_model', sa.String(length=200), nullable=True),
    sa.Column('embedding_hash', sa.String(length=64), nullable=True),
    sa.Column('embedded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('duration_hours IS NULL OR duration_hours > 0', name=op.f('ck_courses_duration_positive')),
    sa.CheckConstraint('min_age IS NULL OR max_age IS NULL OR min_age <= max_age', name=op.f('ck_courses_age_range_ordered')),
    sa.CheckConstraint('price_toman IS NULL OR price_toman >= 0', name=op.f('ck_courses_price_non_negative')),
    sa.ForeignKeyConstraint(['department_id'], ['departments.id'], name=op.f('fk_courses_department_id_departments'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_courses')),
    sa.UniqueConstraint('wp_post_id', name='uq_courses_wp_post_id')
    )
    op.create_index(op.f('ix_courses_content_hash'), 'courses', ['content_hash'], unique=False)
    op.create_index(op.f('ix_courses_created_at'), 'courses', ['created_at'], unique=False)
    op.create_index(op.f('ix_courses_last_seen_at'), 'courses', ['last_seen_at'], unique=False)
    op.create_index('ix_courses_price', 'courses', ['price_toman'], unique=False)
    op.create_index(op.f('ix_courses_slug'), 'courses', ['slug'], unique=False)
    op.create_index(op.f('ix_courses_status'), 'courses', ['status'], unique=False)
    op.create_index('ix_courses_status_difficulty', 'courses', ['status', 'difficulty'], unique=False)
    op.create_index('ix_courses_title_trgm', 'courses', ['title_fa'], unique=False, postgresql_using='gin', postgresql_ops={'title_fa': 'gin_trgm_ops'})
    op.create_table('question_options',
    sa.Column('question_id', sa.BigInteger(), nullable=False),
    sa.Column('value', sa.String(length=64), nullable=False),
    sa.Column('label_fa', sa.String(length=255), nullable=False),
    sa.Column('description_fa', sa.Text(), nullable=True),
    sa.Column('icon', sa.String(length=64), nullable=True),
    sa.Column('display_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('signals', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_question_options_question_id_questions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_options')),
    sa.UniqueConstraint('question_id', 'value', name='uq_question_options_question_id_value')
    )
    op.create_index(op.f('ix_question_options_created_at'), 'question_options', ['created_at'], unique=False)
    op.create_index('ix_question_options_question_order', 'question_options', ['question_id', 'display_order'], unique=False)
    op.create_table('refresh_tokens',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('replaced_by_id', sa.BigInteger(), nullable=True),
    sa.Column('user_agent', sa.String(length=500), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['replaced_by_id'], ['refresh_tokens.id'], name=op.f('fk_refresh_tokens_replaced_by_id_refresh_tokens'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_refresh_tokens_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_refresh_tokens')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_refresh_tokens_token_hash'))
    )
    op.create_index(op.f('ix_refresh_tokens_created_at'), 'refresh_tokens', ['created_at'], unique=False)
    op.create_index('ix_refresh_tokens_user_id_revoked', 'refresh_tokens', ['user_id', 'revoked_at'], unique=False)
    op.create_table('sync_runs',
    sa.Column('strategy', postgresql.ENUM('wp_rest', 'wc_rest', 'scrape', name='sync_strategy', create_type=False), nullable=False),
    sa.Column('trigger', postgresql.ENUM('scheduled', 'manual', 'webhook', name='sync_trigger', create_type=False), nullable=False),
    sa.Column('status', postgresql.ENUM('running', 'success', 'partial', 'failed', name='sync_run_status', create_type=False), server_default='running', nullable=False),
    sa.Column('triggered_by_id', sa.BigInteger(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('courses_discovered', sa.Integer(), server_default='0', nullable=False),
    sa.Column('courses_created', sa.Integer(), server_default='0', nullable=False),
    sa.Column('courses_updated', sa.Integer(), server_default='0', nullable=False),
    sa.Column('courses_unchanged', sa.Integer(), server_default='0', nullable=False),
    sa.Column('courses_deleted', sa.Integer(), server_default='0', nullable=False),
    sa.Column('courses_failed', sa.Integer(), server_default='0', nullable=False),
    sa.Column('embeddings_generated', sa.Integer(), server_default='0', nullable=False),
    sa.Column('http_requests', sa.Integer(), server_default='0', nullable=False),
    sa.Column('bytes_downloaded', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('warnings', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['triggered_by_id'], ['users.id'], name=op.f('fk_sync_runs_triggered_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sync_runs'))
    )
    op.create_index(op.f('ix_sync_runs_created_at'), 'sync_runs', ['created_at'], unique=False)
    op.create_index('ix_sync_runs_status_started', 'sync_runs', ['status', 'started_at'], unique=False)
    op.create_table('system_settings',
    sa.Column('key', sa.String(length=120), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('updated_by_id', sa.BigInteger(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_system_settings_updated_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_system_settings')),
    sa.UniqueConstraint('key', name=op.f('uq_system_settings_key'))
    )
    op.create_index(op.f('ix_system_settings_created_at'), 'system_settings', ['created_at'], unique=False)
    op.create_table('user_sessions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=True),
    sa.Column('ip_address', postgresql.INET(), nullable=True),
    sa.Column('user_agent', sa.String(length=500), nullable=True),
    sa.Column('referrer', sa.String(length=500), nullable=True),
    sa.Column('utm', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('is_completed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('furthest_step', sa.Integer(), server_default='0', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_sessions_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_sessions'))
    )
    op.create_index(op.f('ix_user_sessions_created_at'), 'user_sessions', ['created_at'], unique=False)
    op.create_index('ix_user_sessions_user_id_created', 'user_sessions', ['user_id', 'created_at'], unique=False)
    op.create_table('course_categories',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('category_id', sa.BigInteger(), nullable=False),
    sa.Column('is_primary', sa.Boolean(), server_default='false', nullable=False),
    sa.ForeignKeyConstraint(['category_id'], ['categories.id'], name=op.f('fk_course_categories_category_id_categories'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_categories_course_id_courses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('course_id', 'category_id', name=op.f('pk_course_categories'))
    )
    op.create_table('course_media',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('alt_text', sa.String(length=500), nullable=True),
    sa.Column('mime_type', sa.String(length=120), nullable=True),
    sa.Column('file_name', sa.String(length=255), nullable=True),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('display_order', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_media_course_id_courses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_course_media')),
    sa.UniqueConstraint('course_id', 'url', name='uq_course_media_course_id_url')
    )
    op.create_index(op.f('ix_course_media_created_at'), 'course_media', ['created_at'], unique=False)
    op.create_table('course_skills',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('skill_id', sa.BigInteger(), nullable=False),
    sa.Column('confidence', sa.Float(), server_default='1.0', nullable=False),
    sa.Column('is_curated', sa.Boolean(), server_default='false', nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_skills_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['skill_id'], ['skills.id'], name=op.f('fk_course_skills_skill_id_skills'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('course_id', 'skill_id', name=op.f('pk_course_skills'))
    )
    op.create_table('course_tags',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('tag_id', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_tags_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tag_id'], ['tags.id'], name=op.f('fk_course_tags_tag_id_tags'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('course_id', 'tag_id', name=op.f('pk_course_tags'))
    )
    op.create_table('course_view_events',
    sa.Column('course_id', sa.BigInteger(), nullable=True),
    sa.Column('session_id', sa.String(length=64), nullable=True),
    sa.Column('event_type', sa.String(length=32), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_view_events_course_id_courses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_course_view_events'))
    )
    op.create_index(op.f('ix_course_view_events_event_type'), 'course_view_events', ['event_type'], unique=False)
    op.create_index('ix_course_view_events_occurred', 'course_view_events', ['occurred_at'], unique=False)
    op.create_table('questionnaire_answers',
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('question_key', sa.String(length=64), nullable=False),
    sa.Column('question_id', sa.BigInteger(), nullable=True),
    sa.Column('selected_values', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('free_text', sa.Text(), nullable=True),
    sa.Column('numeric_value', sa.Float(), nullable=True),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('time_spent_ms', sa.Integer(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['question_id'], ['questions.id'], name=op.f('fk_questionnaire_answers_question_id_questions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['user_sessions.id'], name=op.f('fk_questionnaire_answers_session_id_user_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_questionnaire_answers')),
    sa.UniqueConstraint('session_id', 'question_key', 'revision', name='uq_answer_session_question_revision')
    )
    op.create_index('ix_answers_question_key', 'questionnaire_answers', ['question_key'], unique=False)
    op.create_index(op.f('ix_questionnaire_answers_created_at'), 'questionnaire_answers', ['created_at'], unique=False)
    op.create_table('recommendation_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=True),
    sa.Column('profile_snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('weights_snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('engine_version', sa.String(length=32), nullable=False),
    sa.Column('embedding_model', sa.String(length=200), nullable=True),
    sa.Column('candidate_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('returned_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('filtered_out_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('used_fallback', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['session_id'], ['user_sessions.id'], name=op.f('fk_recommendation_runs_session_id_user_sessions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_recommendation_runs_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recommendation_runs'))
    )
    op.create_index(op.f('ix_recommendation_runs_created_at'), 'recommendation_runs', ['created_at'], unique=False)
    op.create_index('ix_recommendation_runs_session', 'recommendation_runs', ['session_id', 'created_at'], unique=False)
    op.create_table('schedules',
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('label', sa.String(length=255), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('end_date', sa.Date(), nullable=True),
    sa.Column('start_date_jalali', sa.String(length=32), nullable=True),
    sa.Column('weekdays', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('start_time', sa.String(length=16), nullable=True),
    sa.Column('end_time', sa.String(length=16), nullable=True),
    sa.Column('weekly_hours', sa.Float(), nullable=True),
    sa.Column('delivery_mode', postgresql.ENUM('in_person', 'online', 'hybrid', 'unknown', name='delivery_mode', create_type=False), nullable=True),
    sa.Column('location', sa.String(length=255), nullable=True),
    sa.Column('seats_available', sa.Integer(), nullable=True),
    sa.Column('is_open_for_registration', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('raw_text', sa.Text(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('end_date IS NULL OR start_date IS NULL OR end_date >= start_date', name=op.f('ck_schedules_schedule_dates_ordered')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_schedules_course_id_courses'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_schedules'))
    )
    op.create_index('ix_schedules_course_start', 'schedules', ['course_id', 'start_date'], unique=False)
    op.create_index(op.f('ix_schedules_created_at'), 'schedules', ['created_at'], unique=False)
    op.create_table('sync_item_logs',
    sa.Column('run_id', sa.BigInteger(), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=True),
    sa.Column('wp_post_id', sa.Integer(), nullable=True),
    sa.Column('url', sa.Text(), nullable=True),
    sa.Column('action', sa.String(length=32), nullable=False),
    sa.Column('changed_fields', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('source', postgresql.ENUM('wp_rest', 'wc_rest', 'scrape', name='sync_strategy', create_type=False), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_sync_item_logs_course_id_courses'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['sync_runs.id'], name=op.f('fk_sync_item_logs_run_id_sync_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sync_item_logs'))
    )
    op.create_index(op.f('ix_sync_item_logs_created_at'), 'sync_item_logs', ['created_at'], unique=False)
    op.create_index('ix_sync_item_logs_run_action', 'sync_item_logs', ['run_id', 'action'], unique=False)
    op.create_index('ix_sync_item_logs_wp_post_id', 'sync_item_logs', ['wp_post_id'], unique=False)
    op.create_table('feedback',
    sa.Column('session_id', sa.UUID(), nullable=True),
    sa.Column('user_id', sa.BigInteger(), nullable=True),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('course_id', sa.BigInteger(), nullable=True),
    sa.Column('kind', postgresql.ENUM('relevant', 'not_relevant', 'enrolled', 'rating', 'comment', name='feedback_kind', create_type=False), nullable=False),
    sa.Column('rating', sa.SmallInteger(), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('is_reviewed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('reviewed_by_id', sa.BigInteger(), nullable=True),
    sa.Column('admin_note', sa.Text(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('rating IS NULL OR (rating >= 1 AND rating <= 5)', name=op.f('ck_feedback_rating_in_range')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_feedback_course_id_courses'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], name=op.f('fk_feedback_reviewed_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['recommendation_runs.id'], name=op.f('fk_feedback_run_id_recommendation_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['user_sessions.id'], name=op.f('fk_feedback_session_id_user_sessions'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_feedback_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_feedback'))
    )
    op.create_index('ix_feedback_course_kind', 'feedback', ['course_id', 'kind'], unique=False)
    op.create_index(op.f('ix_feedback_created_at'), 'feedback', ['created_at'], unique=False)
    op.create_table('learning_paths',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('title_fa', sa.String(length=255), nullable=False),
    sa.Column('summary_fa', sa.Text(), nullable=True),
    sa.Column('total_hours', sa.Float(), nullable=True),
    sa.Column('total_cost_toman', sa.Float(), nullable=True),
    sa.Column('estimated_weeks', sa.Float(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['recommendation_runs.id'], name=op.f('fk_learning_paths_run_id_recommendation_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_learning_paths')),
    sa.UniqueConstraint('run_id', name=op.f('uq_learning_paths_run_id'))
    )
    op.create_index(op.f('ix_learning_paths_created_at'), 'learning_paths', ['created_at'], unique=False)
    op.create_table('recommendation_items',
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=False),
    sa.Column('rank', sa.SmallInteger(), nullable=False),
    sa.Column('score', sa.Float(), nullable=False),
    sa.Column('semantic_score', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('content_score', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('rule_score', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('popularity_score', sa.Float(), server_default='0.0', nullable=False),
    sa.Column('reason_codes', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('explanation_fa', sa.Text(), nullable=True),
    sa.Column('explanation_source', sa.String(length=32), server_default='local', nullable=False),
    sa.Column('was_viewed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('was_clicked', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('clicked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('rank >= 1', name=op.f('ck_recommendation_items_rank_positive')),
    sa.CheckConstraint('score >= 0 AND score <= 1', name=op.f('ck_recommendation_items_score_in_unit_range')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_recommendation_items_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['recommendation_runs.id'], name=op.f('fk_recommendation_items_run_id_recommendation_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recommendation_items')),
    sa.UniqueConstraint('run_id', 'course_id', name='uq_recommendation_items_run_id_course_id')
    )
    op.create_index('ix_recommendation_items_course', 'recommendation_items', ['course_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_recommendation_items_created_at'), 'recommendation_items', ['created_at'], unique=False)
    op.create_table('learning_path_steps',
    sa.Column('path_id', sa.BigInteger(), nullable=False),
    sa.Column('step_number', sa.SmallInteger(), nullable=False),
    sa.Column('course_id', sa.BigInteger(), nullable=True),
    sa.Column('title_fa', sa.String(length=255), nullable=False),
    sa.Column('rationale_fa', sa.Text(), nullable=True),
    sa.Column('is_optional', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('estimated_hours', sa.Float(), nullable=True),
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('step_number >= 1', name=op.f('ck_learning_path_steps_step_number_positive')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_learning_path_steps_course_id_courses'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['path_id'], ['learning_paths.id'], name=op.f('fk_learning_path_steps_path_id_learning_paths'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_learning_path_steps')),
    sa.UniqueConstraint('path_id', 'step_number', name='uq_path_steps_path_id_step_number')
    )
    op.create_index(op.f('ix_learning_path_steps_created_at'), 'learning_path_steps', ['created_at'], unique=False)

    # ------------------------------------------------------------------ tuning
    # The trigram index on courses.title_fa is declared on the model and created
    # with that table above; it works because the pg_trgm extension is installed
    # at the top of this function. Only indexes SQLAlchemy cannot express are
    # added here.

    # Partial index for the recommender's hot path: it only ever queries
    # recommendable courses, so indexing the rest wastes space and write time.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_courses_recommendable
        ON courses (popularity_score DESC, difficulty)
        WHERE status = 'active' AND admin_hidden = false AND deleted_at IS NULL
        """
    )

    # Supports the analytics distribution queries, which always filter on
    # question_key within a created_at window.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_answers_key_created
        ON questionnaire_answers (question_key, created_at DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_answers_key_created")
    op.execute("DROP INDEX IF EXISTS ix_courses_recommendable")

    op.drop_index(op.f('ix_learning_path_steps_created_at'), table_name='learning_path_steps')
    op.drop_table('learning_path_steps')
    op.drop_index('ix_recommendation_items_course', table_name='recommendation_items')
    op.drop_index(op.f('ix_recommendation_items_created_at'), table_name='recommendation_items')
    op.drop_table('recommendation_items')
    op.drop_index(op.f('ix_learning_paths_created_at'), table_name='learning_paths')
    op.drop_table('learning_paths')
    op.drop_index('ix_feedback_course_kind', table_name='feedback')
    op.drop_index(op.f('ix_feedback_created_at'), table_name='feedback')
    op.drop_table('feedback')
    op.drop_index(op.f('ix_sync_item_logs_created_at'), table_name='sync_item_logs')
    op.drop_index('ix_sync_item_logs_run_action', table_name='sync_item_logs')
    op.drop_index('ix_sync_item_logs_wp_post_id', table_name='sync_item_logs')
    op.drop_table('sync_item_logs')
    op.drop_index('ix_schedules_course_start', table_name='schedules')
    op.drop_index(op.f('ix_schedules_created_at'), table_name='schedules')
    op.drop_table('schedules')
    op.drop_index(op.f('ix_recommendation_runs_created_at'), table_name='recommendation_runs')
    op.drop_index('ix_recommendation_runs_session', table_name='recommendation_runs')
    op.drop_table('recommendation_runs')
    op.drop_index('ix_answers_question_key', table_name='questionnaire_answers')
    op.drop_index(op.f('ix_questionnaire_answers_created_at'), table_name='questionnaire_answers')
    op.drop_table('questionnaire_answers')
    op.drop_index(op.f('ix_course_view_events_event_type'), table_name='course_view_events')
    op.drop_index('ix_course_view_events_occurred', table_name='course_view_events')
    op.drop_table('course_view_events')
    op.drop_table('course_tags')
    op.drop_table('course_skills')
    op.drop_index(op.f('ix_course_media_created_at'), table_name='course_media')
    op.drop_table('course_media')
    op.drop_table('course_categories')
    op.drop_index(op.f('ix_user_sessions_created_at'), table_name='user_sessions')
    op.drop_index('ix_user_sessions_user_id_created', table_name='user_sessions')
    op.drop_table('user_sessions')
    op.drop_index(op.f('ix_system_settings_created_at'), table_name='system_settings')
    op.drop_table('system_settings')
    op.drop_index(op.f('ix_sync_runs_created_at'), table_name='sync_runs')
    op.drop_index('ix_sync_runs_status_started', table_name='sync_runs')
    op.drop_table('sync_runs')
    op.drop_index(op.f('ix_refresh_tokens_created_at'), table_name='refresh_tokens')
    op.drop_index('ix_refresh_tokens_user_id_revoked', table_name='refresh_tokens')
    op.drop_table('refresh_tokens')
    op.drop_index(op.f('ix_question_options_created_at'), table_name='question_options')
    op.drop_index('ix_question_options_question_order', table_name='question_options')
    op.drop_table('question_options')
    op.drop_index(op.f('ix_courses_content_hash'), table_name='courses')
    op.drop_index(op.f('ix_courses_created_at'), table_name='courses')
    op.drop_index(op.f('ix_courses_last_seen_at'), table_name='courses')
    op.drop_index('ix_courses_price', table_name='courses')
    op.drop_index(op.f('ix_courses_slug'), table_name='courses')
    op.drop_index(op.f('ix_courses_status'), table_name='courses')
    op.drop_index('ix_courses_status_difficulty', table_name='courses')
    op.drop_index('ix_courses_title_trgm', table_name='courses', postgresql_using='gin', postgresql_ops={'title_fa': 'gin_trgm_ops'})
    op.drop_table('courses')
    op.drop_index(op.f('ix_categories_created_at'), table_name='categories')
    op.drop_index('ix_categories_parent_id', table_name='categories')
    op.drop_index(op.f('ix_categories_slug_decoded'), table_name='categories')
    op.drop_table('categories')
    op.drop_index(op.f('ix_users_created_at'), table_name='users')
    op.drop_index(op.f('ix_users_email'), table_name='users')
    op.drop_table('users')
    op.drop_index(op.f('ix_tags_created_at'), table_name='tags')
    op.drop_table('tags')
    op.drop_index(op.f('ix_skills_canonical_id'), table_name='skills')
    op.drop_index(op.f('ix_skills_created_at'), table_name='skills')
    op.drop_table('skills')
    op.drop_index('ix_questions_active_order', table_name='questions')
    op.drop_index(op.f('ix_questions_created_at'), table_name='questions')
    op.drop_table('questions')
    op.drop_index(op.f('ix_departments_created_at'), table_name='departments')
    op.drop_table('departments')

    for type_name, _labels in reversed(ENUM_TYPES):
        postgresql.ENUM(name=type_name).drop(op.get_bind(), checkfirst=True)

    # Extensions are deliberately left in place: they may be shared with other
    # schemas in the same database, and dropping them is not this migration's
    # business.
