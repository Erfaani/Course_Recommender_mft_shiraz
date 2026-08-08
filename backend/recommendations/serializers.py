"""Recommendation/feedback/event wire contracts.

Ported from the previous FastAPI build's `app/api/v1/schemas.py`
(recommendation + feedback sections).
"""

from __future__ import annotations

from rest_framework import serializers


class RecommendationRequestSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    top_n = serializers.IntegerField(min_value=1, max_value=20, required=False, allow_null=True)
    include_learning_path = serializers.BooleanField(default=True)
    force_refresh = serializers.BooleanField(default=False)


class FeedbackSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    run_id = serializers.UUIDField(required=False, allow_null=True)
    course_id = serializers.IntegerField(required=False, allow_null=True)
    kind = serializers.CharField()
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False, allow_null=True)
    comment = serializers.CharField(max_length=4000, required=False, allow_null=True, allow_blank=True)


class EventSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    course_id = serializers.IntegerField(required=False, allow_null=True)
    event_type = serializers.CharField(min_length=1, max_length=32)
    context = serializers.JSONField(default=dict)
