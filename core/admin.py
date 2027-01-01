"""The Django admin panel at /admin/. It reaches every organisation, so only superusers should have it."""
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.core.exceptions import ValidationError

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


# --------------------------------------------------------------------------- organisation and people

class DepartmentInline(admin.TabularInline):
    model = Department
    extra = 0


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "city", "phone", "created_at"]
    search_fields = ["name", "city", "email"]


@admin.register(Institute)
class InstituteAdmin(admin.ModelAdmin):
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
class PersonAdmin(UserAdmin):
    form, add_form = PersonChangeForm, PersonAddForm
    list_display = ["full_name", "email", "employee_code", "role", "authority", "department", "institute", "organization", "is_active"]
    list_filter = ["role", "authority", "is_active", "is_superuser", "institute", "organization"]
    list_select_related = ["department", "institute", "organization"]
    search_fields = ["full_name", "email", "employee_code", "roll_no", "contact_no"]
    ordering = ["full_name"]
    readonly_fields = ["last_login", "created_at", "added_by"]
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
class NotificationAdmin(admin.ModelAdmin):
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
