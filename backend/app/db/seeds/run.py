"""Idempotent baseline seeding, invoked on every container start.

Creates the questionnaire, the bootstrap administrator and the department
taxonomy. Every step is safe to re-run, so a redeploy never needs manual
follow-up.
"""

from __future__ import annotations

import asyncio

import structlog
from sqlalchemy import select

from app.core.config import settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.seeds.questionnaire import seed_questionnaire
from app.db.session import dispose_engine, session_scope
from app.domain.enums import UserRole
from app.models.course import Department
from app.models.user import User

logger = structlog.get_logger(__name__)

#: Platform-side departments, layered over the institute's flat WooCommerce
#: categories to give reporting a usable grouping.
DEPARTMENTS: list[dict[str, str | int]] = [
    {"slug": "it", "name_fa": "کامپیوتر و فناوری اطلاعات", "name_en": "IT", "display_order": 1},
    {"slug": "accounting", "name_fa": "حسابداری و مالی", "name_en": "Accounting", "display_order": 2},
    {"slug": "design", "name_fa": "گرافیک و طراحی", "name_en": "Design", "display_order": 3},
    {"slug": "languages", "name_fa": "زبان‌های خارجی", "name_en": "Languages", "display_order": 4},
    {"slug": "media", "name_fa": "عکاسی و سینما", "name_en": "Media", "display_order": 5},
    {"slug": "business", "name_fa": "مدیریت و کسب‌وکار", "name_en": "Business", "display_order": 6},
    {"slug": "arts", "name_fa": "هنر و صنایع دستی", "name_en": "Arts", "display_order": 7},
    {"slug": "soft-skills", "name_fa": "مهارت‌های فردی", "name_en": "Soft Skills", "display_order": 8},
]


async def seed_departments(session) -> int:
    """Insert missing departments, leaving existing rows untouched."""
    created = 0
    for entry in DEPARTMENTS:
        exists = await session.scalar(
            select(Department).where(Department.slug == entry["slug"])
        )
        if exists is None:
            session.add(Department(**entry))
            created += 1
    await session.flush()
    return created


async def seed_admin(session) -> bool:
    """Create the bootstrap administrator if absent.

    Returns:
        ``True`` if an account was created. An existing account is never
        modified — re-seeding must not reset a password an operator has changed.
    """
    email = settings.FIRST_ADMIN_EMAIL.strip().lower()
    if await session.scalar(select(User).where(User.email == email)):
        return False

    session.add(
        User(
            email=email,
            hashed_password=hash_password(settings.FIRST_ADMIN_PASSWORD),
            full_name="مدیر سیستم",
            role=UserRole.ADMIN,
            is_active=True,
            is_email_verified=True,
        )
    )
    await session.flush()
    return True


async def main() -> None:
    configure_logging()
    async with session_scope() as session:
        questions = await seed_questionnaire(session)
        departments = await seed_departments(session)
        admin_created = await seed_admin(session)

    logger.info(
        "seed.completed",
        questions=questions,
        departments_created=departments,
        admin_created=admin_created,
    )
    if admin_created and settings.ENVIRONMENT != "production":
        logger.warning(
            "seed.admin_default_credentials",
            email=settings.FIRST_ADMIN_EMAIL,
            hint="Change FIRST_ADMIN_PASSWORD before exposing this deployment.",
        )
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
