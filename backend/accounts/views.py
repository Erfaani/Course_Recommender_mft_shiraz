"""Authentication endpoints: register, login, refresh, logout, me.

Ported from the previous FastAPI build's `app/api/v1/routers/auth.py`. Login
failures return one generic message regardless of cause (wrong password vs.
unknown email), so the endpoint cannot be used to enumerate registered
addresses, and a lookup is still hashed for a nonexistent user so a missing
account does not answer measurably faster than a wrong password.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import IsAuthenticatedUser
from accounts.models import RefreshToken, User, UserSession
from accounts.serializers import (
    LoginSerializer,
    RefreshSerializer,
    RegisterSerializer,
    TokenSerializer,
    UserSerializer,
)
from accounts.tokens import create_access_token, generate_refresh_token, hash_refresh_token
from common.enums import UserRole

#: Lockout policy. Deliberately modest: enough to stop credential stuffing,
#: short enough that a forgetful legitimate user is not locked out for long.
MAX_FAILED_LOGINS = 8
LOCKOUT_DURATION = timedelta(minutes=15)

WRONG_CREDENTIALS_FA = "ایمیل یا گذرواژه نادرست است."


def _issue_tokens(user: User, request) -> dict:
    """Mint an access/refresh pair and register the refresh token."""
    access = create_access_token(subject=str(user.public_id), role=user.role)
    plaintext, digest = generate_refresh_token()

    RefreshToken.objects.create(
        user=user,
        token_hash=digest,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        user_agent=(request.headers.get("user-agent") or "")[:500] or None,
    )

    return {
        "access_token": access,
        "refresh_token": plaintext,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_TTL_MINUTES * 60,
    }


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @transaction.atomic
    def post(self, request):
        payload = RegisterSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        email = data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            return Response(
                {"detail": "این ایمیل قبلاً ثبت شده است."}, status=status.HTTP_409_CONFLICT
            )

        user = User.objects.create(
            email=email,
            password=make_password(data["password"]),
            full_name=data.get("full_name"),
            role=UserRole.USER,
        )

        # Preserve the work a visitor already did before signing up.
        session_id = data.get("session_id")
        if session_id:
            UserSession.objects.filter(id=session_id, user__isnull=True).update(user=user)

        tokens = _issue_tokens(user, request)
        return Response(TokenSerializer(tokens).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @transaction.atomic
    def post(self, request):
        payload = LoginSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        email = data["email"].strip().lower()
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            # Hash anyway, so a missing account does not answer measurably
            # faster than a wrong password.
            check_password(data["password"], make_password("dummy-timing-equaliser"))
            return Response({"detail": WRONG_CREDENTIALS_FA}, status=status.HTTP_401_UNAUTHORIZED)

        now = datetime.now(timezone.utc)
        if user.locked_until and user.locked_until > now:
            return Response(
                {"detail": "حساب شما موقتاً قفل شده است. بعداً تلاش کنید."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # `user.check_password` transparently re-hashes and saves if the
        # stored digest uses outdated Argon2 cost parameters.
        if not user.check_password(data["password"]):
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILED_LOGINS:
                user.locked_until = now + LOCKOUT_DURATION
                user.failed_login_count = 0
            user.save(update_fields=["failed_login_count", "locked_until"])
            return Response({"detail": WRONG_CREDENTIALS_FA}, status=status.HTTP_401_UNAUTHORIZED)

        if not user.is_active:
            return Response(
                {"detail": "حساب شما غیرفعال است."}, status=status.HTTP_403_FORBIDDEN
            )

        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        user.save(update_fields=["failed_login_count", "locked_until", "last_login_at"])

        tokens = _issue_tokens(user, request)
        return Response(TokenSerializer(tokens).data)


class RefreshView(APIView):
    """Rotate a refresh token.

    Rotation is single-use. Presenting an already-rotated token indicates
    theft, so the whole chain for that user is revoked rather than just
    rejecting the request.
    """

    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        payload = RefreshSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        digest = hash_refresh_token(payload.validated_data["refresh_token"])

        token = RefreshToken.objects.select_for_update().filter(token_hash=digest).first()
        if token is None:
            return Response({"detail": "توکن نامعتبر است."}, status=status.HTTP_401_UNAUTHORIZED)

        now = datetime.now(timezone.utc)
        if token.revoked_at is not None:
            RefreshToken.objects.filter(user_id=token.user_id, revoked_at__isnull=True).update(
                revoked_at=now
            )
            return Response(
                {"detail": "نشست شما باطل شد. دوباره وارد شوید."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if token.expires_at <= now:
            return Response({"detail": "توکن منقضی شده است."}, status=status.HTTP_401_UNAUTHORIZED)

        try:
            user = User.objects.get(pk=token.user_id)
        except User.DoesNotExist:
            return Response({"detail": "کاربر یافت نشد."}, status=status.HTTP_401_UNAUTHORIZED)
        if not user.is_active:
            return Response({"detail": "کاربر یافت نشد."}, status=status.HTTP_401_UNAUTHORIZED)

        token.revoked_at = now
        tokens = _issue_tokens(user, request)

        replacement = RefreshToken.objects.filter(
            token_hash=hash_refresh_token(tokens["refresh_token"])
        ).first()
        if replacement is not None:
            token.replaced_by = replacement
        token.save(update_fields=["revoked_at", "replaced_by"])

        return Response(TokenSerializer(tokens).data)


class LogoutView(APIView):
    """Revoke a refresh token, ending that device's session."""

    permission_classes = [IsAuthenticatedUser]

    def post(self, request):
        payload = RefreshSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        digest = hash_refresh_token(payload.validated_data["refresh_token"])

        RefreshToken.objects.filter(
            token_hash=digest, user=request.user, revoked_at__isnull=True
        ).update(revoked_at=datetime.now(timezone.utc))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
