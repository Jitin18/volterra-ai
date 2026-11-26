"""Deterministic pricing engine (decimal.Decimal throughout).

Calculation order (also published in data/pricing/pricing_rules.json):
 1. List-price lines per site: charger hardware, accessories, installation (× site labor factor),
    electrical infrastructure allowance. Project lines: year-1 software, year-1 maintenance, optional
    service packages, extended warranty, optional items.
 2. Volume discount on charger hardware (tier by total charger count).
 3. Multi-site discount on installation (when site count ≥ threshold).
 4. Project management fee on (net hardware + net installation + infrastructure).
 5. Contingency on (net installation + infrastructure).
 6. Subtotal = Σ all lines above.
 7. Commercial discount = pct × (subtotal − contingency).  Contingency is never discounted.
 8. Total = subtotal − commercial discount.  Each line is rounded half-up to cents.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from app.config import DATA_DIR

CENT = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")


class PricingError(Exception):
    pass


class DiscountLimitError(PricingError):
    pass


def q(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def pct(x) -> Decimal:
    return Decimal(str(x)) / HUNDRED


@lru_cache
def pricing_rules() -> dict:
    return json.loads((DATA_DIR / "pricing" / "pricing_rules.json").read_text())


@dataclass
class SitePricingInput:
    site_id: str
    site_name: str
    option: dict  # configuration option dict incl. items, product_id, num_chargers, nameplate_grid_kw
    labor_factor: Decimal
    distance_to_panel_ft: Decimal
    transformer_upgrade_required: bool
    grid_capacity_kw: float | None


@dataclass
class PricingOptions:
    additional_discount_pct: Decimal = ZERO
    premium_sla: bool = False
    extended_warranty: bool = True
    optional_items: dict[str, int] = field(default_factory=dict)  # product_id -> qty

    @classmethod
    def from_dict(cls, d: dict | None) -> PricingOptions:
        d = d or {}
        return cls(
            additional_discount_pct=Decimal(str(d.get("additional_discount_pct", "0"))),
            premium_sla=bool(d.get("premium_sla", False)),
            extended_warranty=bool(d.get("extended_warranty", True)),
            optional_items={k: int(v) for k, v in (d.get("optional_items") or {}).items() if int(v) > 0},
        )

    def to_dict(self) -> dict:
        return {
            "additional_discount_pct": str(self.additional_discount_pct),
            "premium_sla": self.premium_sla,
            "extended_warranty": self.extended_warranty,
            "optional_items": self.optional_items,
        }


@dataclass
class Line:
    category: str
    description: str
    quantity: Decimal
    unit_price: Decimal
    site_id: str | None = None
    product_id: str | None = None
    recurring: bool = False
    optional: bool = False
    discount_pct: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return q(self.quantity * self.unit_price)

    def to_dict(self) -> dict:
        return {
            "category": self.category, "description": self.description, "quantity": str(self.quantity),
            "unit_price": str(q(self.unit_price)), "line_total": str(self.total), "site_id": self.site_id,
            "product_id": self.product_id, "recurring": self.recurring, "optional": self.optional,
            "discount_pct": str(self.discount_pct),
        }


def _price(products: dict, pid: str, attr: str = "unit_price") -> Decimal:
    p = products.get(pid)
    if p is None:
        raise PricingError(f"Product {pid} not found in catalog")
    v = p.get(attr)
    if v is None or str(v).strip() == "":
        raise PricingError(f"Missing {attr} for product {pid}")
    return Decimal(str(v))


def calculate(
    sites: list[SitePricingInput],
    products: dict[str, dict],
    customer_discount_pct: Decimal,
    options: PricingOptions,
    warranty_years_required: int | None = None,
    rules: dict | None = None,
) -> dict:
    rules = rules or pricing_rules()
    if not sites:
        raise PricingError("No selected configurations to price")
    infra = rules["infrastructure"]
    lines: list[Line] = []
    steps: list[str] = []
    site_totals: dict[str, dict] = {}
    charger_count = 0
    hardware_chargers = ZERO
    charger_models: dict[str, int] = {}
    ports = 0

    # 1. per-site lines
    for s in sites:
        o = s.option
        st = {"site_id": s.site_id, "site_name": s.site_name, "hardware": ZERO, "installation": ZERO, "infrastructure": ZERO}
        install_total = ZERO
        for item in o["items"]:
            pid, qty = item["product_id"], int(item["quantity"])
            prod = products.get(pid)
            if prod is None:
                raise PricingError(f"Product {pid} not found in catalog")
            if prod["product_type"] == "software":
                ports += qty
                continue
            unit = _price(products, pid)
            ln = Line("Hardware" if prod["product_type"] == "charger" else "Accessory", f"{prod['name']} — {s.site_name}", Decimal(qty), unit, s.site_id, pid)
            lines.append(ln)
            st["hardware"] += ln.total
            install_total += Decimal(qty) * _price(products, pid, "install_cost") * s.labor_factor
            if prod["product_type"] == "charger":
                charger_count += qty
                hardware_chargers += ln.total
                charger_models[pid] = charger_models.get(pid, 0) + qty
        inst = Line("Installation", f"Installation & commissioning — {s.site_name}", Decimal(1), q(install_total), s.site_id)
        lines.append(inst)
        st["installation"] = inst.total
        service_kw = Decimal(str(min(float(o["nameplate_grid_kw"]), s.grid_capacity_kw) if s.grid_capacity_kw else float(o["nameplate_grid_kw"])))
        infra_amt = (Decimal(infra["site_base_allowance"]) + Decimal(infra["per_kw_of_service"]) * service_kw
                     + Decimal(infra["trenching_per_ft"]) * s.distance_to_panel_ft)
        if s.transformer_upgrade_required:
            infra_amt += Decimal(infra["transformer_upgrade_allowance"])
        inf = Line("Infrastructure", f"Electrical infrastructure allowance — {s.site_name}", Decimal(1), q(infra_amt), s.site_id)
        lines.append(inf)
        st["infrastructure"] = inf.total
        steps.append(
            f"{s.site_name}: infrastructure = {infra['site_base_allowance']} base + {infra['per_kw_of_service']}/kW × {service_kw:.1f} kW"
            f" + {infra['trenching_per_ft']}/ft × {s.distance_to_panel_ft} ft" + (f" + {infra['transformer_upgrade_allowance']} transformer" if s.transformer_upgrade_required else "")
            + f" = {inf.total}; installation × labor factor {s.labor_factor} = {inst.total}"
        )
        site_totals[s.site_id] = st

    # Project-level recurring and services
    if ports:
        lines.append(Line("Software", "Charge Management Software — year 1 (per port)", Decimal(ports), _price(products, "VT-CMS"), product_id="VT-CMS", recurring=True))
    maint_std = ZERO
    for s in sites:
        for item in s.option["items"]:
            prod = products[item["product_id"]]
            if prod["product_type"] in ("charger", "accessory") and Decimal(str(prod.get("annual_maintenance") or 0)) > 0:
                ln = Line("Maintenance", f"Standard Maintenance — year 1: {prod['name']} — {s.site_name}", Decimal(item["quantity"]),
                          _price(products, item["product_id"], "annual_maintenance"), s.site_id, "VT-SVC-STD", recurring=True)
                lines.append(ln)
                maint_std += ln.total
    if options.premium_sla:
        uplift = q(maint_std * pct(rules["premium_sla_uplift_pct"]))
        lines.append(Line("Service Package", f"Premium Uptime Package (97% SLA) — {rules['premium_sla_uplift_pct']}% uplift on maintenance, year 1",
                          Decimal(1), uplift, product_id="VT-SVC-PREM", recurring=True, optional=True))
    if options.extended_warranty and warranty_years_required:
        for pid, qty in charger_models.items():
            prod = products[pid]
            ext = max(0, int(warranty_years_required) - int(prod.get("warranty_years") or 0))
            ext = min(ext, int(prod.get("max_warranty_extension_years") or 0))
            if ext > 0:
                unit = q(_price(products, pid) * pct(rules["extended_warranty_pct_of_unit_price_per_year"]) * ext)
                lines.append(Line("Warranty", f"Extended warranty +{ext} yr (to {warranty_years_required} yr total): {prod['name']}", Decimal(qty), unit,
                                  product_id="VT-WAR-EXT", optional=True))
    for pid, qty in sorted(options.optional_items.items()):
        prod = products.get(pid)
        if prod is None or not prod.get("optional"):
            raise PricingError(f"{pid} is not an optional catalog item")
        lines.append(Line("Optional Service", prod["name"], Decimal(qty), _price(products, pid), product_id=pid, optional=True))

    # 2. volume discount
    vol_pct = ZERO
    for tier in rules["volume_discount_tiers"]:
        if charger_count >= tier["min_chargers"]:
            vol_pct = Decimal(tier["pct"])
            break
    if vol_pct > 0:
        amt = q(hardware_chargers * pct(vol_pct))
        lines.append(Line("Discount", f"Volume discount {vol_pct}% on charger hardware ({charger_count} chargers)", Decimal(1), -amt, discount_pct=vol_pct))
        steps.append(f"Volume discount: {charger_count} chargers → {vol_pct}% × {hardware_chargers} = -{amt}")
    # 3. multi-site discount on installation
    inst_total = sum((l.total for l in lines if l.category == "Installation"), ZERO)
    ms = rules["multi_site"]
    ms_amt = ZERO
    if len(sites) >= ms["min_sites"]:
        ms_amt = q(inst_total * pct(ms["installation_discount_pct"]))
        lines.append(Line("Discount", f"Multi-site installation discount {ms['installation_discount_pct']}% ({len(sites)} sites)", Decimal(1), -ms_amt,
                          discount_pct=Decimal(ms["installation_discount_pct"])))
        steps.append(f"Multi-site discount: {ms['installation_discount_pct']}% × {inst_total} = -{ms_amt}")

    hw_net = sum((l.total for l in lines if l.category in ("Hardware", "Accessory")), ZERO) - (q(hardware_chargers * pct(vol_pct)) if vol_pct else ZERO)
    inst_net = inst_total - ms_amt
    infra_total = sum((l.total for l in lines if l.category == "Infrastructure"), ZERO)
    # 4. PM fee
    pm = q((hw_net + inst_net + infra_total) * pct(rules["project_management_pct"]))
    lines.append(Line("Project Management", f"Project management & engineering ({rules['project_management_pct']}%)", Decimal(1), pm))
    steps.append(f"Project management: {rules['project_management_pct']}% × ({hw_net} + {inst_net} + {infra_total}) = {pm}")
    # 5. contingency
    cont = q((inst_net + infra_total) * pct(rules["contingency_pct"]))
    lines.append(Line("Contingency", f"Installation & infrastructure contingency ({rules['contingency_pct']}%)", Decimal(1), cont))
    steps.append(f"Contingency: {rules['contingency_pct']}% × ({inst_net} + {infra_total}) = {cont}")
    # 6. subtotal
    subtotal = sum((l.total for l in lines), ZERO)
    steps.append(f"Subtotal = Σ lines = {subtotal}")
    # 7. commercial discount
    disc_pct = Decimal(str(customer_discount_pct)) + options.additional_discount_pct
    if disc_pct < 0:
        raise DiscountLimitError("Discount cannot be negative")
    max_pct = Decimal(rules["max_discount_pct"])
    if disc_pct > max_pct:
        raise DiscountLimitError(f"Total commercial discount {disc_pct}% exceeds the maximum permitted {max_pct}%")
    disc_base = subtotal - cont
    disc_amt = q(disc_base * pct(disc_pct))
    if disc_amt > 0:
        lines.append(Line("Discount", f"Commercial discount {disc_pct}% (customer agreement {customer_discount_pct}% + negotiated {options.additional_discount_pct}%)",
                          Decimal(1), -disc_amt, discount_pct=disc_pct))
    steps.append(f"Commercial discount: {disc_pct}% × (subtotal {subtotal} − contingency {cont}) = -{disc_amt}")
    total = subtotal - disc_amt
    steps.append(f"Total = {subtotal} − {disc_amt} = {total}")

    line_dicts = [dict(l.to_dict(), line_number=i + 1) for i, l in enumerate(lines)]
    recon = sum((Decimal(l["line_total"]) for l in line_dicts), ZERO)
    if recon != total:
        raise PricingError(f"Quote lines do not reconcile: {recon} != {total}")

    def cat(*names):
        return sum((l.total for l in lines if l.category in names), ZERO)

    arr = sum((l.total for l in lines if l.recurring), ZERO)
    threshold = Decimal(rules["discount_approval_threshold_pct"])
    for st in site_totals.values():
        st["total_before_project_items"] = st["hardware"] + st["installation"] + st["infrastructure"]
    return {
        "currency": rules["currency"],
        "lines": line_dicts,
        "totals": {
            "hardware": str(cat("Hardware", "Accessory")),
            "installation": str(cat("Installation")),
            "infrastructure": str(cat("Infrastructure")),
            "software": str(cat("Software")),
            "maintenance": str(cat("Maintenance", "Service Package")),
            "warranty": str(cat("Warranty")),
            "optional_services": str(cat("Optional Service")),
            "project_management": str(pm),
            "contingency": str(cont),
            "volume_discount": str(q(hardware_chargers * pct(vol_pct)) if vol_pct else ZERO),
            "multi_site_discount": str(ms_amt),
            "subtotal": str(subtotal),
            "discount_pct": str(disc_pct),
            "discount_amount": str(disc_amt),
            "total": str(total),
            "annual_recurring": str(arr),
            "one_time": str(total - arr),
        },
        "by_site": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in st.items()} for st in site_totals.values()],
        "charger_count": charger_count,
        "port_count": ports,
        "calculation_steps": steps,
        "calculation_order": rules["calculation_order"],
        "approval": {
            "threshold_pct": str(threshold),
            "requires_commercial_manager": disc_pct > threshold,
            "max_discount_pct": str(max_pct),
        },
        "options": options.to_dict(),
        "customer_discount_pct": str(customer_discount_pct),
        "reconciled": True,
    }
