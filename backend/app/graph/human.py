"""Human-in-the-loop checkpoint nodes.

Each node calls ``interrupt()`` which persists the graph state through the checkpointer and pauses
execution. On resume (``Command(resume=payload)``) the node re-executes from the top, receives the
payload, records the approval and applies the decision. The API layer validates payloads before
resuming; these nodes re-check invariants (e.g. a mandatory compliance FAIL can never be approved).
"""
from __future__ import annotations

from decimal import Decimal

from langgraph.types import interrupt
from sqlalchemy import select

from app.database.session import session_scope
from app.models import Approval, Configuration, Proposal, Quote, Requirement, WorkflowExecution, utcnow
from app.services.events import audit, emit
from app.services.proposal_builder import build_content
from app.services.proposal_pdf import render_proposal_pdf

CHECKPOINTS = ["requirements_review", "configuration_selection", "compliance_review", "commercial_approval", "proposal_release"]


class InvalidDecision(Exception):
    pass


def _record(wf_id: str, kind: str, payload: dict) -> None:
    with session_scope() as db:
        db.add(Approval(workflow_id=wf_id, approval_type=kind, decision=payload.get("decision", "approve"),
                        approver=payload.get("approver") or "Demo User", approver_role=payload.get("approver_role") or "sales_engineer",
                        comments=payload.get("comments"), payload={k: v for k, v in payload.items() if k not in ("approver", "comments")}))
    emit(wf_id, "approval_recorded", kind, f"{kind.replace('_', ' ').title()}: {payload.get('decision', 'approve')} by {payload.get('approver') or 'Demo User'}",
         {"decision": payload.get("decision")})


def requirements_review(state: dict) -> dict:
    payload = interrupt({"checkpoint": "requirements_review", "message": "Review and approve extracted requirements"})
    wf_id = state["workflow_id"]
    decision = payload.get("decision", "approve")
    _record(wf_id, "requirements_review", payload)
    if decision == "approve":
        with session_scope() as db:
            for r in db.scalars(select(Requirement).where(Requirement.rfp_id == state["rfp_id"], Requirement.status == "EXTRACTED")).all():
                r.status = "CONFIRMED"
    return {"last_decision": decision, "approval_status": {**(state.get("approval_status") or {}), "requirements_review": decision}}


def configuration_selection(state: dict) -> dict:
    payload = interrupt({"checkpoint": "configuration_selection", "message": "Select one configuration per site"})
    wf_id = state["workflow_id"]
    selections: dict[str, str] = dict(state.get("selected_configurations") or {})
    with session_scope() as db:
        active = db.scalars(select(Configuration).where(Configuration.workflow_id == wf_id, Configuration.superseded.is_(False))).all()
        by_site: dict[str, list[Configuration]] = {}
        for c in active:
            by_site.setdefault(c.site_id, []).append(c)
        strategy = payload.get("strategy")
        for site_id, opts in by_site.items():
            chosen = (payload.get("selections") or {}).get(site_id)
            if chosen is None and strategy:
                match = next((o for o in opts if o.option_key == strategy), None) or next((o for o in opts if o.is_recommended), opts[0])
                chosen = match.id
            if chosen is None:
                chosen = selections.get(site_id) or next((o.id for o in opts if o.is_recommended), opts[0].id)
            if chosen not in {o.id for o in opts}:
                raise InvalidDecision(f"Configuration {chosen} is not an active option for site {site_id}")
            selections[site_id] = chosen
            for o in opts:
                o.is_selected = o.id == chosen
    _record(wf_id, "configuration_selection", {**payload, "decision": "select", "selections": selections})
    return {"selected_configurations": selections, "last_decision": "select",
            "approval_status": {**(state.get("approval_status") or {}), "configuration_selection": "select"}}


def compliance_review(state: dict) -> dict:
    payload = interrupt({"checkpoint": "compliance_review", "status": state.get("compliance_status"),
                         "message": "Review compliance results and unresolved items"})
    wf_id = state["workflow_id"]
    decision = payload.get("decision", "approve")
    if decision == "approve" and state.get("compliance_status") == "FAIL":
        raise InvalidDecision("Mandatory compliance failures cannot be approved; revise the configuration")
    if decision == "approve" and not payload.get("acknowledge_review_items"):
        raise InvalidDecision("REVIEW items must be explicitly acknowledged")
    _record(wf_id, "compliance_review", payload)
    update = {"last_decision": decision, "approval_status": {**(state.get("approval_status") or {}), "compliance_review": decision}}
    if decision == "revise":
        sites = payload.get("sites") or list((state.get("selected_configurations") or {}).keys())
        with session_scope() as db:
            excl = {}
            for sid in sites:
                cfg = db.get(Configuration, state["selected_configurations"][sid])
                excl[sid] = {"exclude": sorted(set(payload.get("exclude_products", [])) | ({cfg.primary_product_id} if payload.get("exclude_current") else set()))}
        update["revision_context"] = {"sites": excl, "history": (state.get("revision_context") or {}).get("history", {})}
    return update


