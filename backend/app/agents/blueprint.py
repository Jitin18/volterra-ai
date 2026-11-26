"""Agent 2 — Blueprint matching and site-infrastructure compatibility assessment (deterministic).

This is a planning-level screen; it does not replace a site survey or licensed electrical engineering.
"""
from __future__ import annotations

import difflib

from sqlalchemy import select

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import RFP, Blueprint, Requirement, Site
from app.schemas.agents import BlueprintOutput
from app.services.catalog import blueprint_dict, products_map
from app.services.charging_sim import hhmm_to_min
from app.services.configuration_engine import eligibility
from app.services.site_model import SiteModel, build_site_model


def match_blueprint(site_name: str, location: str | None, blueprints: list[dict]) -> tuple[dict | None, float]:
    best, score = None, 0.0
    for b in blueprints:
        names = [b["site_name"], *(b.get("aliases") or [])]
        s = max(difflib.SequenceMatcher(None, site_name.lower(), n.lower()).ratio() for n in names)
        if location and b["city"].lower() in location.lower():
            s = min(1.0, s + 0.15)
        if s > score:
            best, score = b, s
    return (best, round(score, 2)) if score >= 0.6 else (None, round(score, 2))


def req_map(rows: list[Requirement]) -> dict:
    return {r.req_key: {"value": r.value, "status": r.status, "source_text": r.source_text} for r in rows}


def window_hours(m: SiteModel) -> float:
    if m.site_type == "public":
        return 2.0
    if m.arrival_window and m.departure_window:
        a0, a1 = (hhmm_to_min(x) for x in m.arrival_window.split("-"))
        d0, d1 = (hhmm_to_min(x) for x in m.departure_window.split("-"))
        return max(((d0 + d1) / 2 - (a0 + a1) / 2) / 60, 0.5)
    return float(m.charging_window_hours or 10)


def assess(m: SiteModel, blueprint: dict | None, match_score: float, products: list[dict], missing: list[str]) -> dict:
    hours = window_hours(m)
    avg_kw = m.energy_demand_kwh / 0.95 / hours if hours else 0.0
    if m.site_type == "public":
        peak = (m.min_ports or 0) * (m.min_power_per_port_kw or 0) / 0.95
    else:
        per = m.vehicle_max_dc_kw if (m.required_type == "DC" or m.preferred_type == "DC") else max(m.vehicle_max_ac_kw or 0, 0)
        peak = m.required_connectors * (per or 0) / 0.95
    cap = m.grid_capacity_kw
    util = round(avg_kw / cap * 100, 1) if cap else None
    warnings, steps = [], []
    score = 100
    if cap is None:
        score -= 30
        warnings.append("Grid capacity unknown — electrical feasibility cannot be confirmed.")
    else:
        if util and util > 100:
            score -= 40
            warnings.append(f"Average charging demand {avg_kw:,.0f} kW exceeds available capacity {cap:,.0f} kW — the charging window is insufficient at this capacity.")
        elif util and util > 75:
            score -= 15
            warnings.append(f"Average demand uses {util:.0f}% of available capacity — little headroom for growth.")
        if peak > cap:
            warnings.append(f"Unmanaged peak ({m.required_connectors} connectors at full rate ≈ {peak:,.0f} kW) exceeds {cap:,.0f} kW — "
                            "requires load management, power sharing or staggered charging.")
            score -= 5
        if not m.grid_verified:
            score -= 10
            warnings.append(f"Grid capacity source '{m.grid_capacity_source}' is not verified.")
    if m.parking_bays is not None and m.parking_bays < m.required_connectors:
        score -= 30
        warnings.append(f"Only {m.parking_bays} bays for {m.required_connectors} required connectors.")
    if blueprint:
        if blueprint.get("transformer_upgrade_required"):
            score -= 8
            warnings.append("New transformer / utility service upgrade required (long-lead utility work).")
        env = blueprint.get("environmental") or {}
        if env.get("flood_zone"):
            score -= 5
            warnings.append("Site is in a (synthetic) flood zone — elevated equipment pads required.")
        for c in blueprint.get("installation_constraints") or []:
            warnings.append(f"Installation constraint: {c}")
        score -= 2 * len(blueprint.get("installation_constraints") or [])
    else:
        score -= 25
        warnings.append("No blueprint record matched this site — site survey required.")
    for c in m.conflicts:
        score -= 5
        warnings.append(c)

    eligible, _ = eligibility(m, products)
    cats = sorted({p["category"] for p in eligible})
    missing_info = list(missing)
    if cap is not None and not m.grid_verified:
        missing_info.append("Verified utility capacity letter")
    steps.append("Commission a site survey and single-line diagram review by a licensed electrical engineer.")
    if cap is None or not m.grid_verified:
        steps.append("Request a utility capacity confirmation / interconnection pre-application.")
    if peak and cap and peak > cap:
        steps.append("Design a load-management scheme with an enforced import cap.")
    if blueprint and blueprint.get("permitting_assumptions"):
        steps.append(f"Start permitting: {blueprint['permitting_assumptions'][0]}.")
    return {
        "site_id": m.site_id, "site_name": m.name, "site_type": m.site_type, "blueprint_id": blueprint["id"] if blueprint else None,
        "match_confidence": match_score, "compatibility_score": max(0, min(100, score)), "grid_capacity_kw": cap,
        "grid_capacity_source": m.grid_capacity_source, "avg_demand_kw": round(avg_kw, 1), "peak_demand_estimate_kw": round(peak, 1),
        "capacity_utilization_pct": util, "parking_bays": m.parking_bays, "required_connectors": m.required_connectors,
        "energy_demand_kwh": round(m.energy_demand_kwh, 1), "feasible_categories": cats, "eligible_products": [p["id"] for p in eligible],
        "warnings": warnings, "missing_information": missing_info, "next_steps": steps, "assumptions": m.assumptions,
        "charging_window_hours": round(hours, 2),
    }


