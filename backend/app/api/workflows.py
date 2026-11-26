"""Workflow execution, status, SSE events, human checkpoints and per-stage data."""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.database.session import SessionLocal, get_db
from app.graph.human import InvalidDecision, validate_resume
from app.graph.runner import WorkflowBusy, get_runner
from app.graph.workflow import STAGES
from app.models import (
    Approval,
    ComplianceResult,
    Configuration,
    Product,
    Proposal,
    Quote,
    Requirement,
    Site,
    WorkflowEvent,
    WorkflowExecution,
)
from app.pricing.engine import DiscountLimitError, PricingError, PricingOptions
from app.rules.engine import summarize
from app.schemas.api import (
    ApprovalOut,
    EventOut,
    PricingOptionsIn,
    ProposalOut,
    QuoteOut,
    RequirementOut,
    RequirementPatch,
    ResumeRequest,
    StageOut,
    WorkflowCreate,
    WorkflowDetail,
    WorkflowOut,
)
from app.services.catalog import blueprint_dict
from app.services.events import audit, emit
from app.services.extraction import display
from app.services.quoting import price_workflow
from app.services.workflows import create_workflow, initial_state

router = APIRouter(prefix="/api/workflows", tags=["workflows"])
TERMINAL = {"completed", "rejected"}


def _wf(db: Session, wf_id: str) -> WorkflowExecution:
    wf = db.get(WorkflowExecution, wf_id)
    if not wf:
        raise HTTPException(404, "Workflow not found")
    return wf


def compute_stages(db: Session, wf: WorkflowExecution) -> list[StageOut]:
    events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.workflow_id == wf.id).order_by(WorkflowEvent.id)).all()
    st = {k: StageOut(key=k, label=label, kind=kind, status="pending") for k, label, kind in STAGES}
    for e in events:
        s = st.get(e.stage or "")
        if s is None:
            continue
        if e.event_type == "agent_started":
            s.status, s.runs = "running", s.runs + 1
        elif e.event_type == "agent_completed":
            s.status, s.summary, s.duration_ms = "completed", e.message, (e.payload or {}).get("duration_ms")
        elif e.event_type == "agent_failed":
            s.status, s.summary = "failed", e.message
        elif e.event_type == "awaiting_approval":
            s.status, s.runs, s.summary = "needs_review", s.runs + 1, e.message
        elif e.event_type == "approval_recorded":
            s.status, s.summary = "completed", e.message
    if wf.status == "failed":
        for s in st.values():
            if s.status == "running":
                s.status = "failed"
    if wf.status in TERMINAL:
        for s in st.values():
            if s.status == "pending":
                s.status = "skipped"
    elif st["compliance_review"].status == "pending" and st["pricing"].status != "pending":
        st["compliance_review"].status = "skipped"
        st["compliance_review"].summary = "Not required — no REVIEW items"
    return list(st.values())


def detail(db: Session, wf: WorkflowExecution) -> WorkflowDetail:
    d = WorkflowDetail.model_validate(wf)
    d.stages = compute_stages(db, wf)
    d.account_name = wf.opportunity.account.name
    d.opportunity_name = wf.opportunity.name
    d.rfp_title = wf.rfp.title
    d.is_running = get_runner().is_running(wf.id)
    if wf.status == "awaiting_approval":
        try:
            d.pending = get_runner().pending_interrupt(wf.id)
        except Exception:  # noqa: BLE001
            d.pending = None
    return d


@router.post("", response_model=WorkflowDetail, status_code=201)
def start_workflow(body: WorkflowCreate, db: Session = Depends(get_db)):
    try:
        wf, created = create_workflow(db, body.rfp_id, body.idempotency_key)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    if created:
        get_runner().start(wf.id, initial_state(wf))
    return detail(db, wf)


@router.get("", response_model=list[WorkflowDetail])
def list_workflows(db: Session = Depends(get_db)):
    return [detail(db, w) for w in db.scalars(select(WorkflowExecution).order_by(WorkflowExecution.started_at.desc())).all()]


@router.get("/{wf_id}", response_model=WorkflowDetail)
def get_workflow(wf_id: str, db: Session = Depends(get_db)):
    return detail(db, _wf(db, wf_id))


