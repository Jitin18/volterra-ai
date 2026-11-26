"""Evaluation results API."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.evaluation.runner import run_all
from app.models import EvaluationResult

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])


def _rows(db: Session, run_id: str) -> list[dict]:
    return [{"suite": r.suite, "metric": r.metric, "value": r.value, "passed": r.passed, "details": r.details, "created_at": r.created_at.isoformat()}
            for r in db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id).order_by(EvaluationResult.id)).all()]


@router.get("/results")
def latest(db: Session = Depends(get_db)) -> dict:
    run_id = db.scalar(select(EvaluationResult.run_id).order_by(EvaluationResult.id.desc()).limit(1))
    if not run_id:
        return {"run_id": None, "results": []}
    runs = []
    for rid in dict.fromkeys(db.scalars(select(EvaluationResult.run_id).order_by(EvaluationResult.id.desc())).all()):
        rows = db.scalars(select(EvaluationResult).where(EvaluationResult.run_id == rid)).all()
        runs.append({"run_id": rid, "passed": sum(1 for r in rows if r.passed), "total": len(rows), "at": rows[0].created_at.isoformat()})
        if len(runs) >= 10:
            break
    return {"run_id": run_id, "results": _rows(db, run_id), "history": runs}


@router.post("/run")
def run() -> dict:
    return run_all()
