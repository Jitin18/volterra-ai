"""Agent 1a — RFP intake: document text extraction with page provenance."""
from __future__ import annotations

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import RFP
from app.schemas.agents import IntakeInput, IntakeOutput
from app.services.document_parser import parse_document


@agent_node("RFP Intake Agent", "rfp_intake", IntakeInput, IntakeOutput)
def rfp_intake(state: dict, ctx: AgentContext) -> AgentResult:
    with session_scope() as db:
        rfp = db.get(RFP, state["rfp_id"])
        if rfp is None:
            raise ValueError(f"RFP {state['rfp_id']} not found")
        ctx.tool("document_parser.parse", file_type=rfp.file_type, filename=rfp.filename)
        doc = parse_document(rfp.file_path, rfp.filename)
        rfp.raw_text = doc.full_text
        rfp.pages = doc.pages
        rfp.page_count = doc.page_count
        rfp.status = "Parsed"
        summary = doc.summary()
        inp = {"rfp_id": rfp.id, "filename": rfp.filename, "file_type": rfp.file_type}
    if summary["char_count"] < 500:
        ctx.warnings.append("Very little text extracted; document may be scanned or incomplete.")
    return AgentResult(
        update={"parsed_document": summary, "uploaded_document": inp},
        output=summary,
        summary=f"Parsed {summary['filename']}: {summary['page_count']} pages, {summary['char_count']:,} characters.",
        input_summary=inp,
        validation=[{"check": "text_extracted", "status": "ok"}],
        metrics={"pages": summary["page_count"]},
    )
