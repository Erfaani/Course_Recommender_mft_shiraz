"""Embedding index maintenance.

Re-embedding is the most expensive step in the whole sync, so it is skipped
aggressively: a course is re-encoded only when the text that *would be* embedded
has actually changed, tracked by ``Course.embedding_hash``. A cosmetic upstream
edit therefore costs nothing here.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.session import session_scope
from app.domain.enums import CourseStatus
from app.models.course import Course
from app.nlp.embeddings import (
    CourseEmbeddingInput,
    get_embedding_backend,
)
from app.nlp.vector_store import get_vector_store
from app.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

logger = structlog.get_logger(__name__)


def build_embedding_input(course: Course) -> CourseEmbeddingInput:
    """Assemble the text that represents a course semantically."""
    return CourseEmbeddingInput(
        title=course.title_fa,
        summary=course.summary,
        description=course.description_text,
        keywords=course.keywords or [],
        objectives=course.learning_objectives or [],
        categories=[
            c.name_fa
            for c in course.categories
            if c.name_fa not in NON_SUBJECT_CATEGORY_NAMES
        ],
        skills=[s.name_fa for s in course.skills],
    )


def _metadata_for(course: Course) -> dict[str, object]:
    """Vector-store metadata, kept to filterable scalars only."""
    price = course.effective_price
    return {
        "course_id": course.id,
        "slug": course.slug,
        "status": course.status.value,
        "difficulty": course.difficulty.value,
        "delivery_mode": course.delivery_mode.value,
        "price_toman": int(price) if price is not None else -1,
        "admin_hidden": course.admin_hidden,
        "categories": [c.name_fa for c in course.categories],
    }


async def index_courses(
    session: AsyncSession, *, force: bool = False, batch_size: int = 32
) -> int:
    """Embed and index active courses whose embedding is missing or stale.

    Args:
        force: Re-embed everything, ignoring the stored hash. Required after an
            ``EMBEDDING_MODEL`` change, since vectors from different models are
            not comparable.

    Returns:
        Number of courses embedded.
    """
    backend = get_embedding_backend()
    store = get_vector_store()

    courses = list(
        (
            await session.scalars(
                select(Course)
                .where(
                    Course.status == CourseStatus.ACTIVE,
                    Course.deleted_at.is_(None),
                )
                .options(
                    selectinload(Course.categories), selectinload(Course.skills)
                )
            )
        ).unique().all()
    )

    pending: list[tuple[Course, CourseEmbeddingInput, str]] = []
    for course in courses:
        payload = build_embedding_input(course)
        digest = payload.content_hash()
        model_changed = course.embedding_model != backend.model_name
        if force or model_changed or course.embedding_hash != digest:
            pending.append((course, payload, digest))

    if not pending:
        logger.info("indexing.up_to_date", total=len(courses))
        return 0

    embedded = 0
    now = datetime.now(UTC)

    for start in range(0, len(pending), batch_size):
        chunk = pending[start : start + batch_size]
        texts = [payload.to_text() for _, payload, _ in chunk]
        vectors = backend.encode(texts, is_query=False)

        store.upsert(
            [course.id for course, _, _ in chunk],
            vectors,
            [_metadata_for(course) for course, _, _ in chunk],
        )
        for (course, _, digest), _vector in zip(chunk, vectors, strict=True):
            course.embedding_hash = digest
            course.embedding_model = backend.model_name
            course.embedded_at = now
        embedded += len(chunk)
        await session.flush()
        logger.info("indexing.batch", embedded=embedded, total=len(pending))

    # Drop vectors for courses that are no longer recommendable, so a hidden or
    # archived course cannot surface through semantic retrieval.
    stale_ids = list(
        (
            await session.scalars(
                select(Course.id).where(
                    (Course.status != CourseStatus.ACTIVE)
                    | (Course.deleted_at.is_not(None))
                    | (Course.admin_hidden.is_(True))
                )
            )
        ).all()
    )
    if stale_ids:
        store.delete(stale_ids)

    logger.info("indexing.completed", embedded=embedded, removed=len(stale_ids))
    return embedded


async def reindex_all() -> int:
    """Full re-index, for use as a background task."""
    async with session_scope() as session:
        return await index_courses(session, force=True)
