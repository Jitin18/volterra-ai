"""Quote construction shared by the pricing/quote agents and the quote-builder API.

The frontend never computes authoritative totals; every recalculation goes through ``price_workflow``.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Configuration, Quote, QuoteLine, Site, WorkflowExecution
from app.pricing.engine import PricingOptions, SitePricingInput, calculate, pricing_rules
from app.services.catalog import products_map
from app.services.events import audit


def selected_configurations(db: Session, workflow_id: str) -> list[Configuration]:
    rows = db.scalars(
        select(Configuration).where(Configuration.workflow_id == workflow_id, Configuration.is_selected.is_(True), Configuration.superseded.is_(False))
    ).all()
    return sorted(rows, key=lambda c: c.site.sequence)


def config_option_dict(c: Configuration) -> dict:
    return {
        "id": c.id, "option_key": c.option_key, "product_id": c.primary_product_id, "num_chargers": c.num_chargers,
        "num_connectors": c.num_connectors, "total_power_kw": c.total_power_kw, "nameplate_grid_kw": c.metrics.get("nameplate_grid_kw", c.total_power_kw),
        "peak_grid_load_kw": c.peak_grid_load_kw, "requires_load_management": c.requires_load_management,
        "simulation": c.metrics.get("simulation", {}), "items": [{"product_id": i.product_id, "quantity": i.quantity, "role": i.role} for i in c.items],
        "feasibility_status": c.feasibility_status, "grid_utilization_pct": c.grid_utilization_pct,
    }


def default_pricing_options(site_models: list[dict]) -> PricingOptions:
    needs_premium = any(m.get("uptime_sla_pct") and 95 < float(m["uptime_sla_pct"]) for m in site_models)
    return PricingOptions(premium_sla=needs_premium, extended_warranty=True)


def price_workflow(db: Session, workflow_id: str, options: PricingOptions, site_models: dict[str, dict] | None = None) -> dict:
    wf = db.get(WorkflowExecution, workflow_id)
    if wf is None:
        raise ValueError("Workflow not found")
    configs = selected_configurations(db, workflow_id)
    if not configs:
        raise ValueError("No selected configurations for this workflow")
    products = products_map(db)
    inputs = []
    warranty_req = None
    for c in configs:
        site: Site = c.site
        sm = (site_models or {}).get(site.id) or {}
        bp = site.blueprint
        warranty_req = warranty_req or sm.get("warranty_years")
        inputs.append(SitePricingInput(
            site_id=site.id, site_name=site.name, option=config_option_dict(c),
            labor_factor=Decimal(str(bp.labor_cost_factor)) if bp else Decimal("1.0"),
            distance_to_panel_ft=Decimal(str(bp.distance_to_panel_ft)) if bp else Decimal("150"),
            transformer_upgrade_required=bool(bp.transformer_upgrade_required) if bp else False,
            grid_capacity_kw=sm.get("grid_capacity_kw", c.grid_capacity_kw),
        ))
    account = wf.opportunity.account
    result = calculate(inputs, products, Decimal(str(account.customer_discount_pct)), options, warranty_req)
    if not bp_present(configs):
        result.setdefault("warnings", []).append("Some sites have no blueprint; default installation factors used.")
    result["configuration_ids"] = [c.id for c in configs]
    return result


def bp_present(configs: list[Configuration]) -> bool:
    return all(c.site.blueprint_id for c in configs)


def pricing_fingerprint(pricing: dict) -> str:
    key = json.dumps({"cfg": pricing["configuration_ids"], "opt": pricing["options"], "total": pricing["totals"]["total"]}, sort_keys=True)
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def create_quote_version(
    db: Session, workflow_id: str, pricing: dict, created_by: str, change_summary: str, idempotency_key: str | None,
    parent_quote_id: str | None = None,
) -> tuple[Quote, bool]:
    """Returns (quote, created). Re-using an idempotency key returns the original quote."""
    if idempotency_key:
        existing = db.scalar(select(Quote).where(Quote.idempotency_key == idempotency_key))
        if existing:
            return existing, False
    wf = db.get(WorkflowExecution, workflow_id)
    version = (db.scalar(select(func.max(Quote.version)).where(Quote.workflow_id == workflow_id)) or 0) + 1
    t = pricing["totals"]
    issue = date.today()
    number = f"Q-{wf.opportunity_id.replace('OPP-', '')}-{workflow_id[-4:]}"
    quote = Quote(
        quote_number=number, opportunity_id=wf.opportunity_id, account_id=wf.opportunity.account_id, workflow_id=workflow_id,
        parent_quote_id=parent_quote_id, idempotency_key=idempotency_key, version=version, status="Draft",
        approval_status="Pending Commercial Approval", issue_date=issue,
        expiration_date=issue + timedelta(days=int(pricing_rules()["quote_validity_days"])), currency=pricing["currency"],
        subtotal=Decimal(t["subtotal"]), discount_pct=Decimal(t["discount_pct"]), discount_amount=Decimal(t["discount_amount"]),
        total=Decimal(t["total"]), annual_recurring=Decimal(t["annual_recurring"]), pricing_inputs=pricing["options"],
        pricing_snapshot={k: pricing[k] for k in ("totals", "by_site", "calculation_steps", "approval", "charger_count", "port_count", "configuration_ids")},
        change_summary=change_summary, created_by=created_by,
    )
    db.add(quote)
    db.flush()
    for ln in pricing["lines"]:
        db.add(QuoteLine(
            quote_id=quote.id, line_number=ln["line_number"], site_id=ln["site_id"], product_id=ln["product_id"], category=ln["category"],
            description=ln["description"][:255], quantity=Decimal(ln["quantity"]), unit_price=Decimal(ln["unit_price"]),
            discount_pct=Decimal(ln["discount_pct"]), line_total=Decimal(ln["line_total"]), recurring=ln["recurring"], optional=ln["optional"],
        ))
    audit("quote", quote.id, "created", created_by, {"version": version, "total": t["total"], "change_summary": change_summary,
                                                     "options": pricing["options"]}, workflow_id, db=db)
    db.flush()
    return quote, True