@router.get("/{wf_id}/events")
async def stream_events(wf_id: str, request: Request, last_event_id: str | None = Header(None)):
    with SessionLocal() as db:
        _wf(db, wf_id)

    async def gen():
        last = int(last_event_id or 0)
        idle = 0
        while True:
            if await request.is_disconnected():
                break
            with SessionLocal() as db:
                rows = db.scalars(select(WorkflowEvent).where(WorkflowEvent.workflow_id == wf_id, WorkflowEvent.id > last)
                                  .order_by(WorkflowEvent.id).limit(200)).all()
                status = db.get(WorkflowExecution, wf_id).status
            for r in rows:
                last = r.id
                yield {"id": str(r.id), "event": "workflow", "data": EventOut.model_validate(r).model_dump_json()}
            idle = 0 if rows else idle + 1
            if status in TERMINAL and not rows and idle > 4:
                yield {"event": "end", "data": json.dumps({"status": status})}
                break
            await asyncio.sleep(0.4)

    return EventSourceResponse(gen(), ping=15)


@router.get("/{wf_id}/event-log", response_model=list[EventOut])
def event_log(wf_id: str, db: Session = Depends(get_db)):
    _wf(db, wf_id)
    return db.scalars(select(WorkflowEvent).where(WorkflowEvent.workflow_id == wf_id).order_by(WorkflowEvent.id)).all()


@router.post("/{wf_id}/resume", response_model=WorkflowDetail)
def resume(wf_id: str, body: ResumeRequest, db: Session = Depends(get_db)):
    wf = _wf(db, wf_id)
    runner = get_runner()
    if runner.is_running(wf_id):
        raise HTTPException(409, "Workflow is currently executing")
    if wf.status != "awaiting_approval" or wf.pending_checkpoint != body.checkpoint:
        raise HTTPException(409, f"Workflow is not waiting at '{body.checkpoint}' (status={wf.status}, checkpoint={wf.pending_checkpoint})")
    payload = body.model_dump(exclude_none=True)
    if body.checkpoint == "configuration_selection":
        payload["decision"] = "select"
    try:
        validate_resume(body.checkpoint, payload, runner.state(wf_id))
    except InvalidDecision as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        runner.resume(wf_id, payload)
    except WorkflowBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    db.refresh(wf)
    return detail(db, wf)


@router.post("/{wf_id}/retry", response_model=WorkflowDetail)
def retry(wf_id: str, db: Session = Depends(get_db)):
    wf = _wf(db, wf_id)
    if wf.status != "failed":
        raise HTTPException(409, "Only failed workflows can be retried")
    try:
        get_runner().retry(wf_id)
    except WorkflowBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    return detail(db, wf)


@router.get("/{wf_id}/state")
def graph_state(wf_id: str, db: Session = Depends(get_db)) -> dict:
    _wf(db, wf_id)
    s = get_runner().state(wf_id)
    return {"state": s, "next": get_runner().next_nodes(wf_id)}


# ---------------------------------------------------------------- stage data
@router.get("/{wf_id}/requirements", response_model=list[RequirementOut])
def requirements(wf_id: str, db: Session = Depends(get_db)):
    wf = _wf(db, wf_id)
    return db.scalars(select(Requirement).where(Requirement.rfp_id == wf.rfp_id)).all()


@router.patch("/{wf_id}/requirements/{req_id}", response_model=RequirementOut, tags=["requirements"])
def edit_requirement(wf_id: str, req_id: str, body: RequirementPatch, db: Session = Depends(get_db)):
    wf = _wf(db, wf_id)
    if wf.pending_checkpoint != "requirements_review":
        raise HTTPException(409, "Requirements can only be edited during the requirements review checkpoint")
    r = db.get(Requirement, req_id)
    if not r or r.rfp_id != wf.rfp_id:
        raise HTTPException(404, "Requirement not found")
    old = r.value
    r.value = body.value
    r.display_value = body.display_value or display(body.value, r.unit)
    r.status = "EDITED" if body.value not in (None, "") else "MISSING"
    r.edited_by, r.notes = body.edited_by, body.notes or r.notes
    r.confidence = 1.0 if r.status == "EDITED" else r.confidence
    audit("requirement", r.id, "edited", body.edited_by, {"from": old, "to": body.value, "key": r.req_key}, wf_id, db=db)
    db.commit()
    emit(wf_id, "requirement_edited", "requirements_review", f"{r.label} updated by {body.edited_by}", {"requirement_id": r.id})
    return r


