"""The evaluation framework itself runs and meets its quality gates."""
from __future__ import annotations

from app.evaluation.runner import eval_compliance, eval_configuration, eval_extraction, eval_pricing


def _gate(rows):
    failing = [r for r in rows if r["passed"] is False]
    assert not failing, failing


def test_extraction_quality_gates():
    _gate(eval_extraction())


def test_configuration_quality_gates():
    _gate(eval_configuration())


def test_compliance_quality_gates():
    _gate(eval_compliance())


def test_pricing_quality_gates():
    _gate(eval_pricing())
