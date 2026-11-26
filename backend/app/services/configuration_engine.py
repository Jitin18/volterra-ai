"""Constraint-based candidate configuration engine.

Pipeline per site:
1. Hard technical filters on the catalog (connectors, voltage, charger type, per-port power,
   temperature, footprint, payment, OCPP, network, orderable). Exclusions are recorded.
2. Quantity search per eligible product from the minimum connector count up to the bay limit,
   with a schedule simulation for each candidate (see ``charging_sim``). Nameplate import above
   the grid limit is only allowed with site load management (adds a controller and caps import).
3. Option selection: Cost Optimized (min capex among feasible), Performance (max readiness margin /
   per-port power within a cost ceiling), Balanced (weighted score between the two).

Commercial supply constraints (lead time, warranty, certification evidence) are intentionally *not*
filtered here — they are verified independently by the compliance engine, whose failures feed
back as exclusions in a revision round.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.services.charging_sim import SimResult, depot_sessions, public_sessions, simulate
from app.services.site_model import ASSUMPTIONS, SiteModel

CENT = Decimal("0.01")
OPTION_LABELS = {"cost_optimized": "Cost Optimized", "balanced": "Balanced", "performance": "Performance Optimized"}


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Candidate:
    product: dict
    qty: int
    connectors: int
    nameplate_kw: float
    nameplate_grid_kw: float
    requires_lm: bool
    sim: SimResult
    hardware: Decimal
    installation: Decimal
    maintenance: Decimal
    items: list[dict] = field(default_factory=list)

    @property
    def capex(self) -> Decimal:
        return self.hardware + self.installation

    @property
    def margin(self) -> float:
        return self.sim.min_margin_min if self.sim.min_margin_min is not None else -1e9


def connector_ok(site: SiteModel, product: dict) -> tuple[bool, str]:
    req = set(site.connector_types)
    have = set(product.get("connector_types") or [])
    if not req:
        return True, "No connector requirement stated"
    if site.connector_mode == "any":
        ok = bool(req & have)
    else:
        ok = req <= have
    return ok, f"requires {' or '.join(sorted(req)) if site.connector_mode == 'any' else ' + '.join(sorted(req))}; offers {', '.join(sorted(have))}"


def vehicle_accept_kw(site: SiteModel, product: dict) -> float:
    return float((site.vehicle_max_ac_kw if product["category"] == "AC" else site.vehicle_max_dc_kw) or 0)


def eligibility(site: SiteModel, products: list[dict], exclude: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    exclude = exclude or set()
    eligible, excluded = [], []
    for p in products:
        if p.get("product_type") != "charger":
            continue
        reasons = []
        if p["id"] in exclude:
            reasons.append("Excluded by compliance revision feedback")
        ok, why = connector_ok(site, p)
        if not ok:
            reasons.append(f"Connector mismatch ({why})")
        if site.supply_voltage_v and site.supply_voltage_v not in (p.get("supported_voltages_v") or []):
            reasons.append(f"Input voltage {site.supply_voltage_v} V not supported")
        if site.required_type == "DC" and p["category"] not in ("DC", "HPC"):
            reasons.append("DC charging is mandatory")
        if site.required_type == "AC" and p["category"] != "AC":
            reasons.append("AC charging is mandatory")
        if site.min_power_per_port_kw and (p.get("per_connector_max_kw") or 0) < site.min_power_per_port_kw:
            reasons.append(f"Per-port maximum {p.get('per_connector_max_kw')} kW < required {site.min_power_per_port_kw:g} kW")
        if site.temp_min_c is not None and p.get("temp_min_c") is not None and p["temp_min_c"] > site.temp_min_c:
            reasons.append(f"Rated to {p['temp_min_c']} °C; site minimum {site.temp_min_c} °C")
        if site.temp_max_c is not None and p.get("temp_max_c") is not None and p["temp_max_c"] < site.temp_max_c:
            reasons.append(f"Rated to {p['temp_max_c']} °C; site maximum {site.temp_max_c} °C")
        if site.max_footprint_m2 and (p.get("footprint_m2") or 0) > site.max_footprint_m2:
            reasons.append(f"Footprint {p['footprint_m2']} m² exceeds site limit {site.max_footprint_m2} m²")
        if site.payment_required and not p.get("payment_terminal_support"):
            reasons.append("No contactless payment terminal option")
        if site.ocpp_version and site.ocpp_version not in (p.get("ocpp") or []):
            reasons.append(f"OCPP {site.ocpp_version} not supported")
        if site.network_required and not set(site.network_required) <= set(p.get("network") or []):
            reasons.append(f"Network {', '.join(site.network_required)} not supported")
        if p.get("availability") == "End of Sale":
            reasons.append("End of Sale — not orderable")
        if vehicle_accept_kw(site, p) <= 0:
            reasons.append("Vehicle acceptance rate for this charger category unknown")
        if reasons:
            excluded.append({"product_id": p["id"], "name": p["name"], "reasons": reasons})
        else:
            eligible.append(p)
    return eligible, excluded


def sessions_for(site: SiteModel, product: dict):
    accept = vehicle_accept_kw(site, product)
    if site.site_type == "public":
        return public_sessions(
            int(site.peak_hour_sessions or 0), ASSUMPTIONS["public_peak_window_hours"], ASSUMPTIONS["public_peak_window_start"],
            float(site.session_energy_kwh or 0), float(site.dwell_minutes or 30), accept,
        )
    return depot_sessions(int(site.fleet_size or 0), float(site.daily_energy_kwh or 0), site.arrival_window, site.departure_window, accept)


def evaluate(site: SiteModel, product: dict, qty: int, accessories: dict[str, dict]) -> Candidate | None:
    eff = float(product.get("efficiency") or 0.95)
    nameplate = qty * float(product["rated_power_kw"])
    nameplate_grid = nameplate / eff
    cap = site.grid_capacity_kw
    requires_lm = cap is not None and nameplate_grid > cap
    if requires_lm and not product.get("load_management_support"):
        return None
    sim = simulate(
        sessions_for(site, product), qty, int(product["connectors"]), float(product["rated_power_kw"]),
        float(product["per_connector_max_kw"]), eff, cap if requires_lm else None, site.rotation_allowed,
        public=site.site_type == "public",
    )
    labor = Decimal(str(site.labor_cost_factor))
    hw = money(Decimal(product["unit_price"]) * qty)
    inst = money(Decimal(product["install_cost"]) * qty * labor)
    maint = money(Decimal(product["annual_maintenance"]) * qty)
    items = [{"product_id": product["id"], "quantity": qty, "role": "charger"}]
    if requires_lm:
        lmc = accessories["VT-LMC"]
        hw += money(lmc["unit_price"])
        inst += money(Decimal(lmc["install_cost"]) * labor)
        maint += money(lmc["annual_maintenance"])
        items.append({"product_id": "VT-LMC", "quantity": 1, "role": "load_management", "notes": f"Import cap {cap:g} kW"})
    if site.payment_required:
        pay = accessories["VT-PAY"]
        hw += money(Decimal(pay["unit_price"]) * qty)
        inst += money(Decimal(pay["install_cost"]) * qty * labor)
        maint += money(Decimal(pay["annual_maintenance"]) * qty)
        items.append({"product_id": "VT-PAY", "quantity": qty, "role": "payment"})
    if "LTE" in site.network_required:
        lte = accessories["VT-LTE"]
        hw += money(lte["unit_price"])
        inst += money(Decimal(lte["install_cost"]) * labor)
        items.append({"product_id": "VT-LTE", "quantity": 1, "role": "connectivity"})
    items.append({"product_id": "VT-CMS", "quantity": qty * int(product["connectors"]), "role": "software", "notes": "Per port per year"})
    return Candidate(product, qty, qty * int(product["connectors"]), nameplate, nameplate_grid, requires_lm, sim, hw, inst, maint, items)


def search(site: SiteModel, eligible: list[dict], accessories: dict[str, dict]) -> list[Candidate]:
    out: list[Candidate] = []
    for p in eligible:
        per = int(p["connectors"])
        q_min = max(1, math.ceil(site.required_connectors / per))
        bays = site.parking_bays or 10_000
        q_max = bays // per
        if q_max < q_min:
            continue
        extra_after_feasible = 0
        q = q_min
        while q <= q_max:
            c = evaluate(site, p, q, accessories)
            if c is not None:
                if site.grid_capacity_kw and c.nameplate_grid_kw > 4.0 * site.grid_capacity_kw:
                    break  # grossly oversized vs grid; adding chargers only adds idle capacity
                out.append(c)
                if c.sim.feasible:
                    extra_after_feasible += 1
                    if extra_after_feasible > 4:
                        break
            q += 1 if q < q_min + 6 else max(1, q // 6)
    return out


def _distinct(a: Candidate, b: Candidate) -> bool:
    return not (a.product["id"] == b.product["id"] and a.qty == b.qty)


def select_options(site: SiteModel, cands: list[Candidate]) -> list[tuple[str, Candidate]]:
    feasible = [c for c in cands if c.sim.feasible]
    if not feasible:
        ranked = sorted(cands, key=lambda c: (-c.sim.completion_pct, -c.sim.energy_delivered_kwh, c.capex))
        picks, seen = [], set()
        for c in ranked:
            if c.product["id"] in seen:
                continue
            seen.add(c.product["id"])
            picks.append(c)
            if len(picks) == 3:
                break
        return list(zip(["performance", "balanced", "cost_optimized"], picks))

    pref = site.preferred_type
    cost = min(feasible, key=lambda c: (c.capex, -c.margin))
    cap = site.grid_capacity_kw

    def sane(c: Candidate, cost_mult: float) -> bool:
        # Plausibility band: no more than 2x grid nameplate behind load management, bounded capex.
        return c.capex <= cost.capex * Decimal(str(cost_mult)) and (cap is None or c.nameplate_grid_kw <= 2.0 * cap)

    other_product = [c for c in feasible if c.product["id"] != cost.product["id"]]
    perf_pool = (
        [c for c in other_product if sane(c, 2.5)]
        or [c for c in feasible if _distinct(c, cost) and sane(c, 2.5)]
        or other_product
        or [c for c in feasible if _distinct(c, cost)]
    )
    perf = None
    if perf_pool:
        def perf_key(c: Candidate):
            pref_match = 0 if (not pref or c.product["category"] == pref or (pref == "DC" and c.product["category"] == "HPC")) else 1
            return (round(-c.margin / 30), -float(c.product["per_connector_max_kw"]), pref_match, c.capex)
        perf = min(perf_pool, key=perf_key)

    base = [c for c in feasible if _distinct(c, cost) and (perf is None or _distinct(c, perf))]
    used = {cost.product["id"], perf.product["id"] if perf else None}
    within = lambda c: (perf is None or c.capex <= perf.capex) and sane(c, 2.0)  # noqa: E731
    bal_pool = (
        [c for c in base if c.product["id"] not in used and within(c)]
        or [c for c in base if within(c)]
        or [c for c in base if perf is None or c.capex <= perf.capex]
        or base
    )
    bal = None
    if bal_pool:
        capex_vals = [float(c.capex) for c in feasible]
        margin_vals = [max(c.margin, 0) for c in feasible]
        lo, hi = min(capex_vals), max(capex_vals)
        mlo, mhi = min(margin_vals), max(margin_vals)

        def bal_score(c: Candidate) -> float:
            nc = (float(c.capex) - lo) / (hi - lo) if hi > lo else 0
            nm = 1 - ((max(c.margin, 0) - mlo) / (mhi - mlo) if mhi > mlo else 1)
            s = 0.5 * nc + 0.5 * nm
            if c.requires_lm:
                s += 0.08
            if pref and c.product["category"] != pref and not (pref == "DC" and c.product["category"] == "HPC"):
                s += 0.25
            if c.margin < 60:
                s += 0.2
            return s

        bal = min(bal_pool, key=bal_score)
    if bal and perf and bal.capex > perf.capex:
        bal, perf = perf, bal  # keep labels monotonic in cost
    out = [("cost_optimized", cost)]
    if bal:
        out.append(("balanced", bal))
    if perf:
        out.append(("performance", perf))
    return out


def describe(site: SiteModel, key: str, c: Candidate, others: list[Candidate]) -> tuple[list[str], list[str], str]:
    """Deterministic advantages / trade-offs / rationale grounded in computed metrics."""
    p = c.product
    adv, trade = [], []
    cheapest = min([c, *others], key=lambda x: x.capex)
    if c is cheapest:
        adv.append("Lowest capital cost of the options")
    else:
        delta = c.capex - cheapest.capex
        trade.append(f"${delta:,.0f} higher capex than the lowest-cost option")
    if c.sim.min_margin_min is not None:
        if c.sim.min_margin_min >= 120:
            adv.append(f"{c.sim.min_margin_min / 60:.1f} h readiness buffer before first departure")
        elif site.site_type == "depot":
            trade.append(f"Tight schedule: worst-case vehicle completes {c.sim.min_margin_min:.0f} min before departure")
    if c.requires_lm:
        trade.append(f"Relies on load management to cap import at {site.grid_capacity_kw:g} kW (nameplate {c.nameplate_grid_kw:,.0f} kW)")
    elif site.grid_capacity_kw:
        adv.append(f"Nameplate import {c.nameplate_grid_kw:,.0f} kW fits within {site.grid_capacity_kw:g} kW without curtailment")
    if p["category"] == "AC":
        trade.append("AC charging: slower turnaround; no opportunity fast-charging")
    if p["category"] in ("DC", "HPC") and float(p["per_connector_max_kw"]) >= 150:
        adv.append(f"Up to {p['per_connector_max_kw']:g} kW per connector for fast turnaround")
    if site.preferred_type and p["category"] != site.preferred_type and not (site.preferred_type == "DC" and p["category"] == "HPC"):
        trade.append(f"Does not match preferred charger type ({site.preferred_type})")
    if c.sim.max_queue > 0 and site.rotation_allowed and site.site_type == "depot":
        trade.append(f"Requires overnight vehicle rotation (peak queue {c.sim.max_queue} vehicles)")
    if c.connectors >= (site.fleet_size or 0) and site.site_type == "depot":
        adv.append("One connector per vehicle — no yard rotation needed")
    spare = c.connectors - site.required_connectors
    if spare > 0:
        adv.append(f"{spare} spare connector{'s' if spare > 1 else ''} above the minimum (N+{spare} redundancy)")
    if not c.sim.feasible:
        trade.insert(0, f"Infeasible: only {c.sim.completed}/{c.sim.vehicles} {'sessions' if site.site_type == 'public' else 'vehicles'} fully served")

    util = c.sim.peak_grid_kw / site.grid_capacity_kw * 100 if site.grid_capacity_kw else None
    ready = f"; fleet ready by {c.sim.fleet_ready}" if c.sim.fleet_ready else ""
    rationale = (
        f"{OPTION_LABELS[key]}: {c.qty} × {p['name']} ({c.connectors} connectors, {c.nameplate_kw:,.0f} kW nameplate). "
        f"Simulation served {c.sim.completed}/{c.sim.vehicles} {'sessions' if site.site_type == 'public' else 'vehicles'} "
        f"({c.sim.energy_delivered_kwh:,.0f} of {c.sim.energy_required_kwh:,.0f} kWh){ready}. "
        + (f"Peak import {c.sim.peak_grid_kw:,.0f} kW = {util:.0f}% of available {site.grid_capacity_kw:g} kW." if util is not None
           else f"Peak import {c.sim.peak_grid_kw:,.0f} kW; grid capacity unknown.")
    )
    return adv, trade, rationale


def generate(site: SiteModel, products: list[dict], exclude: set[str] | None = None) -> dict:
    accessories = {p["id"]: p for p in products if p.get("product_type") != "charger"}
    eligible, excluded = eligibility(site, products, exclude)
    cands = search(site, eligible, accessories)
    picks = select_options(site, cands)
    options = []
    all_c = [c for _, c in picks]
    for key, c in picks:
        adv, trade, rationale = describe(site, key, c, [o for o in all_c if o is not c])
        status = "INFEASIBLE" if not c.sim.feasible else ("PROVISIONAL" if site.provisional else "FEASIBLE")
        cap = site.grid_capacity_kw
        options.append({
            "option_key": key,
            "option_label": OPTION_LABELS[key],
            "product_id": c.product["id"],
            "product_name": c.product["name"],
            "category": c.product["category"],
            "num_chargers": c.qty,
            "num_connectors": c.connectors,
            "total_power_kw": c.nameplate_kw,
            "nameplate_grid_kw": round(c.nameplate_grid_kw, 1),
            "max_concurrent_sessions": c.qty * int(c.product.get("max_sessions") or c.product["connectors"]),
            "energy_demand_kwh": round(site.energy_demand_kwh, 1),
            "energy_delivered_kwh": c.sim.energy_delivered_kwh,
            "peak_grid_load_kw": c.sim.peak_grid_kw,
            "grid_capacity_kw": cap,
            "grid_utilization_pct": round(c.sim.peak_grid_kw / cap * 100, 1) if cap else 0.0,
            "nameplate_utilization_pct": round(c.nameplate_grid_kw / cap * 100, 1) if cap else 0.0,
            "requires_load_management": c.requires_lm,
            "hardware_cost": str(c.hardware),
            "installation_cost": str(c.installation),
            "annual_maintenance_cost": str(c.maintenance),
            "feasibility_status": status,
            "simulation": c.sim.to_dict(),
            "items": c.items,
            "advantages": adv,
            "tradeoffs": trade,
            "rationale": rationale,
            "assumptions": list(site.assumptions),
        })
    rec = next((o for o in options if o["option_key"] == "balanced" and o["feasibility_status"] != "INFEASIBLE"), None) or (
        next((o for o in options if o["feasibility_status"] != "INFEASIBLE"), None))
    for o in options:
        o["is_recommended"] = o is rec
    order = {"cost_optimized": 0, "balanced": 1, "performance": 2}
    options.sort(key=lambda o: order[o["option_key"]])
    return {
        "options": options,
        "eligible_products": [p["id"] for p in eligible],
        "eligible_families": sorted({p["name"] for p in eligible}),
        "excluded_products": excluded,
        "candidates_evaluated": len(cands),
        "feasible_candidates": sum(1 for c in cands if c.sim.feasible),
    }
