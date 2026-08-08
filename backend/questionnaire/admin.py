from django.contrib import admin

from questionnaire.models import Question, QuestionOption


class QuestionOptionInline(admin.TabularInline):
    model = QuestionOption
    extra = 0


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    """Primary way for institute staff to add/reword a wizard step with no deploy."""

    list_display = ("key", "type", "display_order", "is_required", "is_active")
    list_filter = ("type", "is_required", "is_active")
    search_fields = ("key", "text_fa")
    inlines = [QuestionOptionInline]
