from django import template

register = template.Library()

STATUS = {
    "none": ("hourglass-start", "Not started"), "draft": ("pen", "In progress"), "submitted": ("inbox", "Submitted"),
    "returned": ("rotate-left", "Returned"), "completed": ("circle-check", "Completed"),
    "scheduled": ("clock", "Scheduled"), "open": ("circle-dot", "Open"), "late": ("circle-dot", "Open for late forms"),
    "ended": ("hourglass-end", "Last date passed"), "closed": ("lock", "Closed"),
}


@register.inclusion_tag("partials/status.html")
def status(key, label=None):
    icon, text = STATUS.get(key, ("circle", str(key).title()))
    if key == "draft" and label == "cycle":
        icon, text = "pen-ruler", "Draft"
    elif label:
        text = label
    return {"key": key if label != "cycle" else f"cycle-{key}", "icon": icon, "text": text}


@register.inclusion_tag("partials/field.html")
def field(bound, css="col-md-6", label=None):
    checkbox = getattr(bound.field.widget, "input_type", "") == "checkbox"
    describe = f"{bound.id_for_label}-help" if bound.help_text or bound.errors else ""
    if describe:
        bound.field.widget.attrs["aria-describedby"] = describe
    return {"field": bound, "css": css, "checkbox": checkbox, "label": label or bound.label, "describe": describe}


@register.inclusion_tag("partials/avatar.html")
def avatar(person, size=""):
    return {"person": person, "size": size}


@register.simple_tag(takes_context=True)
def query(context, **changes):
    """The current address with some filters changed."""
    params = context["request"].GET.copy()
    for key, value in changes.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return "?" + params.urlencode()


@register.filter
def isodate(value):
    from core.schema import display_date
    return display_date(value)


@register.filter
def index(items, position):
    return items[position]


@register.filter
def lookup(mapping, key):
    """A dictionary entry whose name clashes with a dictionary method, such as "items"."""
    return mapping[key]
