"""Proposal content assembly from approved records only, plus automated consistency checks.

Single source of truth: the approved quote (and its lines), the selected configurations, the
latest compliance round, blueprint assessments and the catalog. Nothing in the proposal is
invented here; gaps are surfaced as assumptions or pending validations.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Approval, ComplianceResult, Configuration, Quote, WorkflowExecution
from app.services.catalog import products_map
from app.services.llm import LLMClient, LLMUnavailable, numbers_grounded

SECTIONS = [
    ("cover", "Cover Page"), ("executive_summary", "Executive Summary"), ("customer_requirements", "Customer Requirements"),
    ("proposed_solution", "Proposed Charging Solution"), ("site_configurations", "Site-by-Site Configuration"),
    ("technical_specifications", "Technical Specifications"), ("infrastructure", "Infrastructure Considerations"),
    ("compliance", "Compliance Assessment"), ("commercial", "Commercial Quotation"), ("timeline", "Implementation Timeline"),
    ("assumptions", "Assumptions and Dependencies"), ("warranty_maintenance", "Warranty and Maintenance"), ("next_steps", "Next Steps"),
]
SECTION_NO = {k: i for i, (k, _) in enumerate(SECTIONS)}  # cover page is 0
UNSUPPORTED = re.compile(r"\b(guarantee[sd]?|fully certified|certified compliant|100% uptime|risk[- ]free|will never fail|officially approved)\b", re.I)
SPEC_KEYS = ["rated_power_kw", "connectors", "connector_types", "per_connector_max_kw", "supported_voltages_v", "efficiency", "ocpp",
             "network", "warranty_years", "lead_time_weeks", "temp_min_c", "temp_max_c", "certifications"]


def _money(x) -> str:
    return f"${Decimal(str(x)):,.2f}"


def _weeks(text: str) -> int:
    nums: list[int] = []
    for low, high in re.findall(r"(\d+)\s*(?:-\s*(\d+))?\s*weeks", text):
        nums.append(int(high or low))
    return max(nums) if nums else 0


def latest_compliance(db: Session, workflow_id: str, config_ids: list[str]) -> list[ComplianceResult]:
    rnd = db.scalar(select(func.max(ComplianceResult.evaluation_round)).where(ComplianceResult.workflow_id == workflow_id))
    return db.scalars(select(ComplianceResult).where(ComplianceResult.workflow_id == workflow_id, ComplianceResult.evaluation_round == rnd,
                                                     ComplianceResult.configuration_id.in_(config_ids))).all()


def build_content(db: Session, workflow_id: str, site_models: dict[str, dict], llm: LLMClient | None = None) -> dict:
    wf = db.get(WorkflowExecution, workflow_id)
    opp, acct = wf.opportunity, wf.opportunity.account
    quote = db.scalar(select(Quote).where(Quote.workflow_id == workflow_id, Quote.status == "Approved").order_by(Quote.version.desc()))
    if quote is None:
        raise ValueError("No approved quote — proposal cannot be generated")
    cfg_ids = quote.pricing_snapshot.get("configuration_ids", [])
    configs = sorted([db.get(Configuration, c) for c in cfg_ids], key=lambda c: c.site.sequence)
    products = products_map(db)
    comp = latest_compliance(db, workflow_id, cfg_ids)
    approvals = db.scalars(select(Approval).where(Approval.workflow_id == workflow_id).order_by(Approval.created_at)).all()
    models = [site_models.get(c.site_id, {}) for c in configs]
    proj = models[0] if models else {}

    total_chargers = sum(c.num_chargers for c in configs)
    total_conn = sum(c.num_connectors for c in configs)
    total_kw = sum(c.total_power_kw for c in configs)
    fleet = sum((m.get("fleet_size") or 0) for m in models)

    # --- requirements
    req_rows = []
    for c, m in zip(configs, models):
        if m.get("site_type") == "public":
            demand = f"{m.get('min_ports')} ports ≥{m.get('min_power_per_port_kw')} kW; {m.get('peak_hour_sessions')} sessions/h peak"
        else:
            demand = f"{m.get('fleet_size')} vehicles × {m.get('daily_energy_kwh')} kWh; arrive {m.get('arrival_window')}, depart {m.get('departure_window')}"
        req_rows.append({"site": c.site.name, "location": c.site.location, "demand": demand,
                         "grid": f"{m['grid_capacity_kw']:,.0f} kW ({m.get('grid_capacity_source')})" if m.get("grid_capacity_kw") else "Not provided",
                         "connectors": " / ".join(m.get("connector_types") or []) or "—"})
    project_reqs = [
        ("Communication protocol", f"OCPP {proj.get('ocpp_version')}" if proj.get("ocpp_version") else "Not specified"),
        ("Network connectivity", ", ".join(proj.get("network_required") or []) or "Not specified"),
        ("Certification", ", ".join(proj.get("certifications") or []) or "Not specified"),
        ("Warranty", f"{proj.get('warranty_years')} years" if proj.get("warranty_years") else "Not specified"),
        ("Uptime SLA", f"{proj.get('uptime_sla_pct')}%" if proj.get("uptime_sla_pct") else "Not specified"),
        ("Equipment delivery deadline", proj.get("delivery_deadline") or "Not specified"),
        ("Payment integration", "Required" if proj.get("payment_required") else "Not required"),
        ("Buy America", "Required" if proj.get("buy_america") else "Not required"),
    ]

    # --- site configurations / spec table
    lines_by_site: dict[str, Decimal] = {}
    for ln in quote.lines:
        if ln.site_id:
            lines_by_site[ln.site_id] = lines_by_site.get(ln.site_id, Decimal(0)) + ln.line_total
    site_cfgs, used = [], {}
    for c, m in zip(configs, models):
        sim = c.metrics.get("simulation", {})
        p = products[c.primary_product_id]
        used[p["id"]] = p
        site_cfgs.append({
            "site_id": c.site_id, "site": c.site.name, "option": c.option_label, "product": p["name"], "product_id": p["id"],
            "chargers": c.num_chargers, "connectors": c.num_connectors, "power_kw": c.total_power_kw, "peak_kw": c.peak_grid_load_kw,
            "grid_kw": c.grid_capacity_kw, "grid_utilization_pct": c.grid_utilization_pct, "load_management": c.requires_load_management,
            "served": f"{sim.get('completed')}/{sim.get('vehicles')}", "fleet_ready": sim.get("fleet_ready"), "feasibility": c.feasibility_status,
            "site_quote_total": str(lines_by_site.get(c.site_id, Decimal(0))), "rationale": c.rationale,
            "accessories": [{"product": products[i.product_id]["name"], "qty": i.quantity} for i in c.items if i.role not in ("charger", "software")],
        })
    tech = [{"product_id": pid, "name": p["name"], **{k: p.get(k) for k in SPEC_KEYS}} for pid, p in used.items()]

    # --- infrastructure
    infra = []
    for c in configs:
        a = c.site.match_assessment or {}
        bp = c.site.blueprint
        infra.append({"site": c.site.name, "score": a.get("compatibility_score"), "warnings": a.get("warnings", []),
                      "next_steps": a.get("next_steps", []), "existing": (bp.existing_infrastructure if bp else []),
                      "permitting": (bp.permitting_assumptions if bp else [])})

    # --- compliance
    comp_sites = []
    pending = []
    for c in configs:
        rows = [r for r in comp if r.configuration_id == c.id]
        comp_sites.append({
            "site": c.site.name, "passed": sum(r.status == "PASS" for r in rows), "failed": sum(r.status == "FAIL" and r.mandatory for r in rows),
            "review": sum(r.status == "REVIEW" for r in rows), "preference_unmet": sum(r.status == "FAIL" and not r.mandatory for r in rows),
            "rules": [{"rule_id": r.rule_id, "name": r.rule.name, "status": r.status, "mandatory": r.mandatory, "explanation": r.explanation} for r in rows if r.status != "NOT_APPLICABLE"],
        })
        pending += [f"{c.site.name}: {r.rule.name} — {r.explanation}" for r in rows if r.status == "REVIEW"]
    review_ack = [a for a in approvals if a.approval_type == "compliance_review"]

    # --- commercial
    t = quote.pricing_snapshot["totals"]
    commercial = {
        "quote_id": quote.id, "quote_number": quote.quote_number, "version": quote.version, "issue_date": quote.issue_date.isoformat(),
        "expiration_date": quote.expiration_date.isoformat(), "currency": quote.currency, "subtotal": str(quote.subtotal),
        "discount_pct": str(quote.discount_pct), "discount_amount": str(quote.discount_amount), "total": str(quote.total),
        "annual_recurring": str(quote.annual_recurring), "breakdown": t,
        "lines": [{"n": l.line_number, "description": l.description, "category": l.category, "qty": str(l.quantity),
                   "unit": str(l.unit_price), "total": str(l.line_total), "recurring": l.recurring} for l in quote.lines],
    }

    # --- timeline (indicative)
    award = date.fromisoformat(proj["award_date"]) if proj.get("award_date") else date.today()
    permit_w = max([_weeks(" ".join(i["permitting"])) for i in infra] + [6])
    lead_w = max(int(p.get("lead_time_weeks") or 0) for p in used.values()) if used else 0
    start_install = award + timedelta(weeks=max(permit_w, lead_w))
    install_w = max(2 + min(10, c.num_chargers // 4) for c in configs) if configs else 4
    commission = start_install + timedelta(weeks=install_w)
    done = commission + timedelta(weeks=2)
    timeline = [
        {"phase": "Contract award (per RFP)", "start": award.isoformat(), "end": award.isoformat()},
        {"phase": "Detailed engineering, site surveys & permitting", "start": award.isoformat(), "end": (award + timedelta(weeks=permit_w)).isoformat()},
        {"phase": f"Equipment manufacturing & delivery (max lead time {lead_w} weeks, synthetic)", "start": award.isoformat(), "end": (award + timedelta(weeks=lead_w)).isoformat()},
        {"phase": "Installation (sites in parallel)", "start": start_install.isoformat(), "end": commission.isoformat()},
        {"phase": "Commissioning, load-management tuning & handover", "start": commission.isoformat(), "end": done.isoformat()},
    ]
    target = proj.get("target_completion")

    # --- assumptions
    assumptions = []
    for c, m in zip(configs, models):
        assumptions += [f"{c.site.name}: {a}" for a in m.get("assumptions", [])]
        assumptions += [f"{c.site.name}: {a}" for a in m.get("conflicts", [])]
    assumptions += [
        "All product specifications, prices and lead times are synthetic demonstration data.",
        "Infrastructure costs are planning allowances pending site surveys and utility design; taxes, utility fees and permits are excluded.",
        "Charging feasibility is based on a deterministic schedule simulation using RFP-stated windows and energy needs; battery taper is not modelled.",
        "This proposal does not constitute electrical engineering certification or regulatory approval.",
    ]

    # --- warranty & maintenance
    wm = []
    for p in used.values():
        ext = max(0, int(proj.get("warranty_years") or 0) - int(p.get("warranty_years") or 0))
        wm.append({"product": p["name"], "base_warranty_years": p.get("warranty_years"),
                   "extension_years": min(ext, int(p.get("max_warranty_extension_years") or 0)), "total_years": (p.get("warranty_years") or 0) + min(ext, int(p.get("max_warranty_extension_years") or 0))})
    sla = "Premium Uptime Package (97% target)" if quote.pricing_inputs.get("premium_sla") else "Standard Maintenance Plan (95% target)"

    facts = {
        "customer": acct.name, "sites": len(configs), "fleet": fleet, "chargers": total_chargers, "connectors": total_conn, "kw": total_kw,
        "total": str(quote.total), "arr": str(quote.annual_recurring), "pending": len(pending),
    }
    exec_summary, exec_source = _executive_summary(facts, site_cfgs, comp_sites, target, done, llm)

    content = {
        "cover": {"title": f"EV Charging Infrastructure Proposal — {opp.name}", "customer": acct.name, "industry": acct.industry,
                  "opportunity": opp.name, "quote_number": quote.quote_number, "quote_version": quote.version, "date": date.today().isoformat(),
                  "prepared_by": "Volterra AI Solutions Engineering (portfolio demonstration)",
                  "disclaimer": "Synthetic demonstration document. Not an offer from any real manufacturer."},
        "executive_summary": {"text": exec_summary, "source": exec_source, "facts": facts},
        "customer_requirements": {"sites": req_rows, "project": project_reqs},
        "proposed_solution": {"text": (f"{total_chargers} chargers ({total_conn} connectors, {total_kw:,.0f} kW installed) across {len(configs)} site(s), "
                                       "networked on the Volterra Charge Management Software with site-level load management where required."),
                              "totals": {"chargers": total_chargers, "connectors": total_conn, "power_kw": total_kw}},
        "site_configurations": site_cfgs,
        "technical_specifications": tech,
        "infrastructure": infra,
        "compliance": {"sites": comp_sites, "pending_validations": pending,
                       "acknowledgements": [{"approver": a.approver, "comments": a.comments, "at": a.created_at.isoformat()} for a in review_ack],
                       "note": "Deterministic rule evaluation against synthetic catalog data; not regulatory certification."},
        "commercial": commercial,
        "timeline": {"phases": timeline, "estimated_completion": done.isoformat(), "rfp_target": target,
                     "note": "Indicative schedule subject to permitting, utility work and site surveys."},
        "assumptions": assumptions,
        "warranty_maintenance": {"warranty": wm, "service_plan": sla, "annual_recurring": str(quote.annual_recurring)},
        "next_steps": [
            f"Customer review of this proposal and clarification of open items listed in Section {SECTION_NO['assumptions']}.",
            "Site surveys and utility capacity confirmation for each site.",
            "Final engineering design and load-management scheme approval.",
            f"Contract execution before quote expiry ({quote.expiration_date.isoformat()}).",
        ],
    }
    content["consistency"] = check_consistency(content, quote, configs, products)
    return content


def _executive_summary(facts: dict, site_cfgs: list[dict], comp_sites: list[dict], target, done: date, llm: LLMClient | None) -> tuple[str, str]:
    fleet_txt = f" serving a fleet of {facts['fleet']} vehicles" if facts["fleet"] else ""
    review = sum(s["review"] for s in comp_sites)
    template = (
        f"{facts['customer']} has requested charging infrastructure for {facts['sites']} site(s){fleet_txt}. We propose "
        f"{facts['chargers']} chargers with {facts['connectors']} connectors ({facts['kw']:,.0f} kW installed), selected by a "
        f"constraint-based configuration engine and validated with a vehicle-level charging schedule simulation at each site. "
        f"The total one-time and year-one investment is {_money(facts['total'])}, with {_money(facts['arr'])} in annual recurring "
        f"software and maintenance services. All mandatory requirements were evaluated with a deterministic rule set; no mandatory "
        f"rule is failing and {review} item(s) are pending customer or engineering validation (Section {SECTION_NO['compliance']}). "
        f"Indicative completion is {done.isoformat()}" + (f" against the RFP target of {target}." if target else ".")
    )
    if llm is None or not llm.is_live:
        return template, "deterministic_template"
    system = ("Rewrite the executive summary for an enterprise EV-charging proposal in <=130 words. Use ONLY the facts provided; keep all "
              "numbers exactly; no guarantees, no certification claims, no new numbers. Return JSON {\"summary\": \"...\"}.")
    try:
        out = llm.complete_json("proposal_executive_summary", system, json.dumps({"facts": facts, "draft": template}), max_tokens=3000)
        text = str(out.get("summary", "")).strip()
        nums_ok = numbers_grounded(text, template + " " + json.dumps(facts))
        if text and nums_ok and not UNSUPPORTED.search(text):
            return text, f"llm:{llm.calls[-1].model}"
    except LLMUnavailable:
        pass
    return template, "deterministic_template"


def all_text(content: dict) -> str:
    return json.dumps({k: v for k, v in content.items() if k != "consistency"}, default=str)


def check_consistency(content: dict, quote: Quote, configs: list[Configuration], products: dict) -> dict:
    checks = []
    present = [k for k, _ in SECTIONS if content.get(k)]
    checks.append({"check": "required_sections", "passed": len(present) == len(SECTIONS), "detail": f"{len(present)}/{len(SECTIONS)} sections"})
    ok_total = Decimal(content["commercial"]["total"]) == quote.total and sum(Decimal(l["total"]) for l in content["commercial"]["lines"]) == quote.total
    checks.append({"check": "pricing_consistency", "passed": ok_total, "detail": f"Proposal total {content['commercial']['total']} vs quote {quote.total}"})
    hw_qty = {}
    for l in quote.lines:
        if l.category == "Hardware" and l.product_id:
            hw_qty[l.product_id] = hw_qty.get(l.product_id, 0) + int(l.quantity)
    cfg_qty = {}
    for s in content["site_configurations"]:
        cfg_qty[s["product_id"]] = cfg_qty.get(s["product_id"], 0) + int(s["chargers"])
    checks.append({"check": "configuration_quote_match", "passed": hw_qty == cfg_qty, "detail": f"quote {hw_qty} vs proposal {cfg_qty}"})
    spec_ok = all(all(t.get(k) == products[t["product_id"]].get(k) for k in SPEC_KEYS) for t in content["technical_specifications"])
    checks.append({"check": "specifications_match_catalog", "passed": spec_ok, "detail": f"{len(content['technical_specifications'])} products checked"})
    site_ok = all(Decimal(s["site_quote_total"]) == sum((l.line_total for l in quote.lines if l.site_id == s["site_id"]), Decimal(0))
                  for s in content["site_configurations"])
    checks.append({"check": "site_pricing_consistency", "passed": site_ok, "detail": "Per-site totals reconcile to quote lines"})
    claims = sorted({m.group(0) for m in UNSUPPORTED.finditer(all_text(content))})
    checks.append({"check": "unsupported_claims", "passed": not claims, "detail": ", ".join(claims) or "none found"})
    no_fail = all(s["failed"] == 0 for s in content["compliance"]["sites"])
    checks.append({"check": "no_failed_mandatory_rules", "passed": no_fail, "detail": "Mandatory failures block proposal release"})
    return {"passed": all(c["passed"] for c in checks), "checks": checks}
