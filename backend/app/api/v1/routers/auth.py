"""Authentication endpoints: register, login, refresh, logout."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.api.v1.schemas import LoginIn, RefreshIn, RegisterIn, TokenOut, UserOut
from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    needs_rehash,
    verify_password,
)
from app.domain.enums import UserRole
from app.models.user import RefreshToken, User, UserSession

router = APIRouter(tags=["auth"])

#: Lockout policy. Deliberately modest: enough to stop credential stuffing,
#: short enough that a forgetful legitimate user is not locked out for long.
MAX_FAILED_LOGINS = 8
LOCKOUT_DURATION = timedelta(minutes=15)


async def _issue_tokens(
    db: DbSession, user: User, request: Request
) -> TokenOut:
    """Mint an access/refresh pair and register the refresh token."""
    access = create_access_token(subject=str(user.public_id), role=user.role)
    plaintext, digest = generate_refresh_token()

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=datetime.now(UTC)
            + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
            user_agent=(request.headers.get("user-agent") or "")[:500] or None,
        )
    )
    await db.flush()

    return TokenOut(
        access_token=access,
        refresh_token=plaintext,
        expires_in=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
    )


@router.post("/auth/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterIn, db: DbSession, request: Request) -> TokenOut:
    """Create an account, optionally claiming an anonymous wizard session."""
    email = payload.email.strip().lower()
    if await db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="این ایمیل قبلاً ثبت شده است.",
        )

    user = User(
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.USER,
    )
    db.add(user)
    await db.flush()

    # Preserve the work a visitor already did before signing up.
    if payload.session_id:
        session = await db.get(UserSession, payload.session_id)
        if session is not None and session.user_id is None:
            session.user_id = user.id

    return await _issue_tokens(db, user, request)


@router.post("/auth/login", response_model=TokenOut)
async def login(payload: LoginIn, db: DbSession, request: Request) -> TokenOut:
    """Exchange credentials for tokens.

    Failures return one generic message regardless of cause, so the endpoint
    cannot be used to enumerate registered email addresses.
    """
    email = payload.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    generic = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="ایمیل یا گذرواژه نادرست است.",
    )

    if user is None:
        # Hash anyway, so a missing account does not answer measurably faster
        # than a wrong password.
        verify_password(payload.password, hash_password("dummy-timing-equaliser"))
        raise generic

    now = datetime.now(UTC)
    if user.locked_until and user.locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="حساب شما موقتاً قفل شده است. بعداً تلاش کنید.",
        )

    if not verify_password(payload.password, user.hashed_password):
        user.failed_login_count += 1
        if user.failed_login_count >= MAX_FAILED_LOGINS:
            user.locked_until = now + LOCKOUT_DURATION
            user.failed_login_count = 0
        await db.flush()
        raise generic

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="حساب شما غیرفعال است."
        )

    # Transparently upgrade the hash if the cost parameters have been raised.
    if user.hashed_password and needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    return await _issue_tokens(db, user, request)


@router.post("/auth/refresh", response_model=TokenOut)
async def refresh(payload: RefreshIn, db: DbSession, request: Request) -> TokenOut:
    """Rotate a refresh token.

    Rotation is single-use. Presenting an already-rotated token indicates theft,
    so the whole chain for that user is revoked rather than just rejecting the
    request.
    """
    digest = hash_refresh_token(payload.refresh_token)
    token = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))

    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="توکن نامعتبر است."
        )

    now = datetime.now(UTC)
    if token.revoked_at is not None:
        # Replay of a rotated token: revoke every live token for this user.
        live = (
            await db.scalars(
                select(RefreshToken).where(
                    RefreshToken.user_id == token.user_id,
                    RefreshToken.revoked_at.is_(None),
                )
            )
        ).all()
        for entry in live:
            entry.revoked_at = now
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نشست شما باطل شد. دوباره وارد شوید.",
        )

    if token.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="توکن منقضی شده است."
        )

    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="کاربر یافت نشد."
        )

    token.revoked_at = now
    tokens = await _issue_tokens(db, user, request)

    replacement = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(tokens.refresh_token))
    )
    if replacement is not None:
        token.replaced_by_id = replacement.id
    await db.flush()
    return tokens


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: RefreshIn, db: DbSession, user: CurrentUser) -> None:
    """Revoke a refresh token, ending that device's session."""
    token = await db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(payload.refresh_token),
            RefreshToken.user_id == user.id,
        )
    )
    if token is not None and token.revoked_at is None:
        token.revoked_at = datetime.now(UTC)
        await db.flush()


@router.get("/auth/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    """Return the authenticated user's profile."""
    return UserOut.model_validate(user)