def commercial_approval(state: dict) -> dict:
    payload = interrupt({"checkpoint": "commercial_approval", "quote": state.get("quote"), "message": "Approve the commercial quotation"})
    wf_id = state["workflow_id"]
    decision = payload.get("decision", "approve")
    update: dict = {"last_decision": decision}
    with session_scope() as db:
        if decision == "approve":
            quote_id = payload.get("quote_id") or (state.get("quote") or {}).get("quote_id")
            q = db.get(Quote, quote_id)
            if q is None or q.workflow_id != wf_id:
                raise InvalidDecision("Quote not found for this workflow")
            if q.pricing_snapshot.get("approval", {}).get("requires_commercial_manager") and payload.get("approver_role") != "commercial_manager":
                raise InvalidDecision(f"Discount {q.discount_pct}% exceeds threshold; commercial manager approval required")
            for other in db.scalars(select(Quote).where(Quote.workflow_id == wf_id, Quote.id != q.id, Quote.status.in_(["Draft", "Submitted"]))).all():
                other.status = "Superseded"
            q.status, q.approval_status = "Approved", f"Approved by {payload.get('approver') or 'Demo User'}"
            audit("quote", q.id, "approved", payload.get("approver") or "Demo User", {"role": payload.get("approver_role"), "total": str(q.total)}, wf_id, db=db)
            update["quote"] = {"quote_id": q.id, "quote_number": q.quote_number, "version": q.version, "total": str(q.total), "line_count": len(q.lines)}
            wf = db.get(WorkflowExecution, wf_id)
            wf.opportunity.value_usd = q.total
        elif decision == "request_changes":
            if payload.get("pricing_options"):
                update["pricing_options"] = payload["pricing_options"]
    _record(wf_id, "commercial_approval", payload)
    update["approval_status"] = {**(state.get("approval_status") or {}), "commercial_approval": decision}
    return update


def proposal_release(state: dict) -> dict:
    payload = interrupt({"checkpoint": "proposal_release", "proposal": state.get("proposal"), "message": "Approve the customer-facing proposal"})
    wf_id = state["workflow_id"]
    decision = payload.get("decision", "approve")
    update: dict = {"last_decision": decision}
    with session_scope() as db:
        prop = db.get(Proposal, (state.get("proposal") or {}).get("proposal_id"))
        if prop is None:
            raise InvalidDecision("Proposal not found")
        if decision == "approve":
            if not prop.consistency_check.get("passed"):
                raise InvalidDecision("Proposal failed consistency checks and cannot be released")
            from app.agents.proposal import proposal_path

            content = build_content(db, wf_id, state["site_requirements"])
            content["executive_summary"] = prop.content["executive_summary"]  # keep the reviewed text
            path = proposal_path(wf_id, prop.version, final=True)
            render_proposal_pdf(content, path, draft=False)
            prop.file_path, prop.status, prop.released_at = str(path), "Released", utcnow()
            wf = db.get(WorkflowExecution, wf_id)
            wf.opportunity.stage = "Proposal Submitted"
            update["proposal"] = {**state["proposal"], "status": "Released"}
            update["final_status"] = "completed"
        elif decision == "reject":
            prop.status = "Rejected"
            update["final_status"] = "rejected"
    _record(wf_id, "proposal_release", payload)
    update["approval_status"] = {**(state.get("approval_status") or {}), "proposal_release": decision}
    return update


def validate_resume(checkpoint: str, payload: dict, state: dict) -> None:
    """Pre-flight validation used by the API so invalid decisions never reach the graph."""
    d = payload.get("decision", "approve")
    allowed = {
        "requirements_review": {"approve", "re_extract"},
        "configuration_selection": {"select", "approve"},
        "compliance_review": {"approve", "revise", "reject"},
        "commercial_approval": {"approve", "request_changes", "reject"},
        "proposal_release": {"approve", "regenerate", "reject"},
    }[checkpoint]
    if d not in allowed:
        raise InvalidDecision(f"Decision '{d}' not allowed at {checkpoint}; expected one of {sorted(allowed)}")
    if checkpoint == "compliance_review" and d == "approve":
        if state.get("compliance_status") == "FAIL":
            raise InvalidDecision("Mandatory compliance failures cannot be approved; revise the configuration")
        if not payload.get("acknowledge_review_items"):
            raise InvalidDecision("REVIEW items must be explicitly acknowledged (acknowledge_review_items=true)")
    if checkpoint == "commercial_approval" and d == "approve":
        with session_scope() as db:
            qid = payload.get("quote_id") or (state.get("quote") or {}).get("quote_id")
            q = db.get(Quote, qid) if qid else None
            if q is None or q.workflow_id != state["workflow_id"]:
                raise InvalidDecision("quote_id does not belong to this workflow")
            if q.status not in ("Draft", "Submitted"):
                raise InvalidDecision(f"Quote v{q.version} is {q.status} and cannot be approved")
            if q.pricing_snapshot.get("approval", {}).get("requires_commercial_manager") and payload.get("approver_role") != "commercial_manager":
                raise InvalidDecision(f"Commercial discount {Decimal(q.discount_pct)}% exceeds the 10% threshold — requires approver_role=commercial_manager")
    if checkpoint == "proposal_release" and d == "approve":
        with session_scope() as db:
            prop = db.get(Proposal, (state.get("proposal") or {}).get("proposal_id"))
            if prop is None or not prop.consistency_check.get("passed"):
                raise InvalidDecision("Proposal failed consistency checks and cannot be released")
