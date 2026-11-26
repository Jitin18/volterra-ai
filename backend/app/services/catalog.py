"""Catalog / blueprint loaders that convert ORM rows into plain dicts for the engines."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Blueprint, Product

PRODUCT_FIELDS = [
    "id", "name", "category", "product_type", "rated_power_kw", "connectors", "connector_types", "max_sessions", "power_sharing",
    "per_connector_max_kw", "supported_voltages_v", "phase", "electrical_load_kva", "efficiency", "standards", "network", "ocpp",
    "warranty_years", "max_warranty_extension_years", "unit_price", "install_cost", "annual_maintenance", "lead_time_weeks",
    "temp_min_c", "temp_max_c", "availability", "certifications", "footprint_m2", "payment_terminal_support",
    "load_management_support", "notes", "is_synthetic",
]


def product_dict(p: Product) -> dict:
    d = {}
    for f in PRODUCT_FIELDS:
        v = getattr(p, f)
        d[f] = str(v) if isinstance(v, Decimal) else v
    d["optional"] = p.id in ("VT-TRN", "VT-SPK")
    return d


def products_map(db: Session) -> dict[str, dict]:
    return {p.id: product_dict(p) for p in db.scalars(select(Product)).all()}


def blueprint_dict(b: Blueprint) -> dict:
    return {
        "id": b.id, "site_name": b.site_name, "city": b.city, "state": b.state, "aliases": b.aliases,
        "grid_capacity_kw": b.grid_capacity_kw, "grid_capacity_verified": b.grid_capacity_verified,
        "grid_capacity_source": b.grid_capacity_source, "existing_load_kw": b.existing_load_kw, "transformer_kva": b.transformer_kva,
        "supported_voltage_v": b.supported_voltage_v, "phase": b.phase, "parking_bays": b.parking_bays,
        "max_charger_footprint_m2": b.max_charger_footprint_m2, "distance_to_panel_ft": b.distance_to_panel_ft,
        "existing_infrastructure": b.existing_infrastructure, "network_availability": b.network_availability,
        "installation_constraints": b.installation_constraints, "environmental": b.environmental,
        "permitting_assumptions": b.permitting_assumptions, "labor_cost_factor": str(b.labor_cost_factor),
        "transformer_upgrade_required": b.transformer_upgrade_required, "layout": b.layout, "is_synthetic": b.is_synthetic,
    }
