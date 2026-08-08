"""Aggregates every app's `/api/v1/...` routes.

Filled in incrementally as each app's DRF views are ported (accounts →
auth/*, catalog → courses/categories, questionnaire → questionnaire/
sessions/answers, recommendations → recommendations/feedback/events,
sync → admin/sync/*). Placeholder until then so `manage.py check` and the
model/migration work can proceed independently of the API layer.
"""

from __future__ import annotations

from django.urls import include, path

from common.views import labels

urlpatterns = [
    path("", include("accounts.urls")),
    path("", include("catalog.urls")),
    path("", include("questionnaire.urls")),
    path("", include("recommendations.urls")),
    path("admin/", include("config.admin_api_urls")),
    path("labels", labels),
]
