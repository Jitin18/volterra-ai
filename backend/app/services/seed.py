"""Database initialisation (Alembic) and idempotent synthetic seed data."""
from __future__ import annotations

import json
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.config import BACKEND_DIR, DATA_DIR, get_settings
from app.database.session import session_scope
from app.models import Account, Blueprint, ComplianceRule, Opportunity, Product
from app.services.rfp_pdf import render_rfp_pdf

log = logging.getLogger(__name__)
SAMPLE_KEYS = ["northstar", "metrotransit", "urbancharge"]


def run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    Path(get_settings().storage_dir).mkdir(parents=True, exist_ok=True)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, "head")


def sample_pdf_path(key: str) -> Path:
    return DATA_DIR / "rfps" / key / f"{key}_rfp.pdf"


def ensure_sample_pdfs(force: bool = False) -> None:
    for key in SAMPLE_KEYS:
        out = sample_pdf_path(key)
        src = DATA_DIR / "rfps" / key / "rfp_source.txt"
        if force or not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
            render_rfp_pdf(src, out)


def _load(rel: str) -> dict:
    return json.loads((DATA_DIR / rel).read_text())


def seed() -> dict:
    ensure_sample_pdfs()
    counts = {}
    with session_scope() as db:
        for a in _load("customers/accounts.json")["accounts"]:
            if not db.get(Account, a["id"]):
                db.add(Account(**{**a, "annual_revenue_usd": Decimal(a["annual_revenue_usd"]), "customer_discount_pct": Decimal(a["customer_discount_pct"])}))
        db.flush()
        for o in _load("customers/accounts.json")["opportunities"]:
            if not db.get(Opportunity, o["id"]):
                db.add(Opportunity(
                    id=o["id"], account_id=o["account_id"], name=o["name"], stage=o["stage"],
                    value_usd=Decimal(o["value_usd"]) if o.get("value_usd") else None,
                    close_date=date.fromisoformat(o["close_date"]) if o.get("close_date") else None,
                    owner=o.get("owner"), sample_key=o.get("sample_key"), is_synthetic_history=o.get("is_synthetic_history", False),
                ))
        for p in _load("products/catalog.json")["products"]:
            data = {k: v for k, v in p.items() if k not in ("product_id", "optional")}
            for money_field in ("unit_price", "install_cost", "annual_maintenance"):
                if data.get(money_field) is not None:
                    data[money_field] = Decimal(data[money_field])
            existing = db.get(Product, p["product_id"])
            if existing:
                for k, v in data.items():
                    setattr(existing, k, v)
            else:
                db.add(Product(id=p["product_id"], **data))
        for b in _load("blueprints/blueprints.json")["blueprints"]:
            data = {**b, "labor_cost_factor": Decimal(b["labor_cost_factor"])}
            existing = db.get(Blueprint, b["id"])
            if existing:
                for k, v in data.items():
                    setattr(existing, k, v)
            else:
                db.add(Blueprint(**data))
        for r in _load("compliance/rules.json")["rules"]:
            existing = db.get(ComplianceRule, r["id"])
            if existing:
                for k, v in r.items():
                    setattr(existing, k, v)
            else:
                db.add(ComplianceRule(**r))
        db.flush()
        for model in (Account, Opportunity, Product, Blueprint, ComplianceRule):
            counts[model.__tablename__] = len(db.scalars(select(model)).all())
    return counts


def init_db() -> dict:
    run_migrations()
    return seed()


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    print(init_db())
