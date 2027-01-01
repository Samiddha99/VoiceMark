"""Self-appraisal tables in the Django admin panel."""
from django import forms
from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from core import schema as sc
from core.admin import ReadOnlyAdmin
from self_appraisal import sample_form
from self_appraisal.models import AppraisalCycle, Attachment, Review, Submission


class CycleAdminForm(forms.ModelForm):
    class Meta:
        model = AppraisalCycle
        fields = "__all__"

    def clean_schema(self):
        return sc.clean_schema(self.cleaned_data["schema"])

    def clean_stages(self):
        return sample_form.clean_stages(self.cleaned_data["stages"])

    def clean(self):
        data = super().clean()
        if data.get("opens_on") and data.get("closes_on") and data["closes_on"] < data["opens_on"]:
            self.add_error("closes_on", "The last date is before the opening date.")
        organization, institutes = data.get("organization"), data.get("institutes")
        if organization and institutes:
            if any(i.organization_id != organization.pk for i in institutes):
                self.add_error("institutes", "Choose institutes of this organisation.")
            elif taken := AppraisalCycle.already_asked(organization, data.get("academic_year"), institutes, self.instance.pk):
                self.add_error("institutes", f"Already in another appraisal of the year: {', '.join(i.short_name for i in taken)}.")
        return data


@admin.register(AppraisalCycle)
class CycleAdmin(admin.ModelAdmin):
    form = CycleAdminForm
    filter_horizontal = ["institutes"]
    list_display = ["academic_year", "title", "organization", "institutes_text", "status", "opens_on", "closes_on"]
    list_filter = ["status", "organization", "academic_year"]
    search_fields = ["academic_year", "title"]
    readonly_fields = ["questions", "created_by", "created_at", "updated_at", "published_at"]
    fieldsets = [
        (None, {"fields": ["organization", "institutes", "academic_year", "title", "instructions"]}),
        ("Dates and rules", {"fields": ["status", "opens_on", "closes_on", "allow_late", "share_remarks"],
                             "description": "Changing the status here does not notify anyone. Publish from the portal to notify faculty."}),
        ("Questions on the form", {"fields": ["questions"]}),
        ("Form as data", {"classes": ["collapse"], "fields": ["schema", "stages"],
                          "description": "The form editor in the portal is the easier way to change the questions."}),
        ("Record", {"fields": ["created_by", "created_at", "updated_at", "published_at"]}),
    ]

    def get_changeform_initial_data(self, request):
        return {"schema": sample_form.default_schema(), "stages": sample_form.default_stages(), "organization": request.user.organization_id}

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        if obj.status == AppraisalCycle.Status.PUBLISHED and not obj.published_at:
            obj.published_at = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.display(description="questions")
    def questions(self, obj):
        return format_html_join("", "<p><strong>{}</strong><br>{}</p>", (
            (s["title"], format_html_join("", "{} ({})<br>", ((f["label"], sc.FIELD_TYPES[f["type"]]) for f in s["fields"])))
            for s in obj.schema.get("sections", []))) or "-"


class ReviewInline(admin.StackedInline):
    model = Review
    extra = 0
    fields = ["stage", "remark", "signed_name", "signed_on", "revision", "on_behalf", "recorded_by"]
    readonly_fields = ["recorded_by"]


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0
    fields = readonly_fields = ["name", "section_id", "file", "size", "uploaded_at"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    """Answers belong to the person who gave them: they can be read here, not rewritten."""

    list_display = ["user", "cycle", "status", "completion", "is_late", "submitted_at"]
    list_filter = ["status", "is_late", "cycle__academic_year", "cycle__organization"]
    list_select_related = ["user", "cycle"]
    search_fields = ["user__full_name", "user__email", "user__employee_code"]
    date_hierarchy = "submitted_at"
    inlines = [ReviewInline, AttachmentInline]
    readonly_fields = ["cycle", "user", "completion", "revision", "created_at", "saved_at", "submitted_at", "returned_at",
                       "completed_at", "submitted_details", "submitted_answers"]
    fieldsets = [
        (None, {"fields": ["user", "cycle", "status", "is_late", "return_reason"],
                "description": "Changing the status here does not notify anyone. Return or complete a form from the portal."}),
        ("Answers", {"fields": ["submitted_details", "submitted_answers"]}),
        ("Record", {"classes": ["collapse"], "fields": ["completion", "revision", "created_at", "saved_at", "submitted_at",
                                                      "returned_at", "completed_at"]}),
    ]

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if obj.is_viewable:  # keep the promise that a submitted form is frozen
            obj.schema_snapshot = obj.schema_snapshot or obj.cycle.schema
            obj.profile_snapshot = obj.profile_snapshot or obj.user.profile_snapshot()
            obj.submitted_at = obj.submitted_at or timezone.now()
            obj.revision = obj.revision or 1
        if obj.status == Submission.Status.COMPLETED:
            obj.completed_at = obj.completed_at or timezone.now()
        else:
            obj.completed_at = None
        super().save_model(request, obj, form, change)

    @admin.display(description="details of the person")
    def submitted_details(self, obj):
        return format_html_join("", "{}: {}<br>", ((k.replace("_", " ").capitalize(), v) for k, v in obj.profile.items() if v))

    @admin.display(description="answers")
    def submitted_answers(self, obj):
        if not obj.is_viewable:
            return "Private until the form is submitted."

        def answer(item):
            return format_html('<p><strong>{}</strong><br><span style="white-space:pre-line">{}</span></p>', item["label"],
                               sc.as_text(item["field"], item["value"]) or "Not answered")

        return format_html_join("", "<h3>{}. {}</h3>{}", (
            (s["number"], s["title"], format_html_join("", "{}", ((answer(i),) for i in s["items"])))
            for s in sc.readable(obj.schema, obj.answers)))


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ["submission", "stage", "signed_name", "signed_on", "on_behalf"]
    list_filter = ["stage", "submission__cycle__academic_year", "submission__cycle__organization"]
    search_fields = ["submission__user__full_name", "signed_name", "remark"]
    autocomplete_fields = ["submission"]
    readonly_fields = ["recorded_by", "updated_at"]

    def save_model(self, request, obj, form, change):
        obj.recorded_by = obj.recorded_by or request.user
        super().save_model(request, obj, form, change)


@admin.register(Attachment)
class AttachmentAdmin(ReadOnlyAdmin):
    list_display = ["name", "submission", "section_id", "size", "uploaded_at"]
    search_fields = ["name", "submission__user__full_name"]
