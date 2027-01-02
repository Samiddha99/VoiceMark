"""The tables of a feedback app in the Django admin panel. Responses can be read there, not changed."""
from django import forms
from django.contrib import admin
from django.utils.html import format_html_join

from core import schema as sc
from core.admin import EditableDates, ReadOnlyAdmin


def register_feedback(models):
    class FormChecks(forms.ModelForm):
        class Meta:
            model = models.FeedbackForm
            fields = "__all__"

        def clean_schema(self):
            return sc.clean_schema(self.cleaned_data["schema"])

    class CourseInline(admin.TabularInline):
        model = getattr(models, "TaughtCourse", None)
        extra = 0
        autocomplete_fields = ["faculty"]

    @admin.register(models.FeedbackForm)
    class FeedbackFormAdmin(EditableDates, admin.ModelAdmin):
        form = FormChecks
        list_display = ["title", "academic_year", "audience_text", "institute", "status", "opens_on", "closes_on", "created_by"]
        list_filter = ["status", "academic_year", "department", "institute"]
        search_fields = ["title", "academic_year"]
        readonly_fields = ["created_by", "updated_by"]
        inlines = [CourseInline] if hasattr(models, "TaughtCourse") else []

        def has_add_permission(self, request):
            return False  # forms are made in the portal, which also fills in the questions

    @admin.register(models.Participation)
    class ParticipationAdmin(EditableDates, admin.ModelAdmin):
        """Who has answered. It does not say which response is whose."""

        list_display = ["user", "form", "submitted"]
        list_filter = ["submitted", "form__academic_year"]
        list_select_related = ["user", "form"]
        search_fields = ["user__full_name", "user__roll_no", "user__email"]
        fields = ["user", "form", "target", "submitted"]

    @admin.register(models.Response)
    class ResponseAdmin(EditableDates, admin.ModelAdmin):
        list_display = ["form", "is_anonymous", "department", "submitted_on"]
        list_filter = ["is_anonymous", "form__academic_year", "department"]
        list_select_related = ["form", "department"]
        fields = ["form", "respondent", "is_anonymous", "department", "submitted_on", "person", "answered"]
        readonly_fields = ["person", "answered"]

        @admin.display(description="details of the person")
        def person(self, obj):
            return format_html_join("", "{}: {}<br>", ((k.replace("_", " ").capitalize(), v) for k, v in obj.details.items() if v)) or "Anonymous"

        @admin.display(description="answers")
        def answered(self, obj):
            return format_html_join("", '<p><strong>{}</strong><br><span style="white-space:pre-line">{}</span></p>', (
                (field["label"], sc.as_text(field, obj.answers.get(field["id"])) or "Not answered") for _, field in sc.iter_fields(obj.schema_snapshot)))
