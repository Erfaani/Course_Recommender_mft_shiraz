from django.contrib import admin

from sync.models import SyncItemLog, SyncRun, SystemSetting


class SyncItemLogInline(admin.TabularInline):
    model = SyncItemLog
    extra = 0
    can_delete = False
    readonly_fields = [f.name for f in SyncItemLog._meta.fields]
    max_num = 0


@admin.register(SyncRun)
class SyncRunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "strategy",
        "trigger",
        "status",
        "courses_updated",
        "courses_failed",
        "started_at",
        "finished_at",
    )
    list_filter = ("strategy", "trigger", "status")
    readonly_fields = [f.name for f in SyncRun._meta.fields]
    inlines = [SyncItemLogInline]


@admin.register(SystemSetting)
class SystemSettingAdmin(admin.ModelAdmin):
    """Runtime tuning (sync cadence, ranking weights) without a deploy."""

    list_display = ("key", "description", "updated_by")
    search_fields = ("key", "description")
