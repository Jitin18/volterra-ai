"""LangGraph workflow integration: checkpoints, resume, loops, idempotency, proposal integrity, API."""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.database.session import session_scope
from app.graph.human import InvalidDecision, validate_resume
from app.graph.runner import WorkflowRunner
from app.models import AgentTrace, Approval, Proposal, Quote, WorkflowExecution
from app.services.proposal_builder import check_consistency
from app.services.quoting import create_quote_version, price_workflow
from app.pricing.engine import PricingOptions


def wf_status(wf_id):
    with session_scope() as db:
        w = db.get(WorkflowExecution, wf_id)
        return w.status, w.pending_checkpoint


def advance(runner, wf_id, strategy="balanced", until="end"):
    steps = {
        "requirements_review": {"decision": "approve", "approver": "test"},
        "configuration_selection": {"decision": "select", "strategy": strategy},
        "compliance_review": {"decision": "approve", "acknowledge_review_items": True, "approver": "test"},
        "commercial_approval": {"decision": "approve", "approver": "test", "approver_role": "sales_manager"},
        "proposal_release": {"decision": "approve", "approver": "test"},
    }
    for _ in range(12):
        status, cp = wf_status(wf_id)
        if status != "awaiting_approval" or cp == until:
            return status, cp
        validate_resume(cp, steps[cp], runner.state(wf_id))
        runner.resume(wf_id, steps[cp], background=False)
    return wf_status(wf_id)


def test_full_northstar_workflow_generates_released_proposal(runner, new_workflow):
    wf_id = new_workflow("northstar")
    assert wf_status(wf_id) == ("awaiting_approval", "requirements_review")
    assert advance(runner, wf_id) == ("completed", None)
    with session_scope() as db:
        prop = db.scalar(select(Proposal).where(Proposal.workflow_id == wf_id))
        assert prop.status == "Released" and prop.consistency_check["passed"]
        assert open(prop.file_path, "rb").read(4) == b"%PDF"
        assert db.scalar(select(func.count(Approval.id)).where(Approval.workflow_id == wf_id)) >= 4


def test_resume_after_restart_does_not_rerun_completed_steps(runner, new_workflow, tmp_dir):
    wf_id = new_workflow("metrotransit")
    # Simulate a process restart: a brand-new runner backed by the same durable checkpoint DB.
    fresh = WorkflowRunner(str(tmp_dir / "checkpoints.db"))
    fresh.resume(wf_id, {"decision": "approve", "approver": "test"}, background=False)
    assert wf_status(wf_id)[1] == "configuration_selection"
    with session_scope() as db:
        n = db.scalar(select(func.count(AgentTrace.id)).where(AgentTrace.workflow_id == wf_id, AgentTrace.node_name == "rfp_intake"))
        assert n == 1  # intake & extraction were not re-executed


def test_compliance_failure_loops_back_to_configuration(runner, new_workflow):
    wf_id = new_workflow("northstar")
    advance(runner, wf_id, until="configuration_selection")
    runner.resume(wf_id, {"decision": "select", "strategy": "performance"}, background=False)  # DC 180 misses the delivery deadline
    s = runner.state(wf_id)
    assert s["revision_count"] >= 1
    assert wf_status(wf_id)[1] == "configuration_selection"
    excluded = {p for v in (s["revision_context"].get("history") or {}).values() for p in v}
    assert "VT-DC180" in excluded
    for opts in s["candidate_configurations"].values():
        assert all(o["product_id"] not in excluded or o["revision"] == 0 for o in opts)


def test_failed_compliance_cannot_be_approved():
    with pytest.raises(InvalidDecision):
        validate_resume("compliance_review", {"decision": "approve", "acknowledge_review_items": True}, {"compliance_status": "FAIL"})
    with pytest.raises(InvalidDecision):
        validate_resume("compliance_review", {"decision": "approve"}, {"compliance_status": "REVIEW"})


def test_duplicate_quote_request_is_idempotent(runner, new_workflow):
    wf_id = new_workflow("urbancharge")
    advance(runner, wf_id, until="commercial_approval")
    with session_scope() as db:
        pricing = price_workflow(db, wf_id, PricingOptions(), runner.state(wf_id)["site_requirements"])
        q1, c1 = create_quote_version(db, wf_id, pricing, "test", "dup test", "dup-key-1")
        q2, c2 = create_quote_version(db, wf_id, pricing, "test", "dup test", "dup-key-1")
        assert c1 and not c2 and q1.id == q2.id
        assert db.scalar(select(func.count(Quote.id)).where(Quote.idempotency_key == "dup-key-1")) == 1


def test_proposal_data_mismatch_is_detected(runner, new_workflow, products):
    wf_id = new_workflow("northstar")
    advance(runner, wf_id, until="proposal_release")
    with session_scope() as db:
        prop = db.scalar(select(Proposal).where(Proposal.workflow_id == wf_id))
        quote = db.get(Quote, prop.quote_id)
        from app.models import Configuration

        configs = [db.get(Configuration, c) for c in quote.pricing_snapshot["configuration_ids"]]
        content = dict(prop.content)
        assert check_consistency(content, quote, configs, products)["passed"]
        tampered = {**content, "commercial": {**content["commercial"], "total": str(quote.total + Decimal("1000"))}}
        assert not check_consistency(tampered, quote, configs, products)["passed"]
        claims = {**content, "executive_summary": {**content["executive_summary"], "text": "Uptime is guaranteed."}}
        res = check_consistency(claims, quote, configs, products)
        assert not next(c for c in res["checks"] if c["check"] == "unsupported_claims")["passed"]


def test_api_rejects_bad_upload_and_wrong_checkpoint(new_workflow):
    from fastapi.testclient import TestClient

    from app.main import app

    wf_id = new_workflow("northstar")
    with TestClient(app) as client:
        r = client.post("/api/rfps/upload", files={"file": ("rfp.exe", b"MZ", "application/octet-stream")})
        assert r.status_code == 415
        r = client.post(f"/api/workflows/{wf_id}/resume", json={"checkpoint": "commercial_approval", "decision": "approve"})
        assert r.status_code == 409
        r = client.get(f"/api/workflows/{wf_id}")
        assert r.status_code == 200 and r.json()["pending_checkpoint"] == "requirements_review"
        assert client.get("/api/workflows/WF-DOESNOTEXIST").status_code == 404
