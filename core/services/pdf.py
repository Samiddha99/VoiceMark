"""Building blocks for every printed form and report.

Plain academic style: Times New Roman, black text and black rules, no shading, no italics.
"""
import io
import os
import re
import unicodedata
from html import escape
from pathlib import Path

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import CondPageBreak, HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core import schema as sc

INK = colors.black
WIDTH = A4[0] - 36 * mm
BENGALI = re.compile(r"[\u0964\u0965\u0980-\u09FF\u200c\u200d]+(?:\s+[\u0964\u0965\u0980-\u09FF\u200c\u200d]+)*")


def _times():
    """Times New Roman from Windows. Elsewhere Tinos, a free font with the same letter widths, takes its place."""
    windows = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for regular, bold in ((windows / "times.ttf", windows / "timesbd.ttf"),
                          (settings.FONT_DIR / "Tinos_400Regular.ttf", settings.FONT_DIR / "Tinos_700Bold.ttf")):
        try:
            return TTFont("Portal", str(regular)), TTFont("Portal-Bold", str(bold))
        except (TTFError, OSError):
            continue
    raise FileNotFoundError("Neither Times New Roman nor assets/fonts/Tinos could be read.")


def load_fonts():
    if "Portal" in pdfmetrics.getRegisteredFontNames():
        return
    # Times New Roman has no Bengali letters, so Bengali text keeps a font of its own.
    for name, file in (("Bengali", "NotoSansBengali_400Regular"), ("Bengali-Bold", "NotoSansBengali_700Bold")):
        pdfmetrics.registerFont(TTFont(name, str(settings.FONT_DIR / f"{file}.ttf")))
    pdfmetrics.registerFontFamily("Bengali", "Bengali", "Bengali-Bold", "Bengali", "Bengali-Bold")
    regular, bold = _times()
    pdfmetrics.registerFont(bold)
    pdfmetrics.registerFont(regular)
    pdfmetrics.registerFontFamily("Portal", "Portal", "Portal-Bold", "Portal", "Portal-Bold")


def _style(name, **kwargs):
    kwargs.setdefault("fontName", "Portal")
    kwargs.setdefault("fontSize", 11)
    kwargs.setdefault("leading", kwargs["fontSize"] * 1.27)
    kwargs.setdefault("textColor", INK)
    return ParagraphStyle(name, splitLongWords=1, **kwargs)


STYLES = {
    "body": _style("body"),
    "cell": _style("cell", fontSize=10.5),
    "head": _style("head", fontName="Portal-Bold", fontSize=10.5),
    "label": _style("label", fontName="Portal-Bold", fontSize=11, spaceBefore=5, spaceAfter=1.5, keepWithNext=1),
    "section": _style("section", fontName="Portal-Bold", fontSize=12, spaceAfter=1, keepWithNext=1),
    "note": _style("note", fontSize=10.5, spaceAfter=2),
    "org": _style("org", fontName="Portal-Bold", fontSize=15, alignment=TA_CENTER),
    "place": _style("place", alignment=TA_CENTER),
    "title": _style("title", fontName="Portal-Bold", fontSize=13, alignment=TA_CENTER, spaceBefore=8),
    "year": _style("year", fontSize=11.5, alignment=TA_CENTER, spaceAfter=8),
    "mark": _style("mark", alignment=TA_CENTER, fontSize=10.5),
    "markhead": _style("markhead", fontName="Portal-Bold", alignment=TA_CENTER, fontSize=10),
    "right": _style("right", alignment=TA_RIGHT, fontSize=10.5),
}


def P(text, style="body", **override):
    """A paragraph from plain text. Bengali goes to its own font, with its letters joined correctly."""
    text = unicodedata.normalize("NFC", "" if text is None else str(text))
    base = STYLES[style]
    if BENGALI.search(text):
        override["shaping"] = 1
        face = "Bengali-Bold" if base.fontName == "Portal-Bold" else "Bengali"
        parts, last = [], 0
        for match in BENGALI.finditer(text):
            parts += [escape(text[last:match.start()]), f'<font name="{face}">{escape(match[0])}</font>']
            last = match.end()
        markup = "".join(parts) + escape(text[last:])
    else:
        markup = escape(text)
    if override:
        base = ParagraphStyle(f"{base.name}-x", parent=base, **override)
    return Paragraph(markup.replace("\r\n", "\n").replace("\n", "<br/>"), base)


def flow_text(text, style="body"):
    """Long answers become one paragraph per line, so they can run over to the next page."""
    return [P(line, style) if line.strip() else Spacer(1, 5) for line in str(text).replace("\r\n", "\n").split("\n")]


