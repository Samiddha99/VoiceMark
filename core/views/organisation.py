"""The organisation, its officers and administrators, and its institutes with their Heads of Institute."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.features import feedback_sites
from core.forms import AdminUserForm, InstituteForm, OfficerForm, OrganizationForm
from core.models import User
from core.services.access import admin_required, hoi_required, member_required
from core.services.notify import record

OFFICERS = {"director": User.Role.DIRECTOR, "chairman": User.Role.CHAIRMAN}


@admin_required
def organisation(request):
    """Four small forms on one page. The hidden "form" field says which one was sent."""
    organization, sent = request.user.organization, request.POST.get("form", "")
    data = lambda name: request.POST if sent == name else None
    details = OrganizationForm(data("details"), request.FILES if sent == "details" else None, instance=organization)
    officers = {name: OfficerForm(data(name), prefix=name, person=organization.officer(role), role=role, label=role.label)
                for name, role in OFFICERS.items()}
    admin_form = AdminUserForm(data("admin"))
    done = ""
    if sent == "details" and details.is_valid():
        details.save()
        done, note, icon = "The organisation details are saved.", "Updated the organisation details", "sitemap"
    elif sent in officers and officers[sent].is_valid():
        person = officers[sent].save(organization)
        if person == request.user:
            User.objects.filter(pk=person.pk).update(must_change_password=False)
            update_session_auth_hash(request, person)  # a Director or Chairman who sets the own password stays signed in
        done, note, icon = f"The details of the {officers[sent].label} are saved.", f"Saved {person.full_name} as {officers[sent].label}", "user-tie"
    elif sent == "admin" and admin_form.is_valid():
        person = admin_form.save(commit=False)
        person.organization, person.role, person.fills_appraisal, person.must_change_password = organization, User.Role.ADMIN, False, True
        person.set_password(admin_form.cleaned_data["default_password"])
        person.save()
        done, note, icon = f"{person.full_name} can now sign in as an administrator.", f"Added {person.full_name} as an administrator", "user-shield"
    if done:
        record(request.user, note, icon)
        messages.success(request, done)
        return redirect("organisation")
    if sent:
        organization.refresh_from_db()
    return render(request, "organisation/details.html", {
        "form": details, "officers": officers.values(), "admin_form": admin_form,
        "admins": organization.users.filter(role=User.Role.ADMIN)})


@admin_required
@require_POST
def admin_active(request, pk):
    person = get_object_or_404(request.user.organization.users, pk=pk, role=User.Role.ADMIN)
    if person == request.user:
        messages.error(request, "You cannot deactivate your own account.")
    else:
        person.is_active = not person.is_active
        person.save(update_fields=["is_active"])
        word = "activated" if person.is_active else "deactivated"
        record(request.user, f"{word.title()} administrator {person.full_name}", "user-shield")
        messages.success(request, f"{person.full_name} is {word}.")
    return redirect("organisation")


# --------------------------------------------------------------------------- institutions

@member_required
def institutes(request):
    """The administrator keeps the institutes. Everyone else reads about them, the own institute first."""
    rows = request.user.organization.institutes.annotate(
        department_count=Count("departments", distinct=True),
        faculty_count=Count("users", distinct=True, filter=Q(users__role="employee", users__is_active=True)),
        student_count=Count("users", distinct=True, filter=Q(users__role="student", users__is_active=True)),
        alumni_count=Count("users", distinct=True, filter=Q(users__role="alumni", users__is_active=True)))
    return render(request, "organisation/institutes.html", {
        "institutes": sorted((i for i in rows if i.is_active), key=lambda i: i.pk != request.user.institute_id),
        "removed": [i for i in rows if not i.is_active] if request.user.is_admin else []})


@admin_required
def institute_edit(request, pk=None):
    """An institute together with its Head of Institute."""
    organization = request.user.organization
    institute = get_object_or_404(organization.institutes, pk=pk) if pk else None
    form = InstituteForm(request.POST or None, request.FILES or None, instance=institute)
    head = OfficerForm(request.POST or None, prefix="hoi", person=institute.head if institute else None, role=User.Role.EMPLOYEE,
                       authority=User.Authority.HOI, institute=institute, label="Head of Institute", initial_designation="Principal")
    if request.method == "POST":
        ready = [form.is_valid(), head.is_valid()]  # check both, so all problems are shown at once
        if all(ready):
            with transaction.atomic():
                saved = form.save(commit=False)
                saved.organization = organization
                saved.save()
                person = head.save(organization, saved)
            record(request.user, f"{'Updated' if institute else 'Added'} {saved.name}, with {person.full_name} as Head of Institute", "building-columns")
            messages.success(request, f"{saved.name} is saved." if institute else
                             f"{saved.name} is added. {person.full_name} can sign in with {person.email} and add the heads of department.")
            return redirect("institutes")
        if institute:
            institute.refresh_from_db()
    return render(request, "organisation/institute_form.html", {"form": form, "head": head, "institute_row": institute,
                                                                 "records": _has_records(institute) if institute else False})


def _has_records(institute):
    """Whether removing the institute would lose anything besides its own details, its head and empty departments."""
    if institute.users.exclude(role=User.Role.EMPLOYEE, authority=User.Authority.HOI).exists():
        return True
    head = institute.head
    if head and head.submissions.exists():
        return True
    if institute.grievances.exists():
        return True
    return any(site.Form.objects.filter(institute=institute).exists() for site in feedback_sites())


@admin_required
@require_POST
@transaction.atomic
def institute_remove(request, pk):
    """Delete an institute without records. One with records is hidden instead, and can be brought back."""
    institute = get_object_or_404(request.user.organization.institutes, pk=pk, is_active=True)
    name = institute.name
    if _has_records(institute):
        institute.is_active = False
        institute.save(update_fields=["is_active"])
        messages.success(request, f"{name} is removed. Its people can no longer sign in. Its records are kept, and you can bring it back below.")
    else:
        institute.users.all().delete()
        institute.delete()
        messages.success(request, f"{name} is deleted.")
    record(request.user, f"Removed {name}", "trash")
    return redirect("institutes")


@admin_required
@require_POST
def institute_restore(request, pk):
    institute = get_object_or_404(request.user.organization.institutes, pk=pk, is_active=False)
    institute.is_active = True
    institute.save(update_fields=["is_active"])
    record(request.user, f"Brought back {institute.name}", "rotate-left")
    messages.success(request, f"{institute.name} is back, with all its records.")
    return redirect("institutes")


@hoi_required
def own_institute(request):
    """The Head of Institute keeps the details of the own institute."""
    institute = request.user.institute
    form = InstituteForm(request.POST or None, request.FILES or None, instance=institute)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            record(request.user, "Updated the institute details", "building-columns", "feedback")
            messages.success(request, "The institute details are saved.")
            return redirect("own_institute")
        institute.refresh_from_db()
    return render(request, "organisation/own_institute.html", {"form": form, "organization": institute.organization})
