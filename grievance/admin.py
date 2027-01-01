from django.contrib import admin

from grievance.models import Event, File, Forward, Grievance


class EventInline(admin.TabularInline):
    model = Event
    fields = ["on", "kind", "actor_name", "office", "status", "sent_to", "shared", "remark"]
    extra, can_delete = 0, False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class FileInline(admin.TabularInline):
    model = File
    fields = readonly_fields = ["name", "kind", "size"]
    extra, can_delete = 0, False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Grievance)
class GrievanceAdmin(admin.ModelAdmin):
    """To look at the records. Changes belong in the portal, where they get a remark and a place in the timeline."""

    list_display = ["reference", "institute", "level", "category", "status", "priority", "submitted_on", "due_on", "is_anonymous"]
    list_filter = ["level", "status", "priority", "category", "is_anonymous", "institute"]
    search_fields = ["reference", "subject"]
    date_hierarchy = "submitted_on"
    inlines = [EventInline, FileInline]
    list_select_related = ["institute"]
    exclude = ["code"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Forward)
class ForwardAdmin(admin.ModelAdmin):
    list_display = ["grievance", "office", "department", "on", "acted_on"]
    list_filter = ["office"]
    list_select_related = ["grievance", "department"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
