"""Recommendation/feedback/event wire contracts.

Ported from the previous FastAPI build's `app/api/v1/schemas.py`
(recommendation + feedback sections).
"""

from __future__ import annotations

import json
from dataclasses import asdict

from rest_framework import serializers

from catalog.serializers import CourseCardSerializer
from common.enums import FeedbackKind
from engine.recommender.learning_path import LearningPathPlan


class RecommendationRequestSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    top_n = serializers.IntegerField(min_value=1, max_value=20, required=False, allow_null=True)
    include_learning_path = serializers.BooleanField(default=True)
    force_refresh = serializers.BooleanField(default=False)


class FeedbackSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    run_id = serializers.UUIDField(required=False, allow_null=True)
    course_id = serializers.IntegerField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=FeedbackKind.choices)
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False, allow_null=True)
    comment = serializers.CharField(max_length=4000, required=False, allow_null=True, allow_blank=True)


class EventSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    course_id = serializers.IntegerField(required=False, allow_null=True)
    event_type = serializers.CharField(min_length=1, max_length=32)
    context = serializers.DictField(default=dict)

    def validate_context(self, value: dict) -> dict:
        # Analytics detail, not storage: a few short fields at most.
        if len(json.dumps(value, ensure_ascii=False)) > 2000:
            raise serializers.ValidationError("context is too large")
        return value


def serialize_path(plan: LearningPathPlan) -> dict:
    """One roadmap for the API.

    ``steps`` stays a flat list, as it always was; phases reference steps by
    number so a client can ignore them.
    """

    def card(course) -> dict | None:
        return CourseCardSerializer(course).data if course is not None else None

    return {
        "title_fa": plan.title_fa,
        "summary_fa": plan.summary_fa,
        "interest": plan.interest,
        "start_level_fa": plan.start_level_fa,
        "target_fa": plan.target_fa,
        "progression_fa": plan.progression_fa,
        "weekly_plan_fa": plan.weekly_plan_fa,
        "notes_fa": plan.notes_fa,
        "disclaimer_fa": plan.disclaimer_fa,
        "total_hours": plan.total_hours,
        "total_cost_toman": (
            int(plan.total_cost_toman) if plan.total_cost_toman is not None else None
        ),
        "estimated_weeks": plan.estimated_weeks,
        "phases": [asdict(phase) for phase in plan.phases],
        "steps": [
            {
                "step_number": step.step_number,
                "phase_number": step.phase_number,
                "title_fa": step.title_fa,
                "skill_fa": step.skill_fa,
                "rationale_fa": step.rationale_fa,
                "estimated_hours": step.estimated_hours,
                "is_optional": step.is_optional,
                "over_budget": step.over_budget,
                "shared_with_fa": step.shared_with_fa,
                "requirements": [asdict(r) for r in step.requirements],
                "alternatives": [card(c) for c in step.alternatives],
                "course": card(step.course),
            }
            for step in plan.steps
        ],
        "gaps": [asdict(gap) for gap in plan.gaps],
        "assumed_skills": [
            {"name_fa": a.name_fa, "basis": a.basis, "course": card(a.course)}
            for a in plan.assumed
        ],
        "next_courses": [card(c) for c in plan.next_courses],
        "bundles": [card(c) for c in plan.bundles],
    }
