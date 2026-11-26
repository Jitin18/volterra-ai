"""Decimal pricing engine."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.evaluation.runner import golden_pricing_case
from app.pricing.engine import DiscountLimitError, PricingError, PricingOptions, SitePricingInput, calculate


def _site(sid, pid="VT-DC90", qty=4, cap=600.0):
    return SitePricingInput(sid, f"Site {sid}", {"items": [{"product_id": pid, "quantity": qty, "role": "charger"},
                                                         {"product_id": "VT-CMS", "quantity": qty * 2, "role": "software"}],
                                               "nameplate_grid_kw": qty * 95.0}, Decimal("1.1"), Decimal("120"), False, cap)


def test_golden_case_matches_hand_calculation(products):
    res, expected = golden_pricing_case(products)
    assert Decimal(res["totals"]["total"]) == expected


def test_multi_site_quote_lines_reconcile(products):
    res = calculate([_site("A"), _site("B"), _site("C", "VT-DC120", 6)], products, Decimal("3"), PricingOptions(premium_sla=True), 5)
    total = Decimal(res["totals"]["total"])
    assert sum(Decimal(l["line_total"]) for l in res["lines"]) == total
    assert any("Multi-site" in l["description"] for l in res["lines"])
    assert {b["site_id"] for b in res["by_site"]} == {"A", "B", "C"}
    assert Decimal(res["totals"]["annual_recurring"]) == sum(Decimal(l["line_total"]) for l in res["lines"] if l["recurring"])


def test_excessive_discount_rejected(products):
    with pytest.raises(DiscountLimitError):
        calculate([_site("A")], products, Decimal("5"), PricingOptions(additional_discount_pct=Decimal("16")))


def test_discount_above_threshold_requires_manager(products):
    r = calculate([_site("A")], products, Decimal("3"), PricingOptions(additional_discount_pct=Decimal("7.5")))
    assert r["approval"]["requires_commercial_manager"] is True
    r = calculate([_site("A")], products, Decimal("3"), PricingOptions(additional_discount_pct=Decimal("7")))
    assert r["approval"]["requires_commercial_manager"] is False


def test_missing_product_price_raises(products):
    broken = {**products, "VT-DC90": {**products["VT-DC90"], "unit_price": None}}
    with pytest.raises(PricingError, match="Missing unit_price"):
        calculate([_site("A")], broken, Decimal("0"), PricingOptions())


def test_amounts_are_exact_cents(products):
    r = calculate([_site("A", qty=3)], products, Decimal("3.33"), PricingOptions(additional_discount_pct=Decimal("0.01")))
    for l in r["lines"]:
        assert Decimal(l["line_total"]).as_tuple().exponent == -2
    assert "e" not in r["totals"]["total"].lower()
