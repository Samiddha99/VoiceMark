"""Addresses from before the portal was split into apps. Saved notices and bookmarks keep working."""
from django.http import HttpResponseRedirect
from django.urls import re_path


def moved(request, path):
    query = f"?{request.META['QUERY_STRING']}" if request.META.get("QUERY_STRING") else ""
    return HttpResponseRedirect(f"/self-appraisal/{path}{query}")


urlpatterns = [re_path(r"^(?P<path>(?:appraisals|reviews|submissions|my|files/attachment)/.*)$", moved)]
