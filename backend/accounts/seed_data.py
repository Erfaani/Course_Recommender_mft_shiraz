"""Bootstrap administrator seed.

Ported from the previous FastAPI build's `app/db/seeds/run.py`.
"""

from __future__ import annotations

from django.conf import settings

from accounts.models import User
from common.enums import UserRole


def seed_admin() -> bool:
    """Create the bootstrap administrator if absent.

    Returns:
        `True` if an account was created. An existing account is never
        modified — re-seeding must not reset a password an operator has
        changed.
    """
    email = settings.FIRST_ADMIN_EMAIL.strip().lower()
    if User.objects.filter(email=email).exists():
        return False

    user = User.objects.create(
        email=email,
        full_name="مدیر سیستم",
        role=UserRole.ADMIN,
        is_active=True,
        is_email_verified=True,
        is_staff=True,
        is_superuser=True,
    )
    user.set_password(settings.FIRST_ADMIN_PASSWORD)
    user.save(update_fields=["password"])
    return True
