"""Deterministic compliance rules: labelled cases and blocking semantics."""
from __future__ import annotations

import pytest

from app.database.session import session_scope
from app.evaluation.runner import _base_option, _base_site, compliance_cases
from app.rules.engine import FAIL, PASS, REVIEW, evaluate, overall_status
from app.services.catalog import products_map
from app.services.seed import init_db


def _cases():
    init_db()  # parametrization happens at collection time, before session fixtures run (idempotent)
    with session_scope() as db:
        return products_map(db), compliance_cases(products_map(db))


PRODUCTS, CASES = _cases()


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_labelled_rule_case(case):
    outcome = next(o for o in evaluate(case["site"], case["option"], PRODUCTS[case["option"]["product_id"]]) if o.rule_id == case["rule"])
    assert outcome.status == case["expect"], outcome.explanation
    assert outcome.explanation and outcome.evidence


def test_mandatory_fail_blocks_and_preference_does_not():
    site = _base_site(preferred_type="AC")
    outs = [o.to_dict() for o in evaluate(site, _base_option(PRODUCTS), PRODUCTS["VT-DC90"])]
    pref = next(o for o in outs if o["rule_id"] == "CR-019")
    assert pref["status"] == FAIL and pref["mandatory"] is False
    assert overall_status(outs) == PASS  # preference failure alone does not block

    outs2 = [o.to_dict() for o in evaluate(_base_site(supply_voltage_v=208), _base_option(PRODUCTS), PRODUCTS["VT-DC90"])]
    assert overall_status(outs2) == FAIL


def test_missing_evidence_never_passes():
    outs = {o.rule_id: o.status for o in evaluate(_base_site(grid_capacity_kw=None, temp_min_c=None, warranty_years=None),
                                                  _base_option(PRODUCTS), PRODUCTS["VT-DC90"])}
    assert outs["CR-003"] == REVIEW and outs["CR-013"] == REVIEW and outs["CR-010"] == REVIEW