@router.get("/{wf_id}/sites")
def sites(wf_id: str, db: Session = Depends(get_db)) -> list[dict]:
    wf = _wf(db, wf_id)
    models = (get_runner().state(wf_id).get("site_requirements") or {})
    out = []
    for s in db.scalars(select(Site).where(Site.rfp_id == wf.rfp_id).order_by(Site.sequence)).all():
        sel = db.scalar(select(Configuration).where(Configuration.site_id == s.id, Configuration.is_selected.is_(True), Configuration.superseded.is_(False)))
        rec = db.scalar(select(Configuration).where(Configuration.site_id == s.id, Configuration.is_recommended.is_(True), Configuration.superseded.is_(False)))
        show = sel or rec
        out.append({"id": s.id, "name": s.name, "location": s.location, "site_type": s.site_type, "sequence": s.sequence,
                    "blueprint": blueprint_dict(s.blueprint) if s.blueprint else None, "assessment": s.match_assessment,
                    "model": models.get(s.id),
                    "placement": {"configuration_id": show.id, "option_label": show.option_label, "product_id": show.primary_product_id,
                                  "num_chargers": show.num_chargers, "num_connectors": show.num_connectors, "connectors_per_charger": show.primary_product.connectors,
                                  "selected": bool(sel), "load_management": show.requires_load_management} if show else None})
    return out


def config_dict(c: Configuration) -> dict:
    p: Product = c.primary_product
    return {
        "id": c.id, "site_id": c.site_id, "site_name": c.site.name, "option_key": c.option_key, "option_label": c.option_label, "revision": c.revision,
        "product": {"id": p.id, "name": p.name, "category": p.category, "rated_power_kw": p.rated_power_kw, "connectors": p.connectors,
                    "per_connector_max_kw": p.per_connector_max_kw, "lead_time_weeks": p.lead_time_weeks, "availability": p.availability},
        "items": [{"product_id": i.product_id, "name": i.product.name, "quantity": i.quantity, "role": i.role, "notes": i.notes} for i in c.items],
        "num_chargers": c.num_chargers, "num_connectors": c.num_connectors, "total_power_kw": c.total_power_kw,
        "max_concurrent_sessions": c.max_concurrent_sessions, "energy_demand_kwh": c.energy_demand_kwh, "energy_delivered_kwh": c.energy_delivered_kwh,
        "peak_grid_load_kw": c.peak_grid_load_kw, "grid_capacity_kw": c.grid_capacity_kw, "grid_utilization_pct": c.grid_utilization_pct,
        "nameplate_utilization_pct": c.nameplate_utilization_pct, "requires_load_management": c.requires_load_management,
        "hardware_cost": str(c.hardware_cost), "installation_cost": str(c.installation_cost), "annual_maintenance_cost": str(c.annual_maintenance_cost),
        "capex": str(c.hardware_cost + c.installation_cost), "feasibility_status": c.feasibility_status, "simulation": c.metrics.get("simulation"),
        "excluded_products": c.metrics.get("excluded_products"), "candidates_evaluated": c.metrics.get("candidates_evaluated"),
        "feasible_candidates": c.metrics.get("feasible_candidates"), "assumptions": c.assumptions, "advantages": c.advantages,
        "tradeoffs": c.tradeoffs, "rationale": c.rationale, "rationale_source": c.rationale_source, "is_recommended": c.is_recommended,
        "is_selected": c.is_selected, "superseded": c.superseded,
    }


@router.get("/{wf_id}/configurations")
def configurations(wf_id: str, include_superseded: bool = False, db: Session = Depends(get_db)) -> dict:
    _wf(db, wf_id)
    stmt = select(Configuration).where(Configuration.workflow_id == wf_id)
    if not include_superseded:
        stmt = stmt.where(Configuration.superseded.is_(False))
    rows = db.scalars(stmt).all()
    by_site: dict[str, dict] = {}
    for c in sorted(rows, key=lambda c: (c.site.sequence, c.revision, ["cost_optimized", "balanced", "performance"].index(c.option_key))):
        by_site.setdefault(c.site_id, {"site_id": c.site_id, "site_name": c.site.name, "site_type": c.site.site_type, "options": []})["options"].append(config_dict(c))
    return {"sites": list(by_site.values())}


