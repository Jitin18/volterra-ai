"""RFP registration and workflow creation (idempotent)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DATA_DIR, get_settings
from app.models import RFP, Opportunity, WorkflowExecution
from app.services.seed import sample_pdf_path


def samples() -> list[dict]:
    return json.loads((DATA_DIR / "rfps" / "samples.json").read_text())["samples"]


def uploads_dir() -> Path:
    p = Path(get_settings().storage_dir) / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def register_rfp(db: Session, opportunity_id: str, src: Path, filename: str, title: str, sample_key: str | None = None) -> RFP:
    opp = db.get(Opportunity, opportunity_id)
    if opp is None:
        raise ValueError(f"Opportunity {opportunity_id} not found")
    version = (db.scalar(select(func.max(RFP.version)).where(RFP.opportunity_id == opportunity_id)) or 0) + 1
    rfp = RFP(opportunity_id=opportunity_id, version=version, title=title, filename=filename, file_path="", file_type=Path(filename).suffix.lower().lstrip("."),
              sample_key=sample_key, status="Uploaded")
    db.add(rfp)
    db.flush()
    dest = uploads_dir() / f"{rfp.id}_{Path(filename).name}"
    shutil.copyfile(src, dest)
    rfp.file_path = str(dest)
    return rfp


def load_sample(db: Session, key: str) -> RFP:
    meta = next((s for s in samples() if s["key"] == key), None)
    if meta is None:
        raise ValueError(f"Unknown sample '{key}'")
    return register_rfp(db, meta["opportunity_id"], sample_pdf_path(key), f"{key}_rfp.pdf", meta["title"], key)


def create_workflow(db: Session, rfp_id: str, idempotency_key: str | None = None) -> tuple[WorkflowExecution, bool]:
    if idempotency_key:
        existing = db.scalar(select(WorkflowExecution).where(WorkflowExecution.idempotency_key == idempotency_key))
        if existing:
            return existing, False
    rfp = db.get(RFP, rfp_id)
    if rfp is None:
        raise ValueError(f"RFP {rfp_id} not found")
    wf = WorkflowExecution(rfp_id=rfp.id, opportunity_id=rfp.opportunity_id, idempotency_key=idempotency_key, status="created",
                           current_stage="rfp_intake", llm_mode=get_settings().effective_llm_mode)
    db.add(wf)
    db.flush()
    return wf, True


def initial_state(wf: WorkflowExecution) -> dict:
    return {"workflow_id": wf.id, "rfp_id": wf.rfp_id, "opportunity_id": wf.opportunity_id, "llm_mode": wf.llm_mode,
            "revision_count": 0, "compliance_round": 0, "approval_status": {}}
