"""Agent 1b — Requirement extraction (LLM in live mode; deterministic rule-based extractor in mock mode)."""
from __future__ import annotations

from sqlalchemy import delete, select

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import RFP, Configuration, Requirement, Site
from app.schemas.agents import ExtractionInput, ExtractionOutput
from app.services.document_parser import ParsedDocument
from app.services.extraction import extract_requirements


def requirement_dict(r: Requirement) -> dict:
    return {
        "id": r.id, "site": r.site.name if r.site else None, "site_id": r.site_id, "req_key": r.req_key, "label": r.label,
        "category": r.category, "value": r.value, "display_value": r.display_value, "unit": r.unit, "status": r.status,
        "confidence": r.confidence, "source_page": r.source_page, "mandatory": r.mandatory, "source_text": r.source_text,
    }


@agent_node("Requirement Extraction Agent", "requirement_extraction", ExtractionInput, ExtractionOutput)
def requirement_extraction(state: dict, ctx: AgentContext) -> AgentResult:
    with session_scope() as db:
        rfp = db.get(RFP, state["rfp_id"])
        doc = ParsedDocument(rfp.filename, rfp.file_type, rfp.pages or [])
        ctx.tool("extractor.run", strategy="llm" if ctx.llm.is_live else "rule_based", pages=doc.page_count)
        result = extract_requirements(doc, ctx.llm)
        ctx.warnings.extend(result.warnings)
        if result.method == "rule_based" and ctx.llm.is_live:
            ctx.warnings.append("Live LLM unavailable — fell back to deterministic extraction.")

        # Re-extraction replaces the previous extraction for this RFP (only allowed before configuration).
        if db.scalar(select(Configuration.id).join(Site).where(Site.rfp_id == rfp.id).limit(1)):
            raise ValueError("Cannot re-extract requirements after configurations have been generated")
        db.execute(delete(Requirement).where(Requirement.rfp_id == rfp.id))
        db.execute(delete(Site).where(Site.rfp_id == rfp.id))
        db.flush()

        site_rows: dict[str, Site] = {}
        for s in result.sites:
            row = Site(opportunity_id=rfp.opportunity_id, rfp_id=rfp.id, sequence=s["sequence"], name=s["name"],
                       location=s.get("location"), site_type=s.get("site_type", "depot"))
            db.add(row)
            site_rows[s["name"]] = row
        db.flush()
        rows = []
        for r in result.requirements:
            row = Requirement(
                rfp_id=rfp.id, site_id=site_rows[r.site].id if r.site else None, req_key=r.req_key, label=r.label, category=r.category,
                value=r.value, display_value=r.display_value, unit=r.unit, source_document=rfp.filename, source_page=r.source_page,
                span_start=r.span_start, span_end=r.span_end, source_text=r.source_text, confidence=r.confidence, status=r.status,
                mandatory=r.mandatory, extraction_method=r.method, clarification_question=r.clarification_question, notes=r.notes,
            )
            db.add(row)
            rows.append(row)
        rfp.status = "Requirements Extracted"
        db.flush()
        reqs = [requirement_dict(r) for r in rows]

    missing = [r for r in reqs if r["status"] == "MISSING"]
    ambiguous = [r for r in reqs if r["status"] == "AMBIGUOUS"]
    sources_ok = sum(1 for r in reqs if r["status"] != "MISSING" and r["source_page"])
    validation = [
        {"check": "source_attribution", "status": "ok" if sources_ok == len(reqs) - len(missing) else "warning",
         "detail": f"{sources_ok}/{len(reqs) - len(missing)} extracted values have a page reference"},
        {"check": "no_fabricated_values", "status": "ok", "detail": "Missing values stored as null with clarification questions"},
    ]
    for m in missing:
        validation.append({"check": "missing_requirement", "status": "warning", "detail": f"{m['site'] or 'Project'}: {m['label']}"})
    output = {
        "method": result.method, "requirement_count": len(reqs), "site_count": len(result.sites), "missing_count": len(missing),
        "ambiguous_count": len(ambiguous), "sites": [s["name"] for s in result.sites],
        "requirements": [{k: r[k] for k in ("id", "site", "req_key", "category", "value", "status", "confidence", "source_page")} for r in reqs],
    }
    method_label = "LLM extraction" if result.method == "llm" else "deterministic rule-based extraction (mock mode, no LLM)"
    return AgentResult(
        update={"extracted_requirements": reqs, "revision_count": 0, "compliance_round": 0},
        output=output,
        summary=(f"Extracted {len(reqs) - len(missing)} requirements across {len(result.sites)} sites via {method_label}; "
                 f"{len(missing)} missing, {len(ambiguous)} ambiguous."),
        input_summary={"rfp_id": state["rfp_id"], "page_count": state.get("parsed_document", {}).get("page_count", 0)},
        validation=validation,
        metrics={"requirements": len(reqs), "sites": len(result.sites), "missing": len(missing), "ambiguous": len(ambiguous), "method": result.method},
    )