class _NumberedCanvas(Canvas):
    """Adds 'Page 1 of 3' once the number of pages is known."""

    footer = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for number, page in enumerate(self._pages, 1):
            self.__dict__.update(page)
            self.setStrokeColor(INK)
            self.setLineWidth(0.4)
            self.line(18 * mm, 13.5 * mm, A4[0] - 18 * mm, 13.5 * mm)
            foot = P(self.footer, "cell", fontSize=9, leading=11)
            foot.wrap(WIDTH - 30 * mm, 20)
            foot.drawOn(self, 18 * mm, 9 * mm)
            self.setFont("Portal", 9)
            self.setFillColor(INK)
            self.drawRightString(A4[0] - 18 * mm, 9.6 * mm, f"Page {number} of {total}")
            super().showPage()
        super().save()


def grid(data, widths, header=True, total=False):
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, INK), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    if total:
        style.append(("LINEABOVE", (0, -1), (-1, -1), 1, INK))
    return Table(data, colWidths=widths, repeatRows=1 if header else 0, style=TableStyle(style), hAlign="LEFT")


def _logo(institute, size):
    if not institute.logo:
        return None
    try:
        width, height = ImageReader(institute.logo.path).getSize()
        scale = min(size / width, size / height)
        return Image(institute.logo.path, width * scale, height * scale)
    except Exception:  # a missing or damaged logo must not stop the form from printing
        return None


def heading(institute, title, subtitle):
    lines = [P(institute.name.upper(), "org"), P(f"{institute.address}, {institute.place}", "place")]
    if institute.affiliation:
        lines.append(P(institute.affiliation, "place", fontSize=10.5))
    logo = _logo(institute, 20 * mm)
    if logo:
        head = Table([[logo, lines, ""]], colWidths=[24 * mm, WIDTH - 48 * mm, 24 * mm])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        lines = [head]
    return lines + [P(title.upper(), "title"), P(subtitle, "year")]


def _columns(field):
    weight = {"number": 1, "date": 1.1, "choice": 1.1, "text": 2.2}
    numbers = [weight[c["type"]] for c in field["columns"]]
    usable = WIDTH - 9 * mm
    return [9 * mm] + [usable * n / sum(numbers) for n in numbers]


def _table_answer(item, blank):
    field = item["field"]
    data = [[P("No.", "head")] + [P(c["label"], "head") for c in field["columns"]]]
    if item.get("rows"):
        data += [[P(i, "cell")] + [P(v, "cell") for v in row] for i, row in enumerate(item["rows"], 1)]
        if item.get("totals"):
            data.append([""] + [P(v, "head") for v in item["totals"]])
    elif blank:
        data += [[P(i, "cell")] + [""] * len(field["columns"]) for i in range(1, 4)]
    return grid(data, _columns(field), total=bool(item.get("totals")))


TICK = "\u221a"


def _options(field, picked):
    """The choices of a scale on one line, the picked one ticked: [√] Very well (5)."""
    count = len(field["labels"])
    parts = []
    for i, label in enumerate(field["labels"]):
        score = count - i
        text = label if label == str(score) else f"{label} ({score})"
        mark = TICK if picked == score else "\u00a0\u00a0"
        parts.append(f"[{mark}] {text}".replace(" ", "\u00a0"))
    if field.get("na"):
        parts.append(f"[{TICK if picked == sc.NOT_APPLICABLE else chr(160) * 2}]\u00a0Not\u00a0applicable")
    return [P("\u00a0\u00a0\u00a0 ".join(parts), "cell")]


def _rating_table(item):
    """Statements down the side and the scale across the top, like the institute's printed forms."""
    field = item["field"]
    count = len(field["labels"])
    if sc.plain_numbers(field):
        data = [[P(field["code_heading"], "head"), P(field["heading"], "head"), P(f"Rating (1-{count})", "head")]]
        data += [[P(s["code"], "cell"), P(s["label"], "cell"), P(s["score"], "mark")] for s in item["scores"]]
        return [grid(data, [15 * mm, WIDTH - 39 * mm, 24 * mm])]
    scale = list(range(count, 0, -1)) + ([sc.NOT_APPLICABLE] if field.get("na") else [])
    legend = ", ".join(f"{count - i} \u2013 {label}" for i, label in enumerate(field["labels"])) + (
        ", N/A \u2013 Not Applicable" if field.get("na") else "")
    data = [[P(field["code_heading"], "head"), P(field["heading"], "head")] + [P("N/A" if s == sc.NOT_APPLICABLE else s, "markhead") for s in scale]]
    data += [[P(s["code"], "cell"), P(s["label"], "cell")] + [P(TICK if s["score"] == step else "", "mark") for step in scale] for s in item["scores"]]
    narrow = 10.5 * mm
    return [P(f"Rating Scale: {legend}.", "cell", spaceAfter=4), grid(data, [14 * mm, WIDTH - 14 * mm - narrow * len(scale)] + [narrow] * len(scale))]


