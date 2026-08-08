"""Idempotent baseline seeding, invoked on every container start.

Ported from the previous FastAPI build's `app/db/seeds/run.py`. Creates the
questionnaire, the bootstrap administrator and the department taxonomy.
Every step is safe to re-run, so a redeploy never needs manual follow-up.
"""

from __future__ import annotations

import structlog
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.seed_data import seed_admin
from catalog.seed_data import seed_departments
from questionnaire.seed_data import seed_questionnaire

logger = structlog.get_logger(__name__)


class Command(BaseCommand):
    help = "Seed the questionnaire, department taxonomy and bootstrap admin account."

    @transaction.atomic
    def handle(self, *args, **options):
        questions = seed_questionnaire()
        departments = seed_departments()
        admin_created = seed_admin()

        logger.info(
            "seed.completed",
            questions=questions,
            departments_created=departments,
            admin_created=admin_created,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {questions} questions, {departments} new departments, "
                f"admin_created={admin_created}"
            )
        )
        if admin_created and settings.ENVIRONMENT != "production":
            logger.warning(
                "seed.admin_default_credentials",
                email=settings.FIRST_ADMIN_EMAIL,
                hint="Change FIRST_ADMIN_PASSWORD before exposing this deployment.",
            )
