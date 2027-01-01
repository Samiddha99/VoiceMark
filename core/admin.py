"""The Django admin panel at /admin/. It reaches every organisation, so only superusers should have it."""
from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.utils import flatten_fieldsets
from django.contrib.admin.widgets import AdminSplitDateTime
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import capfirst

from core.models import ActivityLog, Department, Institute, Notification, Organization, PushSubscription, User

admin.site.site_header = f"{settings.PLATFORM_NAME}: Django admin"
admin.site.site_title = f"{settings.PLATFORM_NAME} admin"
admin.site.index_title = "Database tables"


class ReadOnlyAdmin(admin.ModelAdmin):
    """Records the portal writes by itself."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class DatesForm:
    """Gives the injected date fields the value of the record. Django leaves automatic dates out of its forms."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.automatic:
            self.initial.setdefault(name, getattr(self.instance, name))


class EditableDates:
    """Lets the dates that Django fills in by itself (created, updated) be corrected on an existing record.

    A date that is not touched keeps working as before. The history of the record keeps the old and the new value.
    """

    def automatic_dates(self):
        return [f for f in self.model._meta.fields if isinstance(f, models.DateTimeField) and (f.auto_now or f.auto_now_add)]

    def get_exclude(self, request, obj=None):
        # Left out of the fields Django makes. get_form adds them by hand.
        return [*(super().get_exclude(request, obj) or []), *(f.name for f in self.automatic_dates())]

    def get_readonly_fields(self, request, obj=None):
        given = super().get_readonly_fields(request, obj)
        if obj is not None:
            return given
        shown = flatten_fieldsets(self.fieldsets or [])  # a new record has no such dates yet
        return [*given, *(f.name for f in self.automatic_dates() if f.name in shown)]

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is not None:
            base, dates = kwargs.get("form") or self.form, self.automatic_dates()
            fields = {f.name: forms.SplitDateTimeField(
                label=capfirst(f.verbose_name), widget=AdminSplitDateTime(),
                help_text="Becomes the present time whenever the record is saved, unless you change it here." if f.auto_now else "") for f in dates}
            kwargs["form"] = type(base)(base.__name__, (DatesForm, base), {**fields, "automatic": [f.name for f in dates]})
        return super().get_form(request, obj, change=change, **kwargs)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        chosen = {f.name: form.cleaned_data[f.name] for f in self.automatic_dates() if change and f.name in form.changed_data}
        if chosen:  # saving would put the present time again, so this goes past it
            type(obj)._base_manager.filter(pk=obj.pk).update(**chosen)
            for name, value in chosen.items():
                setattr(obj, name, value)

    def construct_change_message(self, request, form, formsets, add=False):
        message = super().construct_change_message(request, form, formsets, add)

        def text(value):
            return timezone.localtime(value).strftime("%d %b %Y %H:%M:%S") if value else "empty"
        labels = {}
        for name in form.changed_data if not add else []:
            if isinstance(form.fields[name], forms.SplitDateTimeField):
                label = str(form.fields[name].label or name)
                labels[label] = f"{label} (from {text(form[name].initial)} to {text(form.cleaned_data[name])})"
        for part in message:
            if "changed" in part and "name" not in part["changed"]:
                part["changed"]["fields"] = [labels.get(str(f), f) for f in part["changed"]["fields"]]
        return message


# --------------------------------------------------------------------------- organisation and people

class DepartmentInline(admin.TabularInline):
    model = Department
    extra = 0


@admin.register(Organization)
class OrganizationAdmin(EditableDates, admin.ModelAdmin):
    list_display = ["name", "city", "phone", "created_at"]
    search_fields = ["name", "city", "email"]


@admin.register(Institute)
class InstituteAdmin(EditableDates, admin.ModelAdmin):
    list_display = ["name", "short_name", "organization", "kind", "city", "is_active"]
    list_filter = ["is_active", "kind", "organization"]
    search_fields = ["name", "short_name", "city", "email"]
    inlines = [DepartmentInline]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "institute"]
    list_filter = ["institute"]
    search_fields = ["name", "code"]


class PersonChecks:
    """Rules shared by the add and change forms."""

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email is already in use.")
        return email

    def clean(self):
        data = super().clean()
        department, institute = data.get("department"), data.get("institute")
        if department and institute and department.institute_id != institute.pk:
            self.add_error("department", "This department belongs to another institute.")
        above = data.get("role") in (User.Role.ADMIN, User.Role.DIRECTOR, User.Role.CHAIRMAN)
        if not above and not institute:
            self.add_error("institute", "Choose the institute. Only the administrator, the Director and the Chairman have none.")
        if institute and data.get("organization") and institute.organization_id != data["organization"].pk:
            self.add_error("institute", "This institute belongs to another organisation.")
        return data


class PersonAddForm(PersonChecks, BaseUserCreationForm):
    class Meta:
        model = User
        fields = ["email"]


class PersonChangeForm(PersonChecks, UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


@admin.register(User)
class PersonAdmin(EditableDates, UserAdmin):
    form, add_form = PersonChangeForm, PersonAddForm
    list_display = ["full_name", "email", "employee_code", "role", "authority", "department", "institute", "organization", "is_active"]
    list_filter = ["role", "authority", "is_active", "is_superuser", "institute", "organization"]
    list_select_related = ["department", "institute", "organization"]
    search_fields = ["full_name", "email", "employee_code", "roll_no", "contact_no"]
    ordering = ["full_name"]
    readonly_fields = ["added_by"]
    POST = ("Post and personal details", {"fields": [
        "organization", "institute", "department", "employee_code", "designation", "contact_no", "date_of_joining", "date_of_birth",
        "qualification", "previous_experience", "photo"]})
    fieldsets = [
        (None, {"fields": ["full_name", "email", "password", "must_change_password"]}), POST,
        ("Part in the portal", {"fields": ["role", "authority", "fills_appraisal", "is_active"]}),
        ("Student or alumni", {"classes": ["collapse"], "fields": [
            "roll_no", "programme", "batch", "section", "passing_year", "present_status", "employer", "job_title", "added_by"]}),
        ("Django admin panel", {"classes": ["collapse"], "fields": ["is_staff", "is_superuser", "groups", "user_permissions"],
                                "description": "A superuser can read and change the data of every organisation."}),
        ("Dates", {"fields": ["last_login", "created_at"]}),
    ]
    add_fieldsets = [
        (None, {"classes": ["wide"], "fields": ["full_name", "email", "password1", "password2", "must_change_password"]}), POST,
        ("Part in the portal", {"fields": ["role", "authority", "fills_appraisal"]}),
    ]

    def get_changeform_initial_data(self, request):
        return {"must_change_password": True, "organization": request.user.organization_id, **super().get_changeform_initial_data(request)}


# --------------------------------------------------------------------------- messages and record

@admin.register(Notification)
class NotificationAdmin(EditableDates, admin.ModelAdmin):
    list_display = ["title", "user", "is_read", "created_at"]
    list_filter = ["is_read"]
    search_fields = ["title", "user__full_name"]
    autocomplete_fields = ["user"]


@admin.register(PushSubscription)
class PushSubscriptionAdmin(ReadOnlyAdmin):
    list_display = ["user", "created_at", "updated_at"]
    search_fields = ["user__full_name"]


@admin.register(ActivityLog)
class ActivityLogAdmin(ReadOnlyAdmin):
    list_display = ["text", "actor_name", "area", "institute", "created_at"]
    list_filter = ["area", "institute"]
    search_fields = ["text", "actor_name"]
    date_hierarchy = "created_at"

    def has_delete_permission(self, request, obj=None):
        return False