def _answer(item, blank):
    kind, field = item["type"], item["field"]
    if kind == "scale":
        return _options(field, item["value"])
    if kind == "grid":
        return _rating_table(item)
    if kind == "table" and (item["answered"] or blank):
        return [_table_answer(item, blank)]
    if not item["answered"]:
        if not blank:
            return [P("Not answered", "note")]
        if kind == "yesno":
            return [P("Yes  /  No"), Spacer(1, 30)]
        if kind in ("choice", "multi"):
            return [P("   /   ".join(field["options"]))]
        if kind == "rating":
            return [P("     ".join(str(n) for n in range(1, field["max"] + 1)))]
        if kind == "list":
            return [flow for n in range(1, field["count"] + 1) for flow in (P(f"{n}."), Spacer(1, 6))]
        return [Spacer(1, 52 if kind == "longtext" else 14)]
    if kind == "yesno":
        answer = [P("Yes" if item["value"]["value"] == "yes" else "No")]
        return answer + (flow_text(item["value"]["details"]) if item["value"].get("details") else [])
    return flow_text(item["text"])


def _side_by_side(left, right, blank):
    """Weaknesses and Strengths sit next to each other, as on the paper form."""
    size = sum(len(i.get("text", "")) for i in (left, right))
    if left["type"] != "list" or right["type"] != "list" or size > 1600:
        return None
    cells = [[P(i["label"], "label")] + _answer(i, blank) for i in (left, right)]
    return Table([cells], hAlign="LEFT", colWidths=[WIDTH / 2] * 2, style=TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBEFORE", (1, 0), (1, 0), 0.5, INK),
        ("LEFTPADDING", (0, 0), (0, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
    ]))


def section_flow(section, blank):
    flow = [CondPageBreak(24 * mm), HRFlowable(width="100%", thickness=0.9, color=INK, spaceBefore=7, spaceAfter=4),
            P(f"{section['number']}.  {section['title']}", "section")]
    if section["note"]:
        flow.append(P(section["note"], "note", keepWithNext=1))
    items, index = section["items"], 0
    while index < len(items):
        item = items[index]
        pair = _side_by_side(item, items[index + 1], blank) if index + 1 < len(items) else None
        if pair:
            flow.append(pair)
            index += 2
            continue
        answer = _answer(item, blank)
        in_table = item["type"] == "grid" and item["field"]["heading"].strip() == item["label"].strip()  # the table says it already
        if not item["repeats_title"] and not in_table:
            short = item["type"] in ("number", "text", "date", "choice", "rating") and item["answered"]
            if short and len(item["label"]) + len(item["text"]) < 80:
                flow.append(Table([[P(f"{item['label']} :", "label", spaceBefore=0), P(item["text"])]],
                                  colWidths=[WIDTH * 0.62, WIDTH * 0.38], hAlign="LEFT",
                                  style=TableStyle([("LEFTPADDING", (0, 0), (0, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")])))
                index += 1
                continue
            flow.append(P(f"{item['number']}. {item['label']}" if item.get("number") else item["label"], "label"))
        flow += answer
        index += 1
    if section["files"]:
        flow.append(P("Extra sheets attached: " + ", ".join(f.name for f in section["files"]), "note", spaceBefore=4))
    return flow


def signature(lines):
    return Table([["", [P(line, "right") for line in lines]]], colWidths=[WIDTH * 0.45, WIDTH * 0.55],
                 style=TableStyle([("LINEABOVE", (1, 0), (1, 0), 0.5, INK), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))


def rule(before=8, after=0):
    return HRFlowable(width="100%", thickness=0.9, color=INK, spaceBefore=before, spaceAfter=after)


def letterhead(institute):
    """The institute's logo, name and affiliation at the top of every page. Returns a function that draws it."""
    lines = [P(institute.name, "org", fontSize=17, leading=21)]
    if institute.affiliation:
        lines.append(P(institute.affiliation, "org", fontSize=11.5, leading=15))
    logo = _logo(institute, 21 * mm)
    head = Table([[logo or "", lines]], colWidths=[25 * mm, WIDTH - 25 * mm]) if logo else Table([[lines]], colWidths=[WIDTH])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    _, height = head.wrap(WIDTH, 60 * mm)

    def draw(canvas, _template):
        head.drawOn(canvas, 18 * mm, A4[1] - 8 * mm - height)
    draw.height = height
    return draw


def document(flow, title, author, footer="", head=None):
    """Lay the pages out and return the PDF as bytes. `head` is a letterhead to repeat on every page."""
    buffer = io.BytesIO()
    maker = type("FormCanvas", (_NumberedCanvas,), {"footer": footer})
    template = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm - 6, rightMargin=18 * mm - 6,  # the page frame adds 6 points
        topMargin=head.height + 10 * mm if head else 15 * mm, bottomMargin=19 * mm, title=title, author=author,
    )
    template.build(flow, canvasmaker=maker, **({"onFirstPage": head, "onLaterPages": head} if head else {}))
    return buffer.getvalue()


def safe_name(*parts):
    """A file name made of plain letters, digits and dashes."""
    name = unicodedata.normalize("NFKD", "-".join(str(p) for p in parts if p)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")
