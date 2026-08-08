"""Auth wire contracts.

Ported from the previous FastAPI build's `app/api/v1/schemas.py` (the auth
section). Kept as separate input/output serializers, matching the old
Pydantic split between request and response models.
"""

from __future__ import annotations

from rest_framework import serializers

from accounts.models import User


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(min_length=3, max_length=320)
    password = serializers.CharField(min_length=8, max_length=200, trim_whitespace=False)


class RegisterSerializer(LoginSerializer):
    full_name = serializers.CharField(max_length=255, required=False, allow_null=True)
    # Claims an anonymous wizard session, preserving answers on sign-up.
    session_id = serializers.UUIDField(required=False, allow_null=True)


class RefreshSerializer(serializers.Serializer):
    refresh_token = serializers.CharField(min_length=16, max_length=512)


class TokenSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    refresh_token = serializers.CharField()
    token_type = serializers.CharField(default="bearer")
    expires_in = serializers.IntegerField()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["public_id", "email", "full_name", "role", "is_active"]
