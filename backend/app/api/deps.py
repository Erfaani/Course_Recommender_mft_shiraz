"""FastAPI dependencies: database sessions, authentication, authorisation."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthError, decode_token, role_satisfies
from app.db.session import get_db
from app.domain.enums import UserRole
from app.models.user import User, UserSession

DbSession = Annotated[AsyncSession, Depends(get_db)]

# auto_error=False so endpoints can be optionally authenticated: the wizard must
# work for anonymous visitors, while still recognising a signed-in user.
_bearer = HTTPBearer(auto_error=False)
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def get_current_user_optional(
    db: DbSession, credentials: BearerCredentials
) -> User | None:
    """Resolve the authenticated user, or ``None`` for an anonymous request."""
    if credentials is None:
        return None
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except AuthError:
        # An invalid token on an optional-auth endpoint is treated as anonymous
        # rather than an error, so an expired tab does not break the wizard.
        return None

    try:
        public_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        return None

    user = await db.scalar(select(User).where(User.public_id == public_id))
    return user if user and user.is_active else None


CurrentUserOptional = Annotated[User | None, Depends(get_current_user_optional)]


async def get_current_user(
    db: DbSession, credentials: BearerCredentials
) -> User:
    """Require an authenticated, active user."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="احراز هویت لازم است.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
        public_id = uuid.UUID(payload["sub"])
    except (AuthError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="توکن نامعتبر است.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = await db.scalar(select(User).where(User.public_id == public_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="کاربر یافت نشد."
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(minimum: UserRole) -> Callable[..., object]:
    """Build a dependency enforcing a minimum role.

    Authorisation is re-checked against the *database* role rather than trusting
    the role claim in the token, so a demotion takes effect immediately instead
    of at token expiry.
    """

    async def dependency(user: CurrentUser) -> User:
        if not role_satisfies(user.role, minimum):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="دسترسی لازم را ندارید.",
            )
        return user

    return dependency


RequireAdmin = Annotated[User, Depends(require_role(UserRole.ADMIN))]
RequireEditor = Annotated[User, Depends(require_role(UserRole.EDITOR))]


async def resolve_session(
    db: DbSession,
    request: Request,
    user: CurrentUserOptional,
    x_session_id: Annotated[str | None, Header(alias="X-Session-Id")] = None,
) -> UserSession:
    """Fetch or create the wizard session for this request.

    Anonymous visitors are identified solely by the ``X-Session-Id`` header. When
    absent or unknown, a fresh session is created so the wizard is usable with no
    account and no cookie.
    """
    session: UserSession | None = None
    if x_session_id:
        try:
            session = await db.get(UserSession, uuid.UUID(x_session_id))
        except ValueError:
            session = None

    if session is None:
        session = UserSession(
            user_id=user.id if user else None,
            ip_address=_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:500] or None,
            referrer=(request.headers.get("referer") or "")[:500] or None,
        )
        db.add(session)
        await db.flush()
    elif user and session.user_id is None:
        # A visitor who signed in mid-wizard: claim the anonymous session so
        # their answers and results survive registration.
        session.user_id = user.id

    return session


SessionDep = Annotated[UserSession, Depends(resolve_session)]


def _client_ip(request: Request) -> str | None:
    """Best-effort client IP, honouring a single reverse-proxy hop.

    Only the first ``X-Forwarded-For`` entry is used, and only because Nginx sets
    it in this deployment; a client-supplied header is otherwise untrustworthy.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        candidate = forwarded.split(",")[0].strip()
        if candidate:
            return candidate
    return request.client.host if request.client else None
