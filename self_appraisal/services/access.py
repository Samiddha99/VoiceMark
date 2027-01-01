"""Who can see and sign what. Every view that touches a submission asks here first."""
from self_appraisal.models import Submission


def visible_submissions(user):
    """Submitted forms of other people that this person may read. Unfinished forms stay private."""
    forms = Submission.objects.filter(
        cycle__organization_id=user.organization_id, status__in=Submission.VIEWABLE
    ).select_related("user", "user__department", "user__institute", "cycle", "cycle__organization")
    if user.is_admin:
        return forms
    if user.is_hoi:
        return forms.filter(user__institute_id=user.institute_id).exclude(user=user)
    if user.is_hod:
        return forms.filter(user__department_id=user.department_id).exclude(user=user)
    return forms.none()


def can_view(user, submission):
    if submission.user_id == user.pk:
        return True
    return visible_submissions(user).filter(pk=submission.pk).exists()


def signable_stages(user, submission):
    """Stage keys this person can write a remark for. Nobody signs their own form."""
    if submission.status != Submission.Status.SUBMITTED or submission.user_id == user.pk:
        return []
    active = [s["key"] for s in submission.stage_rows() if s.get("enabled", True)]
    if user.is_admin:
        return active  # the Director and the Chairman sign their own stage, and enter the others like the administrator
    return [user.signs_as] if user.signs_as in active and can_view(user, submission) else []


def can_see_remarks(user, submission):
    if submission.user_id != user.pk:
        return True
    return submission.cycle.share_remarks and submission.status == Submission.Status.COMPLETED


def waiting_count(user):
    """Self-appraisal work waiting for this person: the own form to finish, and forms to sign."""
    count = 0
    if user.fills_appraisal:
        done = {s.cycle_id: s for s in user.submissions.all()}
        for cycle in user.organization.cycles.for_person(user).filter(status="published"):
            form = done.get(cycle.pk)
            count += bool(form.can_edit if form else cycle.is_open)
    if user.is_reviewer:
        for form in visible_submissions(user).filter(status=Submission.Status.SUBMITTED).prefetch_related("reviews"):
            count += any(r["key"] == user.signs_as and not r["done"] for r in form.stage_rows() if r["key"] in signable_stages(user, form))
    return count
