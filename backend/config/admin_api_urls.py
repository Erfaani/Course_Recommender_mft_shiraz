"""Aggregates every app's `/api/v1/admin/...` routes.

Split from `api_urls.py` to keep the public/admin surfaces easy to scan
separately, mirroring the previous FastAPI build's `admin.py` +
`admin_content.py` routers (both mounted at the `/admin` prefix).
"""

from __future__ import annotations

from django.urls import path

from catalog.admin_views import AdminCourseDetailView, AdminCourseListView
from recommendations.admin_views import AdminFeedbackDetailView, AdminFeedbackListView
from sync.admin_views import (
    AIInsightsView,
    AnalyticsOverviewView,
    ReindexView,
    RefreshPopularityView,
    SettingsView,
    SyncRunDetailView,
    SyncRunItemsView,
    SyncRunListView,
    TriggerSyncView,
)

urlpatterns = [
    # ------------------------------------------------------------------ sync
    path("sync", TriggerSyncView.as_view()),
    path("sync/runs", SyncRunListView.as_view()),
    path("sync/runs/<int:run_id>", SyncRunDetailView.as_view()),
    path("sync/runs/<int:run_id>/items", SyncRunItemsView.as_view()),
    path("reindex", ReindexView.as_view()),
    # -------------------------------------------------------------- curation
    path("courses", AdminCourseListView.as_view()),
    path("courses/<int:course_id>", AdminCourseDetailView.as_view()),
    # ------------------------------------------------------------- analytics
    path("analytics/overview", AnalyticsOverviewView.as_view()),
    path("analytics/insights", AIInsightsView.as_view()),
    path("analytics/refresh-popularity", RefreshPopularityView.as_view()),
    # -------------------------------------------------------------- feedback
    path("feedback", AdminFeedbackListView.as_view()),
    path("feedback/<int:feedback_id>", AdminFeedbackDetailView.as_view()),
    # -------------------------------------------------------------- settings
    path("settings", SettingsView.as_view()),
]
