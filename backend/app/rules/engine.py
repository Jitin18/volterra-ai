"""Deterministic compliance rule engine.

Each rule is a pure function ``(ctx) -> RuleOutcome``. Missing evidence yields REVIEW, never PASS.
Outcomes reflect consistency with the RFP against *synthetic* catalog data and are not regulatory
certification.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache

from app.config import DATA_DIR
from app.services.configuration_engine import connector_ok
from app.services.site_model import SiteModel

PASS, FAIL, REVIEW, NA = "PASS", "FAIL", "REVIEW", "NOT_APPLICABLE"
STANDARD_SLA_PCT = 95.0
PREMIUM_SLA_PCT = 97.0
LEAD_TIME_REVIEW_BUFFER_WEEKS = 2


@lru_cache
def rule_definitions() -> dict[str, dict]:
    data = json.loads((DATA_DIR / "compliance" / "rules.json").read_text())
    return {r["id"]: r for r in data["rules"]}


@dataclass
class RuleOutcome:
    rule_id: str
    name: str
    requirement: str
    observed: str
    expected: str
    status: str
    explanation: str
    evidence: str
    severity: str
    mandatory: bool
    recommended_action: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Ctx:
    site: SiteModel
    option: dict
    product: dict


def _o(rule_id: str, requirement: str, observed: str, expected: str, status: str, explanation: str, evidence: str,
       action: str | None = None, mandatory: bool | None = None) -> RuleOutcome:
    d = rule_definitions()[rule_id]
    return RuleOutcome(rule_id, d["name"], requirement, observed, expected, status, explanation, evidence, d["severity"],
                       d["mandatory"] if mandatory is None else mandatory, action)


def r_connector(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.connector_types:
        return _o("CR-001", "Connector standard", ", ".join(p["connector_types"]), "Not specified", REVIEW,
                  "RFP does not specify a connector standard.", "No connector requirement extracted.", "Confirm connector standard with customer.")
    ok, why = connector_ok(s, p)
    exp = (" or " if s.connector_mode == "any" else " + ").join(s.connector_types)
    return _o("CR-001", "Connector standard", ", ".join(p["connector_types"]), exp, PASS if ok else FAIL,
              f"Charger {'meets' if ok else 'does not meet'} the connector requirement ({why}).",
              f"Catalog {p['id']}.connector_types = {p['connector_types']}", None if ok else "Select a charger offering the required connectors.")


def r_voltage(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    assumed = any("Supply voltage" in a for a in s.assumptions)
    ok = s.supply_voltage_v in (p.get("supported_voltages_v") or [])
    status = (REVIEW if assumed else PASS) if ok else FAIL
    return _o("CR-002", "Site supply voltage", f"Supports {p.get('supported_voltages_v')} V", f"{s.supply_voltage_v} V",
              status, ("Voltage supported" + (" but site voltage was assumed, not stated." if assumed else ".")) if ok
              else f"Charger does not accept {s.supply_voltage_v} V input.",
              f"Catalog {p['id']}.supported_voltages_v; site voltage source: {'assumption' if assumed else 'RFP/blueprint'}",
              None if status == PASS else ("Confirm site voltage." if ok else "Select a charger rated for the site voltage or add transformation."))


def r_grid(c: Ctx) -> RuleOutcome:
    s, o = c.site, c.option
    cap = s.grid_capacity_kw
    peak = float(o["peak_grid_load_kw"])
    nameplate = float(o["nameplate_grid_kw"])
    if cap is None:
        return _o("CR-003", "Available grid capacity", f"Peak import {peak:,.0f} kW", "Unknown", REVIEW,
                  "Grid capacity is unknown, so compliance cannot be established.", "No grid capacity in RFP or blueprint.",
                  "Obtain a utility capacity letter.")
    if peak > cap + 0.5:
        return _o("CR-003", "Available grid capacity", f"Peak import {peak:,.0f} kW", f"≤ {cap:,.0f} kW", FAIL,
                  f"Simulated peak import exceeds available capacity by {peak - cap:,.0f} kW.",
                  f"Schedule simulation peak {peak:,.0f} kW vs capacity {cap:,.0f} kW",
                  "Reduce charger count/power or add load management.")
    notes, status = [], PASS
    if o.get("requires_load_management"):
        status = REVIEW
        notes.append(f"Nameplate import {nameplate:,.0f} kW exceeds {cap:,.0f} kW; compliance relies on the load-management controller capping import. "
                     "Utility acceptance of a managed-load design is required.")
    if not s.grid_verified:
        status = REVIEW
        notes.append(f"Capacity source is '{s.grid_capacity_source}' and has not been verified.")
    expl = " ".join(notes) or f"Nameplate import {nameplate:,.0f} kW and simulated peak {peak:,.0f} kW are within the verified {cap:,.0f} kW."
    return _o("CR-003", "Available grid capacity", f"Nameplate {nameplate:,.0f} kW; peak {peak:,.0f} kW", f"≤ {cap:,.0f} kW", status, expl,
              f"Simulation peak {peak:,.0f} kW; capacity source {s.grid_capacity_source}",
              None if status == PASS else "Confirm capacity with the utility and document the load-management scheme.")


def r_energy(c: Ctx) -> RuleOutcome:
    s, o = c.site, c.option
    sim = o["simulation"]
    unit = "sessions" if s.site_type == "public" else "vehicles"
    observed = f"{sim['completed']}/{sim['vehicles']} {unit} fully served; {sim['energy_delivered_kwh']:,.0f}/{sim['energy_required_kwh']:,.0f} kWh"
    expected = "≥95% of peak sessions served" if s.site_type == "public" else "100% of vehicles charged before departure"
    if not sim["feasible"]:
        return _o("CR-004", "Charging energy feasibility", observed, expected, FAIL,
                  f"Schedule simulation shows {sim['vehicles'] - sim['completed']} {unit} without sufficient energy.",
                  "Deterministic schedule simulation (5-minute steps)", "Increase charging power/connectors or extend the charging window.")
    if s.provisional:
        return _o("CR-004", "Charging energy feasibility", observed, expected, REVIEW,
                  "Feasible under stated assumptions; result is provisional because sizing inputs were assumed: " + "; ".join(s.assumptions[:2]),
                  "Schedule simulation with assumed inputs", "Confirm assumed inputs with the customer.")
    margin = sim.get("min_margin_min")
    return _o("CR-004", "Charging energy feasibility", observed, expected, PASS,
              "All demand served in simulation" + (f"; worst-case margin {margin:.0f} min." if margin is not None else "."),
              "Deterministic schedule simulation (5-minute steps)")


def r_port_power(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.min_power_per_port_kw:
        return _o("CR-005", "Minimum power per port", f"{p['per_connector_max_kw']:g} kW", "Not specified", NA, "No minimum per-port power requirement.", "—")
    ok = float(p["per_connector_max_kw"]) >= s.min_power_per_port_kw
    return _o("CR-005", "Minimum power per port", f"{p['per_connector_max_kw']:g} kW max per connector", f"≥ {s.min_power_per_port_kw:g} kW",
              PASS if ok else FAIL, "Per-connector maximum " + ("meets" if ok else "is below") + " the requirement. Power is shared when both connectors are active.",
              f"Catalog {p['id']}.per_connector_max_kw", None if ok else "Select a higher-power charger.")


def r_charger_type(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.required_type:
        return _o("CR-006", "Mandatory charger type", p["category"], "Not specified", NA, "No mandatory charger type.", "—")
    ok = p["category"] == s.required_type or (s.required_type == "DC" and p["category"] == "HPC")
    return _o("CR-006", "Mandatory charger type", p["category"], s.required_type, PASS if ok else FAIL,
              "Charger category " + ("satisfies" if ok else "violates") + " the mandatory type.", f"Catalog {p['id']}.category",
              None if ok else f"Select a {s.required_type} charger.")


def r_ocpp(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.ocpp_version:
        return _o("CR-007", "OCPP version", ", ".join(p.get("ocpp") or []), "Not specified", NA, "No OCPP requirement.", "—")
    ok = s.ocpp_version in (p.get("ocpp") or [])
    return _o("CR-007", "OCPP version", ", ".join(p.get("ocpp") or []), f"OCPP {s.ocpp_version}", PASS if ok else FAIL,
              f"OCPP {s.ocpp_version} {'listed' if ok else 'not listed'} for this charger (synthetic catalog).", f"Catalog {p['id']}.ocpp",
              None if ok else "Select an OCPP-compliant charger or plan a firmware upgrade.")


def r_network(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.network_required:
        return _o("CR-008", "Network connectivity", ", ".join(p.get("network") or []), "Not specified", NA, "No network requirement.", "—")
    req = set(s.network_required)
    prod_ok = req <= set(p.get("network") or [])
    site_ok = not s.network_available or req <= set(s.network_available)
    if not prod_ok:
        return _o("CR-008", "Network connectivity", ", ".join(p.get("network") or []), ", ".join(sorted(req)), FAIL,
                  "Charger does not support the required connectivity.", f"Catalog {p['id']}.network", "Select a charger with the required modem.")
    if not site_ok:
        return _o("CR-008", "Network connectivity", f"Site offers {', '.join(s.network_available)}", ", ".join(sorted(req)), REVIEW,
                  "Charger supports the modality but the site blueprint does not list it.", "Blueprint network_availability",
                  "Confirm site network provisioning (e.g. cellular survey or fiber drop).")
    return _o("CR-008", "Network connectivity", ", ".join(p.get("network") or []), ", ".join(sorted(req)), PASS,
              "Charger and site both support the required connectivity.", f"Catalog {p['id']}.network; blueprint network_availability")


def r_cert(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.certifications:
        return _o("CR-009", "Required certification", ", ".join(p.get("certifications") or []), "Not specified", NA, "No certification requirement.", "—")
    applicable = [x for x in s.certifications if not ((x == "UL 2594" and p["category"] != "AC") or (x == "UL 2202" and p["category"] == "AC"))]
    if not applicable:
        return _o("CR-009", "Required certification", ", ".join(p.get("certifications") or []), ", ".join(s.certifications), NA,
                  "Listed certifications do not apply to this charger category.", "—")
    missing = [x for x in applicable if x not in (p.get("certifications") or [])]
    if missing:
        return _o("CR-009", "Required certification", ", ".join(p.get("certifications") or []) or "None", ", ".join(applicable), FAIL,
                  f"Catalog does not list {', '.join(missing)} for this product.", f"Catalog {p['id']}.certifications", "Select a listed product.")
    return _o("CR-009", "Required certification", ", ".join(p.get("certifications") or []), ", ".join(applicable), PASS,
              "Required listing appears in the synthetic catalog record. Listing certificates must be attached before submission; "
              "this is not a verification of real-world certification.", f"Catalog {p['id']}.certifications (synthetic)")


def r_warranty(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    base = int(p.get("warranty_years") or 0)
    ext = int(p.get("max_warranty_extension_years") or 0)
    if s.warranty_years is None:
        return _o("CR-010", "Warranty term", f"{base} yr base (+{ext} yr available)", "Not specified", REVIEW,
                  "Warranty requirement missing from RFP.", "—", "Confirm warranty requirement.")
    need = int(s.warranty_years)
    if base >= need:
        return _o("CR-010", "Warranty term", f"{base} yr base", f"≥ {need} yr", PASS, "Base warranty meets requirement.", f"Catalog {p['id']}.warranty_years")
    if base + ext >= need:
        return _o("CR-010", "Warranty term", f"{base} yr base + {need - base} yr extension", f"≥ {need} yr", PASS,
                  f"Requirement met with a {need - base}-year extended warranty, which is added to the quote.",
                  f"Catalog {p['id']}.warranty_years / max_warranty_extension_years")
    return _o("CR-010", "Warranty term", f"{base} yr base + max {ext} yr", f"≥ {need} yr", FAIL,
              f"Maximum available warranty ({base + ext} yr) is below requirement.", f"Catalog {p['id']}", "Select a product with longer warranty coverage.")


def r_availability(c: Ctx) -> RuleOutcome:
    p = c.product
    a = p.get("availability")
    status = {"Available": PASS, "Limited": REVIEW}.get(a, FAIL)
    return _o("CR-011", "Product availability", a, "Available", status,
              {"Available": "Product is orderable.", "Limited": "Limited availability — allocation must be confirmed with supply chain."}.get(a, f"Product status '{a}' — not orderable."),
              f"Catalog {p['id']}.availability", None if status == PASS else "Confirm allocation or select an alternative product.")


def r_lead_time(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.delivery_deadline or not s.award_date:
        return _o("CR-012", "Lead time vs. delivery deadline", f"{p.get('lead_time_weeks')} weeks", "Deadline not specified", REVIEW,
                  "Delivery deadline or award date missing; cannot verify schedule.", "—", "Confirm required delivery date.")
    weeks = (date.fromisoformat(s.delivery_deadline) - date.fromisoformat(s.award_date)).days / 7
    lead = int(p.get("lead_time_weeks") or 0)
    slack = weeks - lead
    status = PASS if slack >= LEAD_TIME_REVIEW_BUFFER_WEEKS else (REVIEW if slack >= 0 else FAIL)
    return _o("CR-012", "Lead time vs. delivery deadline", f"{lead} weeks lead time", f"≤ {weeks:.1f} weeks (award {s.award_date} → deadline {s.delivery_deadline})",
              status, f"Schedule slack {slack:+.1f} weeks." + (" Less than the 2-week buffer." if status == REVIEW else "") + (" Delivery deadline would be missed." if status == FAIL else ""),
              f"Catalog {p['id']}.lead_time_weeks (synthetic)", None if status == PASS else "Select a shorter lead-time product or negotiate a phased delivery date.")


def r_temp(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if s.temp_min_c is None or s.temp_max_c is None:
        return _o("CR-013", "Operating temperature", f"{p['temp_min_c']} to {p['temp_max_c']} °C", "Unknown", REVIEW, "Site temperature range unknown.", "—", "Confirm site climate data.")
    ok = p["temp_min_c"] <= s.temp_min_c and p["temp_max_c"] >= s.temp_max_c
    assumed = any("ambient temperature" in a for a in s.assumptions)
    status = (REVIEW if assumed else PASS) if ok else FAIL
    return _o("CR-013", "Operating temperature", f"{p['temp_min_c']:g} to {p['temp_max_c']:g} °C", f"{s.temp_min_c:g} to {s.temp_max_c:g} °C", status,
              "Site ambient range within product rating." if ok else "Site ambient range exceeds product rating.", f"Catalog {p['id']} temp range",
              None if status == PASS else "Select a product rated for the site climate or add enclosure conditioning.")


def r_bays(c: Ctx) -> RuleOutcome:
    s, o = c.site, c.option
    if not s.parking_bays:
        return _o("CR-014", "Parking bay capacity", f"{o['num_connectors']} connectors", "Unknown", REVIEW, "Bay count unknown.", "—", "Confirm bay count.")
    ok = o["num_connectors"] <= s.parking_bays
    return _o("CR-014", "Parking bay capacity", f"{o['num_connectors']} connectors", f"≤ {s.parking_bays} bays", PASS if ok else FAIL,
              "Each connector has a dedicated bay." if ok else "More connectors than bays.", "Blueprint parking_bays / RFP", None if ok else "Reduce connector count.")


def r_footprint(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.max_footprint_m2:
        return _o("CR-015", "Charger footprint", f"{p.get('footprint_m2')} m²", "Unknown", REVIEW, "No blueprint footprint limit available.", "—", "Confirm pedestal space in site survey.")
    ok = (p.get("footprint_m2") or 0) <= s.max_footprint_m2
    return _o("CR-015", "Charger footprint", f"{p.get('footprint_m2')} m²", f"≤ {s.max_footprint_m2} m²", PASS if ok else FAIL,
              "Fits the pedestal footprint limit." if ok else "Exceeds the pedestal footprint limit.", "Blueprint max_charger_footprint_m2",
              None if ok else "Select a smaller-footprint charger.")


def r_payment(c: Ctx) -> RuleOutcome:
    s, p, o = c.site, c.product, c.option
    if not s.payment_required:
        return _o("CR-016", "Payment integration", "—", "Not required", NA, "Payment integration not required.", "—")
    has_kit = any(i["product_id"] == "VT-PAY" for i in o.get("items", []))
    ok = bool(p.get("payment_terminal_support")) and has_kit
    return _o("CR-016", "Payment integration", "Contactless kit included" if has_kit else "No payment kit", "Contactless EMV at every charger",
              PASS if ok else FAIL, "Payment terminal supported and included per charger." if ok else "Payment requirement not satisfied.",
              f"Catalog {p['id']}.payment_terminal_support; configuration items", None if ok else "Add payment terminal kits / select compatible charger.")


def r_sla(c: Ctx) -> RuleOutcome:
    s = c.site
    if s.uptime_sla_pct is None:
        return _o("CR-017", "Uptime SLA", f"{STANDARD_SLA_PCT:g}% standard", "Not specified", NA, "No uptime requirement.", "—")
    need = float(s.uptime_sla_pct)
    if need <= STANDARD_SLA_PCT:
        return _o("CR-017", "Uptime SLA", f"{STANDARD_SLA_PCT:g}% (Standard plan)", f"≥ {need:g}%", PASS, "Standard maintenance plan target meets requirement.", "Service catalog (synthetic)")
    if need <= PREMIUM_SLA_PCT:
        return _o("CR-017", "Uptime SLA", f"{PREMIUM_SLA_PCT:g}% (Premium Uptime Package)", f"≥ {need:g}%", PASS,
                  "Requires the Premium Uptime Package, which is added to the quote.", "Service catalog VT-SVC-PREM (synthetic)")
    return _o("CR-017", "Uptime SLA", f"{PREMIUM_SLA_PCT:g}% max offered", f"≥ {need:g}%", REVIEW,
              "Requested SLA exceeds the highest standard offering; a custom service agreement must be approved by Service leadership.",
              "Service catalog (synthetic)", "Escalate for a custom SLA or negotiate the requirement.")


def r_buy_america(c: Ctx) -> RuleOutcome:
    s = c.site
    if not s.buy_america:
        return _o("CR-018", "Buy America documentation", "—", "Not required", NA, "Not required by this RFP.", "—")
    return _o("CR-018", "Buy America documentation", "No evidence on file", "Manufacturer certification", REVIEW,
              "The synthetic catalog contains no domestic-content evidence. This cannot be passed automatically.",
              "No documentary evidence available", "Obtain manufacturer Buy America certification before submission.")


def r_pref_type(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.preferred_type:
        return _o("CR-019", "Preferred charger type", p["category"], "No preference", NA, "No preference stated.", "—")
    ok = p["category"] == s.preferred_type or (s.preferred_type == "DC" and p["category"] == "HPC")
    return _o("CR-019", "Preferred charger type", p["category"], s.preferred_type, PASS if ok else FAIL,
              "Matches preference." if ok else "Does not match the stated preference (non-mandatory; does not block approval).", f"Catalog {p['id']}.category")


def r_iso15118(c: Ctx) -> RuleOutcome:
    s, p = c.site, c.product
    if not s.iso15118:
        return _o("CR-020", "ISO 15118 Plug & Charge", "—", "No preference", NA, "Not requested.", "—")
    ok = "ISO 15118" in (p.get("standards") or [])
    mandatory = s.iso15118 == "required"
    return _o("CR-020", "ISO 15118 Plug & Charge", "Supported" if ok else "Not supported", s.iso15118.capitalize(), PASS if ok else FAIL,
              "ISO 15118 listed in synthetic catalog standards." if ok else "ISO 15118 not listed.", f"Catalog {p['id']}.standards", mandatory=mandatory)


RULES: list[Callable[[Ctx], RuleOutcome]] = [
    r_connector, r_voltage, r_grid, r_energy, r_port_power, r_charger_type, r_ocpp, r_network, r_cert, r_warranty,
    r_availability, r_lead_time, r_temp, r_bays, r_footprint, r_payment, r_sla, r_buy_america, r_pref_type, r_iso15118,
]


def evaluate(site: SiteModel, option: dict, product: dict) -> list[RuleOutcome]:
    ctx = Ctx(site, option, product)
    out = []
    for rule in RULES:
        try:
            out.append(rule(ctx))
        except Exception as exc:  # a broken rule must never silently pass
            rid = rule.__name__
            out.append(RuleOutcome(rid, rid, "Rule execution", "error", "—", REVIEW, f"Rule raised {type(exc).__name__}; manual review required.",
                                   str(exc)[:200], "high", True, "Investigate rule failure."))
    return out


def overall_status(outcomes: list[RuleOutcome] | list[dict]) -> str:
    items = [o if isinstance(o, dict) else o.to_dict() for o in outcomes]
    if any(o["status"] == FAIL and o["mandatory"] for o in items):
        return FAIL
    if any(o["status"] == REVIEW and o["mandatory"] for o in items):
        return REVIEW
    return PASS


def summarize(outcomes: list[dict]) -> dict:
    mand = [o for o in outcomes if o["mandatory"] and o["status"] != NA]
    return {
        "passed": sum(1 for o in outcomes if o["status"] == PASS),
        "failed": sum(1 for o in outcomes if o["status"] == FAIL),
        "review": sum(1 for o in outcomes if o["status"] == REVIEW),
        "not_applicable": sum(1 for o in outcomes if o["status"] == NA),
        "mandatory_passed": sum(1 for o in mand if o["status"] == PASS),
        "mandatory_failed": sum(1 for o in mand if o["status"] == FAIL),
        "mandatory_total": len(mand),
        "critical_issues": sum(1 for o in outcomes if o["status"] == FAIL and o["severity"] == "critical" and o["mandatory"]),
        "compliance_pct": round(sum(1 for o in mand if o["status"] == PASS) / len(mand) * 100, 1) if mand else 100.0,
        "status": overall_status(outcomes),
    }
