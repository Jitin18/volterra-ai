"""Traces, dashboard, analytics and system info."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db
from app.models import (
    RFP,
    AgentTrace,
    Approval,
    ComplianceResult,
    EvaluationResult,
    Opportunity,
    Proposal,
    WorkflowEvent,
    WorkflowExecution,
)
from app.schemas.api import TraceOut

router = APIRouter(prefix="/api", tags=["insights"])

# Illustrative assumption (not measured) used only for the manual-vs-AI comparison, clearly labelled in the UI.
MANUAL_BASELINE_HOURS = {"Document review & requirement capture": 6.0, "Site & grid assessment": 5.0, "Configuration design": 8.0,
                         "Compliance check": 4.0, "Pricing & quote build": 5.0, "Proposal writing": 8.0}


@router.get("/system")
def system() -> dict:
    s = get_settings()
    return {"app": s.app_name, "llm_mode": s.effective_llm_mode, "llm_model": s.llm_model if s.effective_llm_mode == "live" else None,
            "mock_reason": None if s.effective_llm_mode == "live" else "LLM_MODE=mock or no API key configured — deterministic extraction and templates are used; no output is presented as LLM reasoning.",
            "synthetic_data": True}


@router.get("/traces", response_model=list[TraceOut])
def traces(workflow_id: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    stmt = select(AgentTrace).order_by(AgentTrace.started_at.desc()).limit(min(limit, 1000))
    if workflow_id:
        stmt = select(AgentTrace).where(AgentTrace.workflow_id == workflow_id).order_by(AgentTrace.started_at)
    return db.scalars(stmt).all()


@router.get("/traces/{trace_id}", response_model=TraceOut)
def trace(trace_id: str, db: Session = Depends(get_db)):
    t = db.get(AgentTrace, trace_id)
    if not t:
        raise HTTPException(404, "Trace not found")
    return t


def _approval_wait_times(db: Session) -> dict[str, list[float]]:
    waits: dict[str, list[float]] = defaultdict(list)
    events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.event_type.in_(["awaiting_approval", "approval_recorded"])).order_by(WorkflowEvent.id)).all()
    open_: dict[tuple, object] = {}
    for e in events:
        k = (e.workflow_id, e.stage)
        if e.event_type == "awaiting_approval":
            open_[k] = e.created_at
        elif k in open_:
            waits[e.stage].append((e.created_at - open_.pop(k)).total_seconds())
    return waits


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict:
    opps = db.scalars(select(Opportunity)).all()
    wfs = db.scalars(select(WorkflowExecution).order_by(WorkflowExecution.started_at.desc())).all()
    active = [o for o in opps if not o.stage.startswith("Closed")]
    pipeline: dict[str, dict] = {}
    for o in opps:
        p = pipeline.setdefault(o.stage, {"stage": o.stage, "synthetic_value": Decimal(0), "live_value": Decimal(0), "count": 0})
        p["count"] += 1
        if o.value_usd:
            p["synthetic_value" if o.is_synthetic_history else "live_value"] += o.value_usd
    order = ["Discovery", "Qualification", "Proposal Development", "Proposal Submitted", "Negotiation", "Closed Won"]
    pipe = sorted(pipeline.values(), key=lambda p: order.index(p["stage"]) if p["stage"] in order else 99)
    completed = [w for w in wfs if w.status == "completed" and w.completed_at]
    agent_ms = db.scalar(select(func.avg(AgentTrace.duration_ms)).where(AgentTrace.status == "completed")) or 0
    per_wf_agent = db.execute(select(AgentTrace.workflow_id, func.sum(AgentTrace.duration_ms)).group_by(AgentTrace.workflow_id)).all()
    statuses = defaultdict(int)
    for w in wfs:
        statuses[w.status] += 1
    recent_traces = db.scalars(select(AgentTrace).order_by(AgentTrace.started_at.desc()).limit(8)).all()
    return {
        "kpis": {
            "total_rfps": db.scalar(select(func.count(RFP.id))),
            "active_opportunities": len(active),
            "rfps_in_progress": sum(1 for w in wfs if w.status in ("running", "awaiting_approval", "created")),
            "proposals_generated": db.scalar(select(func.count(Proposal.id))),
            "avg_agent_processing_s": round(sum(v for _, v in per_wf_agent) / len(per_wf_agent) / 1000, 2) if per_wf_agent else None,
            "avg_end_to_end_min": round(sum((w.completed_at - w.started_at).total_seconds() for w in completed) / len(completed) / 60, 1) if completed else None,
            "pipeline_value": str(sum((o.value_usd or 0) for o in active)),
            "pipeline_value_live": str(sum((o.value_usd or 0) for o in active if not o.is_synthetic_history)),
            "pipeline_value_synthetic": str(sum((o.value_usd or 0) for o in active if o.is_synthetic_history)),
            "avg_agent_step_ms": round(agent_ms),
        },
        "pipeline": [{**p, "synthetic_value": str(p["synthetic_value"]), "live_value": str(p["live_value"])} for p in pipe],
        "workflow_status": dict(statuses),
        "pending_approvals": [{"workflow_id": w.id, "checkpoint": w.pending_checkpoint, "account": w.opportunity.account.name,
                               "opportunity": w.opportunity.name, "since": w.started_at.isoformat()} for w in wfs if w.status == "awaiting_approval"],
        "recent_workflows": [{"id": w.id, "account": w.opportunity.account.name, "opportunity": w.opportunity.name, "status": w.status,
                              "stage": w.current_stage, "started_at": w.started_at.isoformat(), "rfp_title": w.rfp.title} for w in wfs[:8]],
        "agent_activity": [{"id": t.id, "workflow_id": t.workflow_id, "agent": t.agent_name, "status": t.status, "duration_ms": t.duration_ms,
                            "summary": t.summary, "at": t.started_at.isoformat()} for t in recent_traces],
        "data_labels": {"pipeline_synthetic": "Opportunities flagged is_synthetic_history are seeded illustrative history.",
                        "live": "Live values come from workflows executed in this application."},
    }


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)) -> dict:
    wfs = db.scalars(select(WorkflowExecution)).all()
    completed = [w for w in wfs if w.status == "completed"]
    traces_ = db.scalars(select(AgentTrace)).all()
    by_agent: dict[str, list[int]] = defaultdict(list)
    for t in traces_:
        if t.status == "completed" and t.duration_ms is not None:
            by_agent[t.agent_name].append(t.duration_ms)
    rounds = db.execute(select(ComplianceResult.workflow_id, ComplianceResult.evaluation_round, func.sum((ComplianceResult.status == "FAIL") & ComplianceResult.mandatory))
                        .group_by(ComplianceResult.workflow_id, ComplianceResult.evaluation_round)).all()
    failed_rounds = sum(1 for r in rounds if (r[2] or 0) > 0)
    proposals = db.scalars(select(Proposal)).all()
    waits = _approval_wait_times(db)
    run = db.scalar(select(EvaluationResult.run_id).order_by(EvaluationResult.id.desc()).limit(1))
    extraction_acc = None
    if run:
        r = db.scalar(select(EvaluationResult).where(EvaluationResult.run_id == run, EvaluationResult.metric == "exact_match_accuracy"))
        extraction_acc = r.value if r else None
    agent_s_per_wf = defaultdict(float)
    for t in traces_:
        agent_s_per_wf[t.workflow_id] += (t.duration_ms or 0) / 1000
    measured_agent_s = round(sum(agent_s_per_wf[w.id] for w in completed) / len(completed), 2) if completed else None
    measured_human_s = round(sum(sum(v) for v in waits.values()) / len(completed), 1) if completed else None
    return {
        "metrics": {
            "rfps_processed": len(wfs), "workflows_completed": len(completed),
            "avg_end_to_end_min": round(sum((w.completed_at - w.started_at).total_seconds() for w in completed if w.completed_at) / len(completed) / 60, 2) if completed else None,
            "extraction_exact_match": extraction_acc,
            "compliance_failure_rate": round(failed_rounds / len(rounds), 3) if rounds else None,
            "compliance_rounds": len(rounds),
            "avg_configuration_revisions": round(sum(w.revision_count for w in wfs) / len(wfs), 2) if wfs else None,
            "proposal_success_rate": round(sum(1 for p in proposals if p.consistency_check.get("passed")) / len(proposals), 3) if proposals else None,
            "proposals": len(proposals),
            "approvals": db.scalar(select(func.count(Approval.id))),
        },
        "agent_durations": [{"agent": a, "avg_ms": round(sum(v) / len(v)), "runs": len(v), "p95_ms": sorted(v)[int(0.95 * (len(v) - 1))]} for a, v in sorted(by_agent.items())],
        "approval_wait_s": [{"checkpoint": k, "avg_s": round(sum(v) / len(v), 1), "count": len(v)} for k, v in waits.items()],
        "manual_vs_ai": {
            "manual_hours_illustrative": MANUAL_BASELINE_HOURS,
            "manual_total_hours_illustrative": sum(MANUAL_BASELINE_HOURS.values()),
            "measured_agent_seconds_per_workflow": measured_agent_s,
            "measured_human_review_seconds_per_workflow": measured_human_s,
            "label": "Manual hours are illustrative assumptions, not measured observations. AI-assisted times are measured from this application's traces and approval events; they exclude customer clarification cycles.",
        },
    }