@agent_node("Blueprint Matching Agent", "blueprint_matching", None, BlueprintOutput)
def blueprint_matching(state: dict, ctx: AgentContext) -> AgentResult:
    with session_scope() as db:
        rfp = db.get(RFP, state["rfp_id"])
        blueprints = [blueprint_dict(b) for b in db.scalars(select(Blueprint)).all()]
        products = [p for p in products_map(db).values() if p["product_type"] == "charger"]
        all_reqs = db.scalars(select(Requirement).where(Requirement.rfp_id == rfp.id)).all()
        project = req_map([r for r in all_reqs if r.site_id is None])
        sites = db.scalars(select(Site).where(Site.rfp_id == rfp.id).order_by(Site.sequence)).all()
        matches, models = [], {}
        for site in sites:
            site_reqs = [r for r in all_reqs if r.site_id == site.id]
            bp, score = match_blueprint(site.name, site.location, blueprints)
            ctx.tool("blueprint_registry.match", site=site.name, blueprint=bp["id"] if bp else None, score=score)
            m = build_site_model(site.id, site.name, site.site_type, req_map(site_reqs), project, bp)
            missing = [f"{r.label}" for r in site_reqs if r.status == "MISSING"]
            a = assess(m, bp, score, products, missing)
            site.blueprint_id = bp["id"] if bp else None
            site.match_assessment = a
            models[site.id] = m.to_dict()
            matches.append(a)
    families = sorted({c for a in matches for c in a["feasible_categories"]})
    n_warn = sum(len(a["warnings"]) for a in matches)
    return AgentResult(
        update={"site_requirements": models, "blueprint_matches": matches},
        output={"matches": matches},
        summary=f"Matched {sum(1 for a in matches if a['blueprint_id'])}/{len(matches)} sites to blueprints; "
                f"{n_warn} infrastructure warnings; feasible charger categories: {', '.join(families) or 'none'}.",
        input_summary={"sites": [a["site_name"] for a in matches]},
        validation=[{"check": "blueprint_found", "status": "ok" if a["blueprint_id"] else "warning", "detail": a["site_name"]} for a in matches],
        metrics={"sites": len(matches), "warnings": n_warn, "avg_score": round(sum(a["compatibility_score"] for a in matches) / max(len(matches), 1))},
    )
