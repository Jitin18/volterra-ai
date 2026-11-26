"""Persisted workflow events (the SSE stream reads from this table) and audit events."""
from __future__ import annotations

from app.database.session import session_scope
from app.models import AuditEvent, WorkflowEvent, WorkflowExecution, utcnow


def emit(workflow_id: str, event_type: str, stage: str | None = None, message: str | None = None, payload: dict | None = None) -> None:
    with session_scope() as db:
        db.add(WorkflowEvent(workflow_id=workflow_id, event_type=event_type, stage=stage, message=message, payload=payload or {}))


def set_workflow(workflow_id: str, **fields) -> None:
    with session_scope() as db:
        wf = db.get(WorkflowExecution, workflow_id)
        if wf is None:
            return
        for k, v in fields.items():
            setattr(wf, k, v)
        if fields.get("status") in ("completed", "rejected"):
            wf.completed_at = utcnow()


def audit(entity_type: str, entity_id: str, action: str, actor: str, details: dict | None = None, workflow_id: str | None = None, db=None) -> None:
    ev = AuditEvent(entity_type=entity_type, entity_id=entity_id, action=action, actor=actor, details=details or {}, workflow_id=workflow_id)
    if db is not None:
        db.add(ev)
        return
    with session_scope() as s:
        s.add(ev)
