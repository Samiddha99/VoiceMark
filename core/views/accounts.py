from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordResetConfirmView
from django.core import signing
from django.http import Http404
from django.shortcuts import redirect, render, resolve_url
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods
from django.views.static import serve

from core.forms import LoginForm, OfficerForm, PasswordChange, PasswordSet, RegisterForm
from core.models import User
from core.services.notify import record


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if not settings.ALLOW_REGISTRATION:
        messages.info(request, "Registration is switched off on this portal. Ask your administrator for an account.")
        return redirect("login")
    form = RegisterForm(request.POST or None, request.FILES or None)
    officers = [OfficerForm(request.POST or None, prefix=role.value, role=role, label=role.label) for role in (User.Role.DIRECTOR, User.Role.CHAIRMAN)]
    if request.method == "POST" and form.check_officers(officers):
        user = form.save(officers=officers)
        login(request, user)
        record(user, f"Registered {user.organization.name}", "building-columns")
        messages.success(request, f"{user.organization.name} is registered. Next, add your first institute.")
        return redirect("dashboard")
    return render(request, "accounts/register.html", {
        "form": form, "officers": officers, "has_errors": form.errors or any(o.errors for o in officers),
        "organisation_fields": [form[n] for n in RegisterForm.ORGANISATION_FIELDS],
        "admin_fields": [form[n] for n in ("full_name", "designation", "admin_contact", "admin_email", "password1", "password2")],
    })


PICK = "sign-in-institute"


def _picked(data):
    """The account chosen on the second step. The token proves that its password was right a moment ago."""
    try:
        proof = signing.loads(data.get("token", ""), salt=PICK, max_age=5 * 60)
    except signing.BadSignature:
        return None, False
    allowed = {str(pk) for pk in proof["people"]}
    if data["pick"] not in allowed:
        return None, False
    return User.objects.filter(pk=data["pick"], is_active=True).exclude(institute__is_active=False).first(), proof["remember"]


@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    kind = request.POST.get("as") or request.GET.get("as", "staff")
    form = LoginForm(request, request.POST or None, kind=kind)
    person, remember = None, False
    if request.POST.get("pick"):  # second step, only when two institutes share the roll number and the password
        person, remember = _picked(request.POST)
        if person is None:
            messages.error(request, "That took too long. Please sign in again.")
            return redirect("login")
    elif request.method == "POST" and form.is_valid():
        person, remember = form.user, form.cleaned_data["remember"]
        if form.choices:
            token = signing.dumps({"people": [p.pk for p in form.choices], "remember": remember}, salt=PICK)
            return render(request, "institutes.html", {"people": form.choices, "token": token, "next": request.POST.get("next", "")})
    if person:
        login(request, person, backend="django.contrib.auth.backends.ModelBackend")
        if not remember:
            request.session.set_expiry(0)
        target = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
            target = resolve_url("dashboard")
        return redirect(target)
    return render(request, "accounts/login.html", {
        "form": form, "next": request.POST.get("next") or request.GET.get("next", ""), "kind": form.kind,
        "kinds": [("admin", "Administrator"), ("staff", "Faculty"), ("student", "Student"), ("alumni", "Alumni")]})


@login_required
@require_http_methods(["GET", "POST"])
def password_change(request):
    first_time = request.user.must_change_password
    form = PasswordChange(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        messages.success(request, "Your password is changed.")
        return redirect("dashboard")
    if first_time:
        form.fields["old_password"].label = "Password given to you"
    return render(request, "accounts/password_change.html", {"form": form, "first_time": first_time})


class ResetConfirm(PasswordResetConfirmView):
    template_name = "accounts/reset_confirm.html"
    form_class = PasswordSet
    success_url = reverse_lazy("login")

    def form_valid(self, form):
        response = super().form_valid(form)
        form.user.must_change_password = False
        form.user.save(update_fields=["must_change_password"])
        messages.success(self.request, "Your new password is set. Sign in with it.")
        return response


def admin_login(request):
    """The Django admin panel uses the portal's own sign-in page."""
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect("admin:index")
        messages.error(request, "Your account cannot open the Django admin panel.")
        return redirect("dashboard")
    return redirect(f"{resolve_url('login')}?as=admin&next={resolve_url('admin:index')}")


@login_required
def admin_file(request, path):
    """Uploaded files, for links inside the Django admin panel."""
    if not request.user.is_superuser:
        raise Http404
    return serve(request, path, document_root=settings.MEDIA_ROOT)
