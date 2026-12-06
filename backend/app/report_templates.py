"""Serialise an already-authorised, scoped set of procurement report records."""

from __future__ import annotations

import csv
import io
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

Sections = list[tuple[str, list[tuple[str, str]]]]
FOREST = colors.HexColor("#19382F")
INK = colors.HexColor("#242823")
STONE = colors.HexColor("#59625A")
BRASS = colors.HexColor("#B18B50")
RULE = colors.HexColor("#DDDCD2")
PROVENANCE = (
    "Each finding derives its verification status from the evidence source recorded "
    "for that requirement. Registry confirmation requires a recorded response from "
    "an authorised external source."
)


def _spreadsheet_text(value: object) -> str:
    text = str(value)
    first_significant = text.lstrip().lstrip("\ufeff").lstrip()
    if text.startswith(("\t", "\n", "\r")) or first_significant.startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + text
    return text


def _csv_report(title: str, sections: Sections, origin: str, generated: str) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("Section", "Field", "Value"))
    records = [
        (
            "Report",
            [
                ("Platform", "BidSure AI"),
                ("Title", title),
                ("Generated (UTC)", generated),
                ("Dataset", origin),
                ("Verification basis", PROVENANCE),
            ],
        ),
        *sections,
    ]
    for section, rows in records:
        for field, value in rows or [("Records", "None")]:
            writer.writerow(_spreadsheet_text(cell) for cell in (section, field, value))
    return stream.getvalue().encode("utf-8-sig")


@lru_cache(maxsize=1)
def _fonts() -> tuple[str, str]:
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    linux = Path("/usr/share/fonts/truetype/dejavu")
    bundled = Path(reportlab.__file__).parent / "fonts"
    for regular, bold in [
        (windows / "segoeui.ttf", windows / "segoeuib.ttf"),
        (linux / "DejaVuSans.ttf", linux / "DejaVuSans-Bold.ttf"),
        (bundled / "Vera.ttf", bundled / "VeraBd.ttf"),
    ]:
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont("BidSureBody", str(regular)))
            pdfmetrics.registerFont(TTFont("BidSureBold", str(bold)))
            return "BidSureBody", "BidSureBold"
    return "Helvetica", "Helvetica-Bold"


def _markup(value: object) -> str:
    text = re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value)
    )
    return "<br/>".join(escape(line) for line in text.splitlines()) or "&#160;"


def _pdf_report(title: str, sections: Sections, origin: str, generated: str) -> bytes:
    regular, bold = _fonts()
    stream = io.BytesIO()
    width, height = A4
    margin = 19 * mm
    document = SimpleDocTemplate(
        stream,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=25 * mm,
        bottomMargin=20 * mm,
        title=title,
        author="BidSure AI",
        subject=origin,
        pageCompression=1,
    )

    def furniture(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(FOREST)
        canvas.rect(0, height - 16 * mm, width, 16 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor("#F4F1E8"))
        canvas.setFont(bold, 12)
        canvas.drawString(margin, height - 10.2 * mm, "BidSure AI")
        canvas.setFont(regular, 9)
        canvas.drawRightString(width - margin, height - 10.2 * mm, origin)
        canvas.setStrokeColor(BRASS)
        canvas.line(margin, 14.5 * mm, width - margin, 14.5 * mm)
        canvas.setFillColor(STONE)
        canvas.setFont(regular, 8.25)
        canvas.drawString(margin, 9.5 * mm, "Generated " + generated + " UTC")
        canvas.drawRightString(width - margin, 9.5 * mm, "Page " + str(doc.page))
        canvas.restoreState()

    heading = ParagraphStyle(
        "Title", fontName=bold, fontSize=23, leading=29, textColor=FOREST
    )
    section_heading = ParagraphStyle(
        "Section",
        fontName=bold,
        fontSize=13,
        leading=18,
        textColor=FOREST,
        spaceBefore=13,
        spaceAfter=5,
        keepWithNext=True,
    )
    value_style = ParagraphStyle(
        "Value", fontName=regular, fontSize=10, leading=14, textColor=INK
    )
    label_style = ParagraphStyle(
        "Label", parent=value_style, fontName=bold, textColor=STONE
    )
    context_style = ParagraphStyle(
        "Source context",
        parent=value_style,
        fontSize=9.5,
        textColor=STONE,
        spaceBefore=6,
    )
    table_style = TableStyle(
        [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, RULE),
        ]
    )
    story = [Paragraph(_markup(title), heading), Paragraph(PROVENANCE, context_style)]
    # One flowable per row lets the layout engine split long evidence over pages.
    for section, rows in sections:
        story.append(Paragraph(_markup(section), section_heading))
        for label, value in rows or [("Records", "None")]:
            story.append(
                Table(
                    [
                        [
                            Paragraph(_markup(label), label_style),
                            Paragraph(_markup(value), value_style),
                        ]
                    ],
                    colWidths=["30%", "70%"],
                    hAlign="LEFT",
                    style=table_style,
                    splitInRow=1,
                )
            )
    story.append(Spacer(1, 1))
    document.build(story, onFirstPage=furniture, onLaterPages=furniture)
    return stream.getvalue()


def render_report(title: str, sections: Sections, fmt: str, demo: bool = True) -> bytes:
    """Render UTF-8 CSV or PDF, retaining all supplied evidence and source labels."""
    origin = "Synthetic demonstration data" if demo else "Workspace records"
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if fmt.lower() == "csv":
        return _csv_report(title, sections, origin, generated)
    if fmt.lower() == "pdf":
        return _pdf_report(title, sections, origin, generated)
    raise ValueError("Report format must be pdf or csv")
