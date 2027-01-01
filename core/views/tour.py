"""The guided tour: its steps for this person, and remembering that it is not wanted any more."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core import tour
from core.models import User


@login_required
@require_GET
def steps(request):
    return JsonResponse({"steps": tour.steps_for(request.user)})


@login_required
@require_POST
def done(request):
    """The person finished the tour, or chose not to see it again."""
    User.objects.filter(pk=request.user.pk).update(tour_done=tour.kind_of(request.user))
    return JsonResponse({"ok": True})
