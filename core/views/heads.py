"""Heads of department. The Head of Institute adds them, and each then handles the own department."""
from django.contrib import messages
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.forms import AppointForm, HeadForm, ResetPasswordForm
from core.models import User
from core.services.access import hoi_required
from core.services.notify import notify, record


def _heads(request):
    return User.objects.faculty().filter(institute=request.user.institute, authority=User.Authority.HOD).select_related("department", "added_by")


def _log(request, text, icon, head=None):
    record(request.user, text, icon, "feedback", head.department if head else None)


@hoi_required
def listing(request):
    institute = request.user.institute
    heads = list(_heads(request).order_by("department__name", "full_name"))
    taken = {h.department_id for h in heads if h.is_active}
    departments = institute.departments.annotate(
        students=Count("members", filter=Q(members__role="student", members__is_active=True)),
        alumni=Count("members", filter=Q(members__role="alumni", members__is_active=True)))
    counts = {d.pk: d for d in departments}
    return render(request, "heads/list.html", {
        "rows": [{"head": h, "department": counts.get(h.department_id)} for h in heads],
        "without": [d for d in departments if d.pk not in taken], "departments": len(counts)})


@hoi_required
def edit(request, pk=None):
    """Add a HoD as a new person or from the faculty on record, or change one."""
    institute = request.user.institute
    head = get_object_or_404(_heads(request), pk=pk) if pk else None
    appointing = not head and request.POST.get("form") == "appoint"
    form = HeadForm(None if appointing else request.POST or None, instance=head, institute=institute,
                    initial={} if head else {"department": request.GET.get("department"), "designation": "Head of Department"})
    appoint = None if head else AppointForm(request.POST if appointing else None, institute=institute)
    if request.method == "POST":
        used = appoint if appointing else form
        if used.is_valid():
            saved = used.save(added_by=request.user)
            _log(request, f"{'Updated' if head else 'Added'} {saved.full_name} as head of {saved.department.name}", "user-pen" if head else "user-tie", saved)
            if appointing:
                notify([saved], f"You are now head of {saved.department.name}",
                       "You can add students and alumni, publish feedback forms and see the responses of your department.", "/dashboard/", "user-tie")
            messages.success(request, f"The details of {saved.full_name} are saved." if head else
                             f"{saved.full_name} is now head of {saved.department.name} and can sign in with {saved.email}.")
            return redirect("heads")
    return render(request, "heads/form.html", {"form": form, "appoint": appoint, "head": head, "appointing": appointing,
                                               "password_form": ResetPasswordForm()})


@hoi_required
@require_POST
def reset_password(request, pk):
    head, form = get_object_or_404(_heads(request), pk=pk), ResetPasswordForm(request.POST)
    if form.is_valid():
        head.set_password(form.cleaned_data["new_password"])
        head.must_change_password = True
        head.save(update_fields=["password", "must_change_password"])
        _log(request, f"Reset the password of {head.full_name}", "key", head)
        messages.success(request, f"The password of {head.full_name} is reset. Give them the new one.")
    else:
        messages.error(request, " ".join(m for errors in form.errors.values() for m in errors))
    return redirect("head_edit", pk)


@hoi_required
@require_POST
def change(request, pk):
    """Take the role away, switch the account off or on, or delete a record added by mistake."""
    head, action = get_object_or_404(_heads(request), pk=pk), request.POST.get("action")
    name, department = head.full_name, head.department
    if action == "step_down":
        head.authority = ""
        head.save(update_fields=["authority"])
        _log(request, f"{name} is no longer head of {department}", "user-minus", head)
        messages.success(request, f"{name} is no longer a head of department and stays on record as faculty.")
    elif action == "active":
        if not head.is_active and _heads(request).filter(department=department, is_active=True).exists():
            messages.error(request, f"{department} already has another head. Take that role away first.")
            return redirect("head_edit", pk)
        head.is_active = not head.is_active
        head.save(update_fields=["is_active"])
        word = "activated" if head.is_active else "deactivated"
        _log(request, f"{word.title()} {name}", "user-check" if head.is_active else "user-slash", head)
        messages.success(request, f"{name} is {word}.")
        return redirect("head_edit", pk)
    elif action == "delete":
        try:
            if head.submissions.exists():
                raise ProtectedError("", set())
            head.delete()
        except ProtectedError:
            messages.error(request, f"{name} is named in appraisals or feedback forms, so the record is kept. Deactivate it instead.")
            return redirect("head_edit", pk)
        record(request.user, f"Deleted {name}", "trash", "feedback", department)
        messages.success(request, f"{name} is deleted.")
    return redirect("heads")
