"""DRF authentication and role-based permissions.

Ported from the previous FastAPI build's `app/api/deps.py`. One deliberate
simplification versus the old FastAPI dependency pair
(`get_current_user_optional` / `get_current_user`): here, `authenticate()`
**never raises** — a missing, malformed or expired bearer token always
resolves to Django's `AnonymousUser`, exactly like no token at all. Wizard
endpoints (which must work anonymously) simply read `request.user` and treat
`AnonymousUser` as "no user". Endpoints that require a signed-in user use the
`IsAuthenticatedUser` permission below instead, which is where the 401
actually gets raised — DRF's authentication layer answers "who is this?",
its permission layer answers "are they allowed?", and only the second one
should ever reject a request.

Role checks re-read `request.user.role` from the database on every request
(via the `User.objects.get(public_id=...)` lookup in `authenticate()`, not
from the JWT's `role` claim), so a demotion in the admin takes effect
immediately instead of waiting for the token to expire — the same guarantee
the old `require_role()` dependency made.
"""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AnonymousUser
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import BasePermission

from accounts.models import User
from accounts.tokens import AuthError, decode_token
from common.enums import UserRole, role_satisfies

AUTH_REQUIRED_FA = "احراز هویت لازم است."
ACCESS_DENIED_FA = "دسترسی لازم را ندارید."


class JWTAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None

        token = header.removeprefix("Bearer ").strip()
        try:
            payload = decode_token(token, expected_type="access")
            public_id = uuid.UUID(payload["sub"])
        except (AuthError, KeyError, ValueError):
            return None

        try:
            user = User.objects.get(public_id=public_id)
        except User.DoesNotExist:
            return None

        if not user.is_active:
            return None

        return (user, token)

    def authenticate_header(self, request):
        return "Bearer"


class IsAuthenticatedUser(BasePermission):
    """Equivalent of the old `CurrentUser` dependency: rejects `AnonymousUser`."""

    message = AUTH_REQUIRED_FA

    def has_permission(self, request, view) -> bool:
        return bool(request.user) and not isinstance(request.user, AnonymousUser)


def has_role(user, minimum: str) -> bool:
    if not user or isinstance(user, AnonymousUser):
        return False
    return role_satisfies(user.role, minimum)


class HasRole(BasePermission):
    """Base class for `IsEditor`/`IsAdmin` below — subclass and set `minimum`.

    Returns `False` rather than raising even for an anonymous user, so DRF's
    own `APIView.permission_denied()` picks the right status: 401 (via its
    built-in `NotAuthenticated`) when there is no successful authenticator at
    all, 403 (`PermissionDenied`, with our `ACCESS_DENIED_FA` message) only
    when a real, authenticated user simply lacks the required role.
    """

    minimum: str = UserRole.USER
    message = ACCESS_DENIED_FA

    def has_permission(self, request, view) -> bool:
        if isinstance(request.user, AnonymousUser):
            return False
        return has_role(request.user, self.minimum)


class IsEditor(HasRole):
    minimum = UserRole.EDITOR


class IsAdmin(HasRole):
    minimum = UserRole.ADMIN
