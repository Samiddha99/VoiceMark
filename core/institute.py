"""The small logo shown at the top of the pages after sign-in."""
import io

from django.core.cache import cache
from PIL import Image

LOGO_PIXELS = 256


def small_logo(owner):
    """The logo as a small PNG. Uploaded logos can be several megabytes, and every page shows one."""
    key = f"logo:{owner.logo.name}"
    data = cache.get(key)
    if data is None:
        with owner.logo.open("rb") as file, Image.open(file) as picture:
            picture = picture.convert("RGBA")
            picture.thumbnail((LOGO_PIXELS, LOGO_PIXELS))
            buffer = io.BytesIO()
            picture.save(buffer, "PNG", optimize=True)
        data = buffer.getvalue()
        cache.set(key, data, 24 * 60 * 60)
    return data
