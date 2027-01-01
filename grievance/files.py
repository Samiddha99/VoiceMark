"""Files added to a grievance: what is accepted, how they are kept, and how they are sent to the browser."""
import io
import mimetypes
import re
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from PIL import Image, ImageOps

from grievance.models import File

TYPES = {
    "document": ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "txt"],
    "image": ["jpg", "jpeg", "png", "webp"],
    "audio": ["mp3", "wav", "m4a", "aac", "ogg", "opus", "amr"],
    "video": ["mp4", "mov", "m4v", "webm", "3gp", "mkv"],
}
KIND_OF = {ending: kind for kind, endings in TYPES.items() for ending in endings}
ACCEPT = ",".join(f".{ending}" for ending in KIND_OF)
OFFICE, ZIPPED, FTYP = b"\xd0\xcf\x11\xe0", b"PK\x03\x04", b"ftyp"
STARTS = {
    "pdf": [b"%PDF"], "doc": [OFFICE, b"{\\rtf"], "xls": [OFFICE], "ppt": [OFFICE], "docx": [ZIPPED], "xlsx": [ZIPPED], "pptx": [ZIPPED], "odt": [ZIPPED],
    "mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa", b"\xff\xe3"], "wav": [b"RIFF"], "aac": [b"\xff\xf1", b"\xff\xf9", b"ID3"],
    "ogg": [b"OggS"], "opus": [b"OggS"], "amr": [b"#!AMR"], "webm": [b"\x1a\x45\xdf\xa3"], "mkv": [b"\x1a\x45\xdf\xa3"],
}
SHOWN_IN_BROWSER = {"image", "audio", "video"}
MIME = {"m4a": "audio/mp4", "aac": "audio/aac", "opus": "audio/ogg", "ogg": "audio/ogg", "amr": "audio/amr", "mov": "video/quicktime", "m4v": "video/mp4",
        "3gp": "video/3gpp", "mkv": "video/x-matroska", "webm": "video/webm", "webp": "image/webp"}
PART = 64 * 1024


def ending_of(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def limits_text():
    sizes = settings.GRIEVANCE_MAX_MB
    return (f"Up to {settings.GRIEVANCE_MAX_FILES} files: documents and pictures to {sizes['document']} MB each, "
            f"audio to {sizes['audio']} MB, video to {sizes['video']} MB.")


def check(upload):
    """Refuse a file that is too large, of another type, or not what its name says."""
    ending = ending_of(upload.name)
    kind = KIND_OF.get(ending)
    if kind is None:
        raise ValidationError(f"{upload.name}: this type of file is not accepted.")
    if upload.size > settings.GRIEVANCE_MAX_MB[kind] * 1024 * 1024:
        raise ValidationError(f"{upload.name}: larger than {settings.GRIEVANCE_MAX_MB[kind]} MB.")
    upload.seek(0)
    head = upload.read(64)
    upload.seek(0)
    if kind == "image":
        try:
            Image.open(upload).verify()
            good = True
        except Exception:  # Pillow raises many kinds of error for a damaged picture
            good = False
        upload.seek(0)
    elif ending == "txt":
        good = b"\x00" not in head
    elif ending in ("mp4", "m4a", "mov", "m4v", "3gp"):
        good = head[4:8] in (FTYP, b"moov", b"mdat", b"wide", b"free")
    else:
        good = head.startswith(tuple(STARTS[ending]))
    if not good:
        raise ValidationError(f"{upload.name}: the file is damaged, or it is not a {ending.upper()} file.")
    upload.kind = kind
    return upload


def _without_traces(upload, ending):
    """The picture alone, without the place, the time and the phone that cameras write into it."""
    with Image.open(upload) as picture:
        picture = ImageOps.exif_transpose(picture)
        kind = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[ending]
        if kind == "JPEG" and picture.mode not in ("RGB", "L"):
            picture = picture.convert("RGB")
        clean = Image.new(picture.mode, picture.size)
        if picture.mode == "P":
            clean.putpalette(picture.getpalette())
        clean.paste(picture)
        buffer = io.BytesIO()
        clean.save(buffer, kind, quality=90)
    return ContentFile(buffer.getvalue(), name=f"picture.{ending}")


def keep(event, uploads, hide=False):
    """Store the files with a step of the timeline. hide: the person is anonymous, so names and picture details are left out."""
    before = event.grievance.files.count()
    for number, upload in enumerate(uploads, 1):
        ending = ending_of(upload.name)
        name = Path(upload.name).name[-200:]
        if hide:
            name = f"Attachment {before + number}.{ending}"
            if upload.kind == "image":
                kind, upload = upload.kind, _without_traces(upload, ending)
                upload.kind = kind
        File.objects.create(grievance=event.grievance, event=event, file=upload, name=name, kind=upload.kind, size=upload.size, number=number)


def _part(handle, start, length):
    with handle:
        handle.seek(start)
        while length > 0 and (data := handle.read(min(PART, length))):
            length -= len(data)
            yield data


def respond(request, item):
    """The file itself. Audio and video can be asked for in parts, so that players can jump ahead."""
    try:
        handle = item.file.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    ending = ending_of(item.name)
    kind = MIME.get(ending) or mimetypes.guess_type(item.name)[0] or "application/octet-stream"
    inline = item.kind in SHOWN_IN_BROWSER or ending == "pdf"
    wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("Range", ""))
    if inline and wanted and (wanted[1] or wanted[2]):
        size = item.file.size
        start = int(wanted[1]) if wanted[1] else max(0, size - int(wanted[2]))
        end = min(int(wanted[2]) if wanted[1] and wanted[2] else size - 1, size - 1)
        if start > end:
            handle.close()
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        response = StreamingHttpResponse(_part(handle, start, end - start + 1), status=206, content_type=kind)
        response["Content-Range"], response["Content-Length"] = f"bytes {start}-{end}/{size}", str(end - start + 1)
    else:
        response = FileResponse(handle, as_attachment=not inline, filename=item.name, content_type=kind)
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, no-store"
    return response
