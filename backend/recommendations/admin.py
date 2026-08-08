from django.contrib import admin

from recommendations.models import Feedback, LearningPath, RecommendationRun


@admin.register(RecommendationRun)
class RecommendationRunAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "returned_count", "used_fallback", "created_at")
    list_filter = ("used_fallback",)
    readonly_fields = [f.name for f in RecommendationRun._meta.fields]


@admin.register(LearningPath)
class LearningPathAdmin(admin.ModelAdmin):
    list_display = ("title_fa", "run", "total_hours", "estimated_weeks")
    readonly_fields = [f.name for f in LearningPath._meta.fields]


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    """Staff moderation queue for user feedback."""

    list_display = ("kind", "course", "rating", "is_reviewed", "created_at")
    list_filter = ("kind", "is_reviewed")
    search_fields = ("comment",)
    fields = ("kind", "course", "rating", "comment", "is_reviewed", "reviewed_by", "admin_note")
    readonly_fields = ("kind", "course", "rating", "comment")
