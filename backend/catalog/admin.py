from django.contrib import admin

from catalog.models import Category, Course, CourseMedia, Department, Schedule, Skill, Tag


class ScheduleInline(admin.TabularInline):
    model = Schedule
    extra = 0


class CourseMediaInline(admin.TabularInline):
    model = CourseMedia
    extra = 0


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    """Staff curation surface.

    Fields edited here should be added to `curated_fields` by the save flow
    (wired in the DRF admin endpoint, not here) so a later sync run does not
    silently overwrite a human correction — see `sync/synchronizer.py`.
    """

    list_display = (
        "title_fa",
        "status",
        "difficulty",
        "delivery_mode",
        "price_toman",
        "is_curated",
        "admin_hidden",
        "last_seen_at",
    )
    list_filter = ("status", "difficulty", "delivery_mode", "is_curated", "admin_hidden")
    search_fields = ("title_fa", "title_en", "slug", "wp_post_id")
    readonly_fields = (
        "wp_post_id",
        "content_hash",
        "raw_payload",
        "embedding_model",
        "embedding_hash",
        "embedded_at",
        "created_at",
        "updated_at",
    )
    inlines = [ScheduleInline, CourseMediaInline]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name_fa", "slug", "display_order")
    search_fields = ("name_fa", "name_en", "slug")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name_fa", "slug", "department", "is_archive_bucket", "is_visible")
    list_filter = ("is_archive_bucket", "is_visible", "department")
    search_fields = ("name_fa", "name_en", "slug")


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    list_display = ("name_fa", "slug", "canonical", "demand_weight")
    search_fields = ("name_fa", "name_en", "slug")


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name_fa", "slug")
    search_fields = ("name_fa", "slug")
