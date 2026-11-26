"""Professional proposal PDF rendering (ReportLab platypus)."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import BaseDocTemplate
from reportlab.platypus.frames import Frame

from app.services.proposal_builder import SECTIONS

NAVY = colors.HexColor("#0B1220")
NAVY_2 = colors.HexColor("#111C33")
CYAN = colors.HexColor("#0891B2")
CYAN_L = colors.HexColor("#22D3EE")
INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
LINE = colors.HexColor("#E2E8F0")
ZEBRA = colors.HexColor("#F8FAFC")
GREEN = colors.HexColor("#059669")
AMBER = colors.HexColor("#D97706")
RED = colors.HexColor("#DC2626")
W, H = LETTER

S = {
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=INK, spaceBefore=6, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=CYAN, spaceBefore=10, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, spaceAfter=6),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10.5, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=INK),
    "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=colors.white),
    "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=INK, leftIndent=12, bulletIndent=2, spaceAfter=3),
}


def m(x) -> str:
    v = Decimal(str(x))
    return f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"


def P(text, style="cell") -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "—")), S[style])


def table(headers: list[str], rows: list[list], widths: list[float], align_right: tuple[int, ...] = ()) -> Table:
    data = [[Paragraph(escape(h), S["th"]) for h in headers]] + [[c if isinstance(c, Paragraph) else P(c) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY_2), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    for c in align_right:
        style.append(("ALIGN", (c, 1), (c, -1), "RIGHT"))
    t.setStyle(TableStyle(style))
    return t


def kv_table(rows: list[tuple[str, str]], widths=(2.3 * inch, 4.7 * inch)) -> Table:
    t = Table([[P(k, "cellb"), P(v)] for k, v in rows], colWidths=list(widths))
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def status_par(status: str) -> Paragraph:
    color = {"PASS": GREEN, "FAIL": RED, "REVIEW": AMBER}.get(status, MUTED)
    return Paragraph(f'<font color="{color.hexval()}"><b>{escape(status)}</b></font>', S["cell"])


class NumberedCanvas(rl_canvas.Canvas):
    def __init__(self, *args, draft: bool = False, title: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []
        self._draft = draft
        self._title = title

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            if self._pageNumber > 1:
                self._chrome(total)
            super().showPage()
        super().save()

    def _chrome(self, total: int):
        self.saveState()
        self.setFillColor(NAVY)
        self.rect(0, H - 0.42 * inch, W, 0.42 * inch, stroke=0, fill=1)
        self.setFillColor(CYAN_L)
        self.setFont("Helvetica-Bold", 8.5)
        self.drawString(0.75 * inch, H - 0.27 * inch, "VOLTERRA AI")
        self.setFillColor(colors.HexColor("#CBD5E1"))
        self.setFont("Helvetica", 8)
        self.drawRightString(W - 0.75 * inch, H - 0.27 * inch, self._title[:95])
        self.setStrokeColor(LINE)
        self.line(0.75 * inch, 0.62 * inch, W - 0.75 * inch, 0.62 * inch)
        self.setFillColor(MUTED)
        self.setFont("Helvetica", 7.5)
        self.drawString(0.75 * inch, 0.45 * inch, "Synthetic demonstration proposal — products, prices and specifications are fictional.")
        self.drawRightString(W - 0.75 * inch, 0.45 * inch, f"Page {self._pageNumber} of {total}")
        if self._draft:
            self.setFillColor(colors.Color(0.86, 0.15, 0.15, alpha=0.08))
            self.setFont("Helvetica-Bold", 80)
            self.translate(W / 2, H / 2)
            self.rotate(35)
            self.drawCentredString(0, 0, "DRAFT")
        self.restoreState()


def _cover(c: rl_canvas.Canvas, content: dict, draft: bool):
    cv = content["cover"]
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(NAVY_2)
    c.rect(0, H * 0.36, W, H * 0.30, stroke=0, fill=1)
    c.setFillColor(CYAN_L)
    c.rect(0.75 * inch, H * 0.66 - 4, 1.2 * inch, 4, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(0.75 * inch, H - 1.0 * inch, "VOLTERRA AI")
    c.setFillColor(colors.HexColor("#94A3B8"))
    c.setFont("Helvetica", 9)
    c.drawString(0.75 * inch, H - 1.2 * inch, "Agentic RFP-to-Proposal Platform · Portfolio Demonstration")
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 24)
    y = H * 0.60
    for chunk in _wrap(cv["title"], 38):
        c.drawString(0.75 * inch, y, chunk)
        y -= 30
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setFont("Helvetica", 12)
    c.drawString(0.75 * inch, y - 6, f"Prepared for {cv['customer']} · {cv['industry']}")
    rows = [("Quote", f"{cv['quote_number']} (v{cv['quote_version']})"), ("Date", cv["date"]), ("Prepared by", cv["prepared_by"]),
            ("Status", "DRAFT — pending release approval" if draft else "Released")]
    y = H * 0.30
    for k, v in rows:
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 8.5)
        c.drawString(0.75 * inch, y, k.upper())
        c.setFillColor(colors.white)
        c.setFont("Helvetica", 10.5)
        c.drawString(2.0 * inch, y, v)
        y -= 20
    c.setFillColor(colors.HexColor("#64748B"))
    c.setFont("Helvetica", 7.5)
    c.drawString(0.75 * inch, 0.7 * inch, cv["disclaimer"])
    c.restoreState()


def _wrap(text: str, n: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur] if cur else lines


def render_proposal_pdf(content: dict, out_path: Path, draft: bool) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    title = content["cover"]["title"]
    doc = BaseDocTemplate(str(out_path), pagesize=LETTER, leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.85 * inch,
                          bottomMargin=0.85 * inch, title=title, author="Volterra AI (demo)")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=lambda c, d: _cover(c, content, draft)),
        PageTemplate(id="body", frames=[frame]),
    ])
    num = {k: i for i, (k, _) in enumerate(SECTIONS)}
    head = lambda key: Paragraph(f"{num[key]}. {escape(dict(SECTIONS)[key])}", S["h1"])  # noqa: E731
    story = [NextPageTemplate("body"), PageBreak()]

    # contents
    story += [Paragraph("Contents", S["h1"])]
    story += [Paragraph(f"{i}. {escape(t)}", S["body"]) for i, (k, t) in enumerate(SECTIONS) if k != "cover"]
    story += [PageBreak()]

    es = content["executive_summary"]
    story += [head("executive_summary"), Paragraph(escape(es["text"]), S["body"])]
    f = es["facts"]
    kpi = Table([[P("Sites", "small"), P("Chargers", "small"), P("Connectors", "small"), P("Total investment", "small"), P("Annual recurring", "small")],
                 [P(f["sites"], "cellb"), P(f["chargers"], "cellb"), P(f["connectors"], "cellb"), P(m(f["total"]), "cellb"), P(m(f["arr"]), "cellb")]],
                colWidths=[1.4 * inch] * 5)
    kpi.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("BACKGROUND", (0, 0), (-1, -1), ZEBRA), ("TOPPADDING", (0, 0), (-1, -1), 6)]))
    story += [Spacer(1, 6), kpi, Paragraph(f"Summary source: {es['source'].replace('_', ' ')}.", S["small"])]

    cr = content["customer_requirements"]
    story += [head("customer_requirements"), Paragraph("Site requirements as approved at the requirement review checkpoint.", S["body"]),
              table(["Site", "Location", "Demand", "Grid capacity", "Connectors"],
                    [[r["site"], r["location"], r["demand"], r["grid"], r["connectors"]] for r in cr["sites"]],
                    [1.45 * inch, 1.0 * inch, 2.35 * inch, 1.3 * inch, 0.9 * inch]),
              Paragraph("Project-level requirements", S["h2"]), kv_table(cr["project"])]

    ps = content["proposed_solution"]
    story += [head("proposed_solution"), Paragraph(escape(ps["text"]), S["body"]),
              table(["Site", "Option", "Charger", "Qty", "Connectors", "kW installed", "Feasibility"],
                    [[s["site"], s["option"], s["product"], s["chargers"], s["connectors"], f"{s['power_kw']:,.0f}", s["feasibility"]] for s in content["site_configurations"]],
                    [1.45 * inch, 0.95 * inch, 1.3 * inch, 0.45 * inch, 0.9 * inch, 0.85 * inch, 1.1 * inch], (3, 4, 5))]

    story += [PageBreak(), head("site_configurations")]
    for s in content["site_configurations"]:
        rows = [("Configuration", f"{s['option']} — {s['chargers']} × {s['product']}"),
                ("Connectors / installed power", f"{s['connectors']} connectors / {s['power_kw']:,.0f} kW"),
                ("Peak grid import (simulated)", f"{s['peak_kw']:,.0f} kW of {s['grid_kw']:,.0f} kW ({s['grid_utilization_pct']:.0f}%)" if s["grid_kw"] else f"{s['peak_kw']:,.0f} kW (capacity unknown)"),
                ("Load management", "Required — import capped by site controller" if s["load_management"] else "Not required"),
                ("Demand served (simulation)", f"{s['served']}" + (f", fleet ready by {s['fleet_ready']}" if s["fleet_ready"] else "")),
                ("Accessories", ", ".join(f"{a['qty']} × {a['product']}" for a in s["accessories"]) or "—"),
                ("Site price (site lines)", m(s["site_quote_total"]))]
        story += [KeepTogether([Paragraph(escape(s["site"]), S["h2"]), kv_table(rows), Paragraph(escape(s["rationale"]), S["small"]), Spacer(1, 6)])]

    story += [head("technical_specifications"), Paragraph("Specifications reproduced from the (synthetic) product catalog.", S["small"])]
    for t in content["technical_specifications"]:
        rows = [("Rated power", f"{t['rated_power_kw']:g} kW"), ("Connectors", f"{t['connectors']} × {', '.join(t['connector_types'])}"),
                ("Max per connector", f"{t['per_connector_max_kw']:g} kW"), ("Input voltage", ", ".join(f"{v} V" for v in t["supported_voltages_v"])),
                ("Efficiency", f"{t['efficiency'] * 100:.1f}%"), ("OCPP", ", ".join(t["ocpp"])), ("Network", ", ".join(t["network"])),
                ("Operating temperature", f"{t['temp_min_c']:g} to {t['temp_max_c']:g} °C"), ("Base warranty", f"{t['warranty_years']} years"),
                ("Lead time", f"{t['lead_time_weeks']} weeks"), ("Listings (synthetic catalog)", ", ".join(t["certifications"]))]
        story += [KeepTogether([Paragraph(escape(t["name"]), S["h2"]), kv_table(rows)])]

    story += [PageBreak(), head("infrastructure"),
              Paragraph("Planning-level assessment from structured blueprint data. It does not replace a site survey or licensed electrical engineering.", S["small"])]
    for i in content["infrastructure"]:
        items = [Paragraph(f"{escape(i['site'])} — compatibility score {i['score']}/100", S["h2"])]
        items += [Paragraph(escape(w), S["bullet"], bulletText="•") for w in i["warnings"]]
        story += [KeepTogether(items)]

    comp = content["compliance"]
    story += [head("compliance"), Paragraph(escape(comp["note"]), S["small"]),
              table(["Site", "Passed", "Review", "Mandatory failed", "Preferences unmet"],
                    [[s["site"], s["passed"], s["review"], s["failed"], s["preference_unmet"]] for s in comp["sites"]],
                    [2.6 * inch, 0.9 * inch, 0.9 * inch, 1.3 * inch, 1.3 * inch], (1, 2, 3, 4))]
    if comp["pending_validations"]:
        story += [Paragraph("Pending validations (acknowledged at technical review)", S["h2"])]
        story += [Paragraph(escape(p), S["bullet"], bulletText="•") for p in comp["pending_validations"]]
    for a in comp["acknowledgements"]:
        story += [Paragraph(escape(f"Acknowledged by {a['approver']} on {a['at'][:10]}: {a['comments'] or 'no comment'}"), S["small"])]

    cm = content["commercial"]
    story += [PageBreak(), head("commercial"),
              kv_table([("Quote", f"{cm['quote_number']} v{cm['version']}"), ("Issued / valid until", f"{cm['issue_date']} / {cm['expiration_date']}"),
                        ("Currency", cm["currency"])]), Spacer(1, 6),
              table(["#", "Description", "Qty", "Unit price", "Line total"],
                    [[l["n"], l["description"] + (" (recurring)" if l["recurring"] else ""), l["qty"].rstrip("0").rstrip("."), m(l["unit"]), m(l["total"])] for l in cm["lines"]],
                    [0.35 * inch, 3.85 * inch, 0.6 * inch, 1.1 * inch, 1.1 * inch], (2, 3, 4))]
    tot = Table([[P("Subtotal", "cellb"), P(m(cm["subtotal"]))], [P(f"Commercial discount ({cm['discount_pct']}%)", "cellb"), P("-" + m(cm["discount_amount"]))],
                 [P("TOTAL", "cellb"), P(m(cm["total"]), "cellb")], [P("of which annual recurring (year 1)", "small"), P(m(cm["annual_recurring"]), "small")]],
                colWidths=[2.6 * inch, 1.4 * inch], hAlign="RIGHT")
    tot.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEABOVE", (0, 2), (-1, 2), 1, CYAN), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    story += [Spacer(1, 6), tot, Paragraph("Prices exclude taxes, utility fees and permit fees. Calculated by the deterministic pricing engine.", S["small"])]

    tl = content["timeline"]
    story += [head("timeline"), table(["Phase", "Start", "End"], [[p["phase"], p["start"], p["end"]] for p in tl["phases"]], [4.2 * inch, 1.4 * inch, 1.4 * inch]),
              Paragraph(escape(f"Estimated completion {tl['estimated_completion']}" + (f"; RFP target {tl['rfp_target']}." if tl["rfp_target"] else ".") + " " + tl["note"]), S["small"])]

    story += [head("assumptions")] + [Paragraph(escape(a), S["bullet"], bulletText="•") for a in content["assumptions"]]

    wm = content["warranty_maintenance"]
    story += [head("warranty_maintenance"),
              table(["Product", "Base warranty", "Extension", "Total coverage"], [[w["product"], f"{w['base_warranty_years']} yr", f"+{w['extension_years']} yr", f"{w['total_years']} yr"] for w in wm["warranty"]],
                    [3.0 * inch, 1.3 * inch, 1.3 * inch, 1.4 * inch]),
              Paragraph(escape(f"Service plan: {wm['service_plan']}. Annual recurring services (year 1): {m(wm['annual_recurring'])}."), S["body"])]
    story += [head("next_steps")] + [Paragraph(escape(n), S["bullet"], bulletText="•") for n in content["next_steps"]]

    doc.build(story, canvasmaker=lambda *a, **k: NumberedCanvas(*a, draft=draft, title=title, **k))
    return out_path

