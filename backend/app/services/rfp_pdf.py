"""Render the synthetic RFP source documents (lightweight markup) into realistic PDFs."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer
from xml.sax.saxutils import escape

INK = colors.HexColor("#1f2933")
MUTED = colors.HexColor("#52606d")
ACCENT = colors.HexColor("#334e68")

styles = {
    "title": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=ACCENT, spaceAfter=4),
    "subtitle": ParagraphStyle("s", fontName="Helvetica", fontSize=12.5, leading=16, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=ACCENT, spaceBefore=12, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=INK, spaceBefore=10, spaceAfter=4),
    "body": ParagraphStyle("b", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK, alignment=TA_LEFT, spaceAfter=4),
    "field": ParagraphStyle("f", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK, spaceAfter=1.5),
    "bullet": ParagraphStyle("bl", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK, leftIndent=12, spaceAfter=2),
}


def _footer(title: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(0.75 * inch, 0.5 * inch, f"{title} — SYNTHETIC DEMONSTRATION DOCUMENT")
        canvas.drawRightString(LETTER[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")
        canvas.restoreState()

    return draw


def render_rfp_pdf(source: Path, out_path: Path) -> Path:
    lines = source.read_text(encoding="utf-8").splitlines()
    story = []
    footer_title = "RFP"
    for raw in lines:
        line = raw.rstrip()
        if not line:
            story.append(Spacer(1, 4))
            continue
        if line.startswith("#TITLE "):
            story.append(Paragraph(escape(line[7:]), styles["title"]))
        elif line.startswith("#SUBTITLE "):
            footer_title = line[10:]
            story.append(Paragraph(escape(line[10:]), styles["subtitle"]))
        elif line.startswith("#H1 "):
            story.append(Paragraph(escape(line[4:]), styles["h1"]))
        elif line.startswith("#H2 "):
            story.append(Paragraph(escape(line[4:]), styles["h2"]))
        elif line.startswith("#PAGEBREAK"):
            story.append(PageBreak())
        elif line.startswith("- "):
            story.append(Paragraph("• " + escape(line[2:]), styles["bullet"]))
        elif ":" in line[:48] and not line.endswith("."):
            label, value = line.split(":", 1)
            story.append(Paragraph(f"<b>{escape(label)}:</b>{escape(value)}", styles["field"]))
        else:
            story.append(Paragraph(escape(line), styles["body"]))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path), pagesize=LETTER, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        topMargin=0.8 * inch, bottomMargin=0.8 * inch, title=footer_title, author="Synthetic demo data",
    )
    cb = _footer(footer_title)
    doc.build(story, onFirstPage=cb, onLaterPages=cb)
    return out_path