@router.get("/{wf_id}/compliance")
def compliance(wf_id: str, round: int | None = None, db: Session = Depends(get_db)) -> dict:
    wf = _wf(db, wf_id)
    max_round = db.scalar(select(func.max(ComplianceResult.evaluation_round)).where(ComplianceResult.workflow_id == wf_id))
    if not max_round:
        return {"round": 0, "rounds": [], "sites": [], "summary": None, "status": None}
    rnd = round or max_round
    rows = db.scalars(select(ComplianceResult).where(ComplianceResult.workflow_id == wf_id, ComplianceResult.evaluation_round == rnd)).all()
    sites_out: dict[str, dict] = {}
    for r in rows:
        s = sites_out.setdefault(r.configuration_id, {"site_id": r.site_id, "site_name": db.get(Site, r.site_id).name, "configuration_id": r.configuration_id,
                                                      "configuration": None, "results": []})
        s["results"].append({"id": r.id, "rule_id": r.rule_id, "name": r.rule.name, "category": r.rule.category, "requirement": r.requirement,
                             "observed": r.observed, "expected": r.expected, "status": r.status, "explanation": r.explanation, "evidence": r.evidence,
                             "severity": r.severity, "mandatory": r.mandatory, "recommended_action": r.recommended_action})
    all_results = []
    for s in sites_out.values():
        c = db.get(Configuration, s["configuration_id"])
        s["configuration"] = {"option_label": c.option_label, "product_name": c.primary_product.name, "num_chargers": c.num_chargers}
        s["summary"] = summarize(s["results"])
        all_results += s["results"]
    rounds = [{"round": r, "status": summarize([{"status": x.status, "mandatory": x.mandatory, "severity": x.severity} for x in
                                                 db.scalars(select(ComplianceResult).where(ComplianceResult.workflow_id == wf_id, ComplianceResult.evaluation_round == r)).all()])["status"]}
              for r in range(1, max_round + 1)]
    summary = summarize(all_results)
    return {"round": rnd, "rounds": rounds, "sites": list(sites_out.values()), "summary": summary, "status": summary["status"],
            "disclaimer": "Deterministic rules evaluated against synthetic catalog data. Not regulatory certification."}


@router.get("/{wf_id}/pricing")
def pricing(wf_id: str, db: Session = Depends(get_db)) -> dict:
    _wf(db, wf_id)
    s = get_runner().state(wf_id)
    opts = PricingOptions.from_dict(s.get("pricing_options")) if s.get("pricing_options") else None
    if opts is None:
        raise HTTPException(409, "Pricing has not run yet for this workflow")
    try:
        return price_workflow(db, wf_id, opts, s.get("site_requirements"))
    except (PricingError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{wf_id}/pricing/preview")
def pricing_preview(wf_id: str, body: PricingOptionsIn, db: Session = Depends(get_db)) -> dict:
    """Authoritative server-side recalculation for what-if discount/options changes (no writes)."""
    _wf(db, wf_id)
    s = get_runner().state(wf_id)
    merged = {**(s.get("pricing_options") or {}), **body.model_dump(mode="json", exclude_unset=True)}
    try:
        return price_workflow(db, wf_id, PricingOptions.from_dict(merged), s.get("site_requirements"))
    except DiscountLimitError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (PricingError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{wf_id}/quotes", response_model=list[QuoteOut])
def quotes(wf_id: str, db: Session = Depends(get_db)):
    _wf(db, wf_id)
    return db.scalars(select(Quote).where(Quote.workflow_id == wf_id).order_by(Quote.version.desc())).all()


@router.get("/{wf_id}/approvals", response_model=list[ApprovalOut])
def approvals(wf_id: str, db: Session = Depends(get_db)):
    _wf(db, wf_id)
    return db.scalars(select(Approval).where(Approval.workflow_id == wf_id).order_by(Approval.created_at)).all()


@router.get("/{wf_id}/proposal", response_model=ProposalOut | None)
def proposal(wf_id: str, db: Session = Depends(get_db)):
    _wf(db, wf_id)
    return db.scalar(select(Proposal).where(Proposal.workflow_id == wf_id).order_by(Proposal.version.desc()))


@router.get("/{wf_id}/budget")
def budget(wf_id: str, db: Session = Depends(get_db)) -> dict:
    wf = _wf(db, wf_id)
    r = db.scalar(select(Requirement).where(Requirement.rfp_id == wf.rfp_id, Requirement.req_key == "budget_usd"))
    return {"budget_usd": str(Decimal(str(r.value))) if r and r.value is not None else None}
