"""Evaluation framework: extraction, configuration, compliance, pricing and proposal suites.

Each suite returns metric rows ``{suite, metric, value, passed, details}``; ``run_all`` persists
them to ``evaluation_results`` under one run id.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal

from sqlalchemy import select

from app.config import DATA_DIR
from app.database.session import session_scope
from app.models import Blueprint, EvaluationResult, Proposal
from app.pricing.engine import DiscountLimitError, PricingOptions, SitePricingInput, calculate
from app.rules.engine import FAIL, PASS, REVIEW, evaluate
from app.services.catalog import blueprint_dict, products_map
from app.services.configuration_engine import connector_ok, generate
from app.services.document_parser import parse_document
from app.services.extraction import extract_requirements, extract_rule_based
from app.services.llm import LLMClient
from app.services.proposal_builder import SECTIONS, UNSUPPORTED
from app.services.seed import SAMPLE_KEYS, sample_pdf_path
from app.services.site_model import SiteModel, build_site_model

FLOAT_TOL = 1e-6


def _eq(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < FLOAT_TOL
    if isinstance(a, list) and isinstance(b, list):
        return sorted(map(str, a)) == sorted(map(str, b))
    return str(a).strip().lower() == str(b).strip().lower()


def _row(suite, metric, value, passed=None, **details):
    return {"suite": suite, "metric": metric, "value": round(float(value), 4), "passed": passed, "details": details}


# ----------------------------------------------------------------------------- extraction
def eval_extraction() -> list[dict]:
    tp = fp = fn = exact = total_gt = 0
    attr_ok = attr_total = 0
    miss_hit = miss_total = amb_hit = amb_total = 0
    per_doc = {}
    mismatches = []
    methods: set[str] = set()
    for key in SAMPLE_KEYS:
        gt = json.loads((DATA_DIR / "rfps" / key / "ground_truth.json").read_text())
        doc = parse_document(sample_pdf_path(key))
        res = extract_requirements(doc, LLMClient())  # evaluates the active mode (LLM when live, rule-based in mock)
        methods.add(res.method)
        bs = res.by_site()
        pages = {p["page"]: p["text"] for p in doc.pages}
        expected = [(None, k, v) for k, v in gt["project"].items()] + [(s, k, v) for s, f in gt["sites"].items() for k, v in f.items()]
        d_tp = 0
        for site, k, v in expected:
            total_gt += 1
            got = bs.get(site, {}).get(k)
            if got is None or got.status == "MISSING":
                fn += 1
                mismatches.append({"doc": key, "site": site, "field": k, "expected": v, "got": None})
                continue
            if _eq(got.value, v):
                tp += 1
                d_tp += 1
                exact += 1
            else:
                fp += 1
                fn += 1
                mismatches.append({"doc": key, "site": site, "field": k, "expected": v, "got": got.value})
        expected_keys = {(s, k) for s, k, _ in expected}
        for site, fields in bs.items():
            for k, r in fields.items():
                if r.status == "MISSING" or (site, k) in expected_keys or k in ("vehicle_type", "proposal_due_date", "project_objectives"):
                    continue
                fp += 1  # extracted something not in ground truth
                mismatches.append({"doc": key, "site": site, "field": k, "expected": None, "got": r.value})
            for k, r in fields.items():
                if r.status != "MISSING" and r.source_page:
                    attr_total += 1
                    page_text = pages.get(r.source_page, "")
                    if r.span_start is not None and page_text[r.span_start:r.span_end].split(":")[0].strip() in r.source_text:
                        attr_ok += 1
        for m in gt.get("expected_missing", []):
            miss_total += 1
            got = bs.get(m["site"], {}).get(m["field"])
            miss_hit += int(got is not None and got.status == "MISSING")
        for m in gt.get("expected_ambiguous", []):
            amb_total += 1
            got = bs.get(m["site"], {}).get(m["field"])
            amb_hit += int(got is not None and got.status == "AMBIGUOUS")
        per_doc[key] = {"fields": len(expected), "correct": d_tp}
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return [
        _row("extraction", "field_precision", precision, precision >= 0.9, per_doc=per_doc, method=sorted(methods)),
        _row("extraction", "field_recall", recall, recall >= 0.9),
        _row("extraction", "exact_match_accuracy", exact / total_gt if total_gt else 0, exact / total_gt >= 0.9 if total_gt else False,
             mismatches=mismatches[:25], ground_truth_fields=total_gt),
        _row("extraction", "missing_requirement_detection", miss_hit / miss_total if miss_total else 1, miss_hit == miss_total, expected=miss_total),
        _row("extraction", "ambiguity_detection", amb_hit / amb_total if amb_total else 1, amb_hit == amb_total, expected=amb_total),
        _row("extraction", "source_attribution_accuracy", attr_ok / attr_total if attr_total else 0, attr_ok == attr_total, checked=attr_total),
    ]


# ----------------------------------------------------------------------------- configuration
def _sample_site_models() -> list[SiteModel]:
    with session_scope() as db:
        bps = [blueprint_dict(b) for b in db.scalars(select(Blueprint)).all()]
    bpm = {b["site_name"]: b for b in bps}
    models = []
    for key in SAMPLE_KEYS:
        res = extract_rule_based(parse_document(sample_pdf_path(key)))
        bs = res.by_site()
        proj = {k: {"value": v.value, "status": v.status, "source_text": v.source_text} for k, v in bs.get(None, {}).items()}
        for s in res.sites:
            sr = {k: {"value": v.value, "status": v.status, "source_text": v.source_text} for k, v in bs.get(s["name"], {}).items()}
            models.append(build_site_model(f"{key}:{s['sequence']}", s["name"], s["site_type"], sr, proj, bpm.get(s["name"])))
    return models


def eval_configuration() -> list[dict]:
    with session_scope() as db:
        products = list(products_map(db).values())
    total = sat = grid_ok = feas = compat = 0
    issues = []
    for m in _sample_site_models():
        for o in generate(m, products)["options"]:
            total += 1
            p = next(x for x in products if x["id"] == o["product_id"])
            checks = {
                "bays": m.parking_bays is None or o["num_connectors"] <= m.parking_bays,
                "connectors_min": o["num_connectors"] >= m.required_connectors,
                "grid": m.grid_capacity_kw is None or o["peak_grid_load_kw"] <= m.grid_capacity_kw + 0.5,
                "compat": connector_ok(m, p)[0] and (m.supply_voltage_v in p["supported_voltages_v"]),
            }
            grid_ok += checks["grid"]
            compat += checks["compat"]
            feas += o["simulation"]["feasible"]
            if all(checks.values()):
                sat += 1
            else:
                issues.append({"site": m.name, "option": o["option_key"], "failed": [k for k, v in checks.items() if not v]})
    return [
        _row("configuration", "constraint_satisfaction_rate", sat / total, sat == total, options=total, issues=issues[:10]),
        _row("configuration", "grid_capacity_compliance", grid_ok / total, grid_ok == total),
        _row("configuration", "charging_feasibility", feas / total, feas / total >= 0.9),
        _row("configuration", "product_compatibility", compat / total, compat == total),
    ]


# ----------------------------------------------------------------------------- compliance (labelled cases)
def _base_site(**kw) -> SiteModel:
    d = dict(site_id="t", name="Test Site", site_type="depot", fleet_size=10, daily_energy_kwh=60, arrival_window="18:00-19:00",
             departure_window="05:00-06:00", grid_capacity_kw=500, grid_capacity_source="rfp", grid_verified=True, parking_bays=20,
             min_simultaneous=10, rotation_allowed=True, connector_types=["CCS1"], temp_min_c=-10, temp_max_c=35, supply_voltage_v=480,
             vehicle_max_dc_kw=120, vehicle_max_ac_kw=11, ocpp_version="2.0.1", network_required=["LTE"], certifications=["UL 2202"],
             warranty_years=5, uptime_sla_pct=95, delivery_deadline="2027-06-30", award_date="2027-01-15", max_footprint_m2=1.5,
             network_available=["LTE", "Ethernet"])
    d.update(kw)
    return SiteModel(**d)


def _base_option(products: dict, pid="VT-DC90", qty=5, **kw) -> dict:
    p = products[pid]
    o = {"product_id": pid, "num_chargers": qty, "num_connectors": qty * p["connectors"], "nameplate_grid_kw": qty * p["rated_power_kw"] / p["efficiency"],
         "peak_grid_load_kw": 420.0, "requires_load_management": False, "items": [{"product_id": pid, "quantity": qty, "role": "charger"}],
         "simulation": {"feasible": True, "completed": 10, "vehicles": 10, "energy_delivered_kwh": 600, "energy_required_kwh": 600, "min_margin_min": 120}}
    o.update(kw)
    return o


def compliance_cases(products: dict) -> list[dict]:
    """(name, site, option, product, rule, expected_status)."""
    P = products
    return [
        dict(name="valid configuration passes connector", site=_base_site(), option=_base_option(P), rule="CR-001", expect=PASS),
        dict(name="incompatible connector", site=_base_site(connector_types=["CHAdeMO"]), option=_base_option(P), rule="CR-001", expect=FAIL),
        dict(name="unsupported voltage", site=_base_site(supply_voltage_v=208), option=_base_option(P), rule="CR-002", expect=FAIL),
        dict(name="exceeded grid capacity", site=_base_site(grid_capacity_kw=300), option=_base_option(P), rule="CR-003", expect=FAIL),
        dict(name="unverified grid capacity", site=_base_site(grid_verified=False, grid_capacity_source="blueprint_unverified"), option=_base_option(P), rule="CR-003", expect=REVIEW),
        dict(name="missing grid capacity", site=_base_site(grid_capacity_kw=None), option=_base_option(P), rule="CR-003", expect=REVIEW),
        dict(name="load-managed design needs review", site=_base_site(), option=_base_option(P, requires_load_management=True, nameplate_grid_kw=900), rule="CR-003", expect=REVIEW),
        dict(name="insufficient charging window", site=_base_site(), option=_base_option(P, simulation={"feasible": False, "completed": 6, "vehicles": 10, "energy_delivered_kwh": 400, "energy_required_kwh": 600}), rule="CR-004", expect=FAIL),
        dict(name="provisional sizing", site=_base_site(provisional=True, assumptions=["Grid capacity assumed"]), option=_base_option(P), rule="CR-004", expect=REVIEW),
        dict(name="DC mandatory violated by AC", site=_base_site(required_type="DC", connector_types=["J1772"]), option=_base_option(P, "VT-AC22"), rule="CR-006", expect=FAIL),
        dict(name="OCPP 2.0.1 missing", site=_base_site(connector_types=["J1772"]), option=_base_option(P, "VT-AC11"), rule="CR-007", expect=FAIL),
        dict(name="unavailable product (End of Sale)", site=_base_site(), option=_base_option(P, "VT-DC60L"), rule="CR-011", expect=FAIL),
        dict(name="limited availability", site=_base_site(), option=_base_option(P, "VT-HPC400"), rule="CR-011", expect=REVIEW),
        dict(name="lead time exceeds deadline", site=_base_site(delivery_deadline="2027-03-01"), option=_base_option(P, "VT-DC180"), rule="CR-012", expect=FAIL),
        dict(name="lead time within buffer", site=_base_site(delivery_deadline="2027-04-02"), option=_base_option(P, "VT-DC90"), rule="CR-012", expect=REVIEW),
        dict(name="temperature out of range", site=_base_site(temp_min_c=-32), option=_base_option(P, "VT-DC90"), rule="CR-013", expect=FAIL),
        dict(name="too many connectors for bays", site=_base_site(parking_bays=6), option=_base_option(P), rule="CR-014", expect=FAIL),
        dict(name="footprint exceeds pedestal limit", site=_base_site(max_footprint_m2=0.5), option=_base_option(P), rule="CR-015", expect=FAIL),
        dict(name="warranty met via extension", site=_base_site(warranty_years=6), option=_base_option(P), rule="CR-010", expect=PASS),
        dict(name="warranty impossible", site=_base_site(warranty_years=10), option=_base_option(P), rule="CR-010", expect=FAIL),
        dict(name="payment required without kit", site=_base_site(payment_required=True), option=_base_option(P), rule="CR-016", expect=FAIL),
        dict(name="SLA above offering", site=_base_site(uptime_sla_pct=98), option=_base_option(P), rule="CR-017", expect=REVIEW),
        dict(name="Buy America needs evidence", site=_base_site(buy_america=True), option=_base_option(P), rule="CR-018", expect=REVIEW),
        dict(name="missing certification", site=_base_site(certifications=["UL 9999"]), option=_base_option(P), rule="CR-009", expect=FAIL),
    ]


def eval_compliance() -> list[dict]:
    with session_scope() as db:
        products = products_map(db)
    cases = compliance_cases(products)
    correct = fail_expected = fail_detected = false_pass = 0
    wrong = []
    for c in cases:
        outcome = next(o for o in evaluate(c["site"], c["option"], products[c["option"]["product_id"]]) if o.rule_id == c["rule"])
        if outcome.status == c["expect"]:
            correct += 1
        else:
            wrong.append({"case": c["name"], "expected": c["expect"], "got": outcome.status})
        if c["expect"] in (FAIL, REVIEW):
            fail_expected += 1
            fail_detected += int(outcome.status == c["expect"])
            false_pass += int(outcome.status == PASS)
    return [
        _row("compliance", "rule_execution_accuracy", correct / len(cases), correct == len(cases), cases=len(cases), wrong=wrong),
        _row("compliance", "mandatory_failure_detection", fail_detected / fail_expected, fail_detected == fail_expected),
        _row("compliance", "false_pass_rate", false_pass / fail_expected, false_pass == 0),
    ]


# ----------------------------------------------------------------------------- pricing (golden case)
def golden_pricing_case(products: dict) -> tuple[dict, Decimal]:
    """One-site case with an independently hand-computed expected total."""
    site = SitePricingInput("S1", "Golden Site", {"items": [{"product_id": "VT-DC90", "quantity": 10, "role": "charger"},
                                                         {"product_id": "VT-CMS", "quantity": 20, "role": "software"}],
                                               "nameplate_grid_kw": 900.0}, Decimal("1.00"), Decimal("100"), False, 1000.0)
    res = calculate([site], products, Decimal("0"), PricingOptions(additional_discount_pct=Decimal("5"), extended_warranty=False))
    # Hand calculation (synthetic rules):
    hw = Decimal("39500") * 10                     # 395,000.00
    inst = Decimal("19500") * 10                   # 195,000.00
    infra = Decimal("12000") + Decimal("95") * 900 + Decimal("42") * 100  # 101,700.00
    sw = Decimal("480") * 20                       # 9,600.00
    maint = Decimal("1600") * 10                   # 16,000.00
    vol = hw * Decimal("0.03")                     # 11,850.00 (10 chargers tier)
    pm = ((hw - vol) + inst + infra) * Decimal("0.035")  # 23,782.25
    cont = (inst + infra) * Decimal("0.05")        # 14,835.00
    subtotal = hw + inst + infra + sw + maint - vol + pm + cont
    disc = ((subtotal - cont) * Decimal("0.05")).quantize(Decimal("0.01"))
    return res, (subtotal - disc).quantize(Decimal("0.01"))


def eval_pricing() -> list[dict]:
    with session_scope() as db:
        products = products_map(db)
    res, expected = golden_pricing_case(products)
    calc_ok = Decimal(res["totals"]["total"]) == expected
    recon = sum(Decimal(l["line_total"]) for l in res["lines"]) == Decimal(res["totals"]["total"])
    # discount rules
    disc_checks = []
    site = SitePricingInput("S1", "X", {"items": [{"product_id": "VT-DC50", "quantity": 2, "role": "charger"}], "nameplate_grid_kw": 106}, Decimal(1), Decimal(50), False, 200.0)
    r = calculate([site], products, Decimal("3"), PricingOptions(additional_discount_pct=Decimal("8")))
    disc_checks.append(r["approval"]["requires_commercial_manager"] is True)
    r = calculate([site], products, Decimal("3"), PricingOptions(additional_discount_pct=Decimal("5")))
    disc_checks.append(r["approval"]["requires_commercial_manager"] is False)
    try:
        calculate([site], products, Decimal("3"), PricingOptions(additional_discount_pct=Decimal("18")))
        disc_checks.append(False)
    except DiscountLimitError:
        disc_checks.append(True)
    return [
        _row("pricing", "calculation_accuracy", 1.0 if calc_ok else 0.0, calc_ok, expected=str(expected), got=res["totals"]["total"]),
        _row("pricing", "quote_line_reconciliation", 1.0 if recon else 0.0, recon, lines=len(res["lines"])),
        _row("pricing", "discount_rule_accuracy", sum(disc_checks) / len(disc_checks), all(disc_checks), checks=len(disc_checks)),
    ]


# ----------------------------------------------------------------------------- proposal
def eval_proposal() -> list[dict]:
    with session_scope() as db:
        props = db.scalars(select(Proposal)).all()
        rows = [(p.content, p.consistency_check) for p in props]
    detector_ok = bool(UNSUPPORTED.search("Uptime is guaranteed")) and not UNSUPPORTED.search("Uptime target of 97% (synthetic)")
    if not rows:
        return [_row("proposal", "unsupported_claim_detector", 1.0 if detector_ok else 0.0, detector_ok),
                _row("proposal", "required_section_coverage", 0, None, note="No proposals generated yet — run a workflow first")]

    def rate(check):
        vals = [next((c["passed"] for c in cc["checks"] if c["check"] == check), False) for _, cc in rows]
        return sum(vals) / len(vals)

    coverage = sum(sum(1 for k, _ in SECTIONS if content.get(k)) / len(SECTIONS) for content, _ in rows) / len(rows)
    return [
        _row("proposal", "data_consistency", rate("configuration_quote_match"), rate("configuration_quote_match") == 1, proposals=len(rows)),
        _row("proposal", "required_section_coverage", coverage, coverage == 1),
        _row("proposal", "pricing_consistency", rate("pricing_consistency"), rate("pricing_consistency") == 1),
        _row("proposal", "unsupported_claim_free_rate", rate("unsupported_claims"), rate("unsupported_claims") == 1),
        _row("proposal", "unsupported_claim_detector", 1.0 if detector_ok else 0.0, detector_ok),
    ]


SUITES = {"extraction": eval_extraction, "configuration": eval_configuration, "compliance": eval_compliance, "pricing": eval_pricing, "proposal": eval_proposal}


def run_all() -> dict:
    run_id = f"EVAL-{uuid.uuid4().hex[:8].upper()}"
    rows = []
    for name, fn in SUITES.items():
        try:
            rows += fn()
        except Exception as exc:  # report, don't hide
            rows.append(_row(name, "suite_error", 0, False, error=f"{type(exc).__name__}: {exc}"))
    with session_scope() as db:
        for r in rows:
            db.add(EvaluationResult(run_id=run_id, suite=r["suite"], metric=r["metric"], value=r["value"], passed=r["passed"], details=r["details"]))
    return {"run_id": run_id, "results": rows}
