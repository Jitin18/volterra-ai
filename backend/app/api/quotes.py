"""Quote builder (versions, revisions, comparison, submission, audit) and proposal downloads."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.graph.runner import get_runner
from app.models import AuditEvent, Proposal, Quote, WorkflowExecution
from app.pricing.engine import DiscountLimitError, PricingError, PricingOptions
from app.schemas.api import AuditOut, QuoteDetail, QuoteRevisionRequest
from app.services.events import audit, emit
from app.services.quoting import create_quote_version, price_workflow

router = APIRouter(prefix="/api", tags=["quotes"])


def _quote(db: Session, quote_id: str) -> Quote:
    q = db.get(Quote, quote_id)
    if not q:
        raise HTTPException(404, "Quote not found")
    return q


@router.get("/quotes/{quote_id}", response_model=QuoteDetail)
def get_quote(quote_id: str, db: Session = Depends(get_db)):
    return _quote(db, quote_id)


@router.post("/quotes/{quote_id}/revisions", response_model=QuoteDetail, status_code=201)
def revise_quote(quote_id: str, body: QuoteRevisionRequest, db: Session = Depends(get_db),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    base = _quote(db, quote_id)
    wf = db.get(WorkflowExecution, base.workflow_id)
    if wf.pending_checkpoint != "commercial_approval":
        raise HTTPException(409, "Quote revisions are only allowed while the workflow awaits commercial approval")
    if base.status == "Approved":
        raise HTTPException(409, "Approved quotes are immutable")
    state = get_runner().state(wf.id)
    # Start from the base version's options; only fields the user explicitly changed are overridden.
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"change_summary", "created_by"})
    opts = PricingOptions.from_dict({**(base.pricing_inputs or {}), **changes})
    try:
        pricing = price_workflow(db, wf.id, opts, state.get("site_requirements"))
    except DiscountLimitError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (PricingError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    key = f"{wf.id}:rev:{idempotency_key}" if idempotency_key else None
    quote, created = create_quote_version(db, wf.id, pricing, body.created_by, body.change_summary, key, parent_quote_id=base.id)
    if created:
        for other in db.scalars(select(Quote).where(Quote.workflow_id == wf.id, Quote.id != quote.id, Quote.status.in_(["Draft", "Submitted"]))).all():
            other.status = "Superseded"
    db.commit()
    if created:
        emit(wf.id, "quote_revised", "commercial_approval", f"Quote v{quote.version} saved by {body.created_by}: total ${quote.total:,.2f}",
             {"quote_id": quote.id})
    db.refresh(quote)
    return quote


@router.post("/quotes/{quote_id}/submit", response_model=QuoteDetail)
def submit_quote(quote_id: str, submitted_by: str = "Demo User", db: Session = Depends(get_db)):
    q = _quote(db, quote_id)
    if q.status != "Draft":
        raise HTTPException(409, f"Only Draft quotes can be submitted (status={q.status})")
    q.status = "Submitted"
    needs_mgr = q.pricing_snapshot.get("approval", {}).get("requires_commercial_manager")
    q.approval_status = "Pending Commercial Manager Approval" if needs_mgr else "Pending Commercial Approval"
    audit("quote", q.id, "submitted", submitted_by, {"version": q.version}, q.workflow_id, db=db)
    db.commit()
    return q


@router.get("/quotes/{a}/compare/{b}")
def compare(a: str, b: str, db: Session = Depends(get_db)) -> dict:
    qa, qb = _quote(db, a), _quote(db, b)
    if qa.workflow_id != qb.workflow_id:
        raise HTTPException(422, "Quotes belong to different workflows")
    la = {l.description: l for l in qa.lines}
    lb = {l.description: l for l in qb.lines}
    diff = []
    for desc in sorted(set(la) | set(lb)):
        x, y = la.get(desc), lb.get(desc)
        tx, ty = (x.line_total if x else Decimal(0)), (y.line_total if y else Decimal(0))
        if tx != ty or (x and y and x.quantity != y.quantity):
            diff.append({"description": desc, "a_total": str(tx), "b_total": str(ty), "delta": str(ty - tx),
                         "a_qty": str(x.quantity) if x else None, "b_qty": str(y.quantity) if y else None,
                         "change": "added" if not x else "removed" if not y else "changed"})
    return {"a": {"id": qa.id, "version": qa.version, "total": str(qa.total), "discount_pct": str(qa.discount_pct), "options": qa.pricing_inputs},
            "b": {"id": qb.id, "version": qb.version, "total": str(qb.total), "discount_pct": str(qb.discount_pct), "options": qb.pricing_inputs},
            "total_delta": str(qb.total - qa.total), "lines": diff}


@router.get("/quotes/{quote_id}/audit", response_model=list[AuditOut])
def quote_audit(quote_id: str, db: Session = Depends(get_db)):
    q = _quote(db, quote_id)
    return db.scalars(select(AuditEvent).where(AuditEvent.workflow_id == q.workflow_id, AuditEvent.entity_type == "quote").order_by(AuditEvent.id)).all()


@router.get("/proposals/{proposal_id}/download", tags=["proposals"])
def download(proposal_id: str, db: Session = Depends(get_db)):
    p = db.get(Proposal, proposal_id)
    if not p or not p.file_path or not Path(p.file_path).exists():
        raise HTTPException(404, "Proposal PDF not found")
    suffix = "" if p.status == "Released" else "_DRAFT"
    name = f"Volterra_Proposal_{p.opportunity_id}_v{p.version}{suffix}.pdf"
    return FileResponse(p.file_path, media_type="application/pdf", filename=name, content_disposition_type="inline")
