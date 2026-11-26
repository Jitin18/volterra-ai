"""Agent 7 — Proposal generation from approved data only."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select

from app.config import get_settings
from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import Proposal, WorkflowExecution
from app.schemas.agents import ProposalOutput
from app.services.proposal_builder import SECTIONS, build_content
from app.services.proposal_pdf import render_proposal_pdf


def proposal_path(workflow_id: str, version: int, final: bool) -> Path:
    return Path(get_settings().storage_dir) / "proposals" / f"{workflow_id}_v{version}{'_final' if final else '_draft'}.pdf"


@agent_node("Proposal Generation Agent", "proposal_generation", None, ProposalOutput)
def proposal_generation(state: dict, ctx: AgentContext) -> AgentResult:
    wf_id = state["workflow_id"]
    with session_scope() as db:
        wf = db.get(WorkflowExecution, wf_id)
        ctx.tool("proposal_builder.build_content", source="approved quote + selected configurations + compliance round")
        content = build_content(db, wf_id, state["site_requirements"], ctx.llm)
        version = (db.scalar(select(func.max(Proposal.version)).where(Proposal.workflow_id == wf_id)) or 0) + 1
        path = proposal_path(wf_id, version, final=False)
        render_proposal_pdf(content, path, draft=True)
        ctx.tool("proposal_pdf.render", pages="multi", draft=True)
        prop = Proposal(workflow_id=wf_id, opportunity_id=wf.opportunity_id, quote_id=content["commercial"]["quote_id"], version=version,
                        status="Draft", file_path=str(path), content=content, consistency_check=content["consistency"],
                        generated_by=content["executive_summary"]["source"])
        db.add(prop)
        db.flush()
        out = {"proposal_id": prop.id, "version": version, "status": "Draft", "sections": [t for _, t in SECTIONS],
               "consistency_passed": content["consistency"]["passed"]}
    failed = [c for c in content["consistency"]["checks"] if not c["passed"]]
    for c in failed:
        ctx.warnings.append(f"Consistency check failed: {c['check']} — {c['detail']}")
    return AgentResult(
        update={"proposal": out},
        output=out,
        summary=f"Draft proposal v{out['version']} generated ({len(SECTIONS)} sections); consistency checks "
                f"{'passed' if out['consistency_passed'] else f'FAILED ({len(failed)})'}.",
        input_summary={"quote_id": content["commercial"]["quote_id"]},
        validation=[{"check": c["check"], "status": "ok" if c["passed"] else "failed", "detail": c["detail"]} for c in content["consistency"]["checks"]],
        metrics={"version": out["version"], "consistency": out["consistency_passed"]},
    )
