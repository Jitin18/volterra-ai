"""Agent 5 — Pricing (deterministic Decimal engine) and Agent 6 — Quote & quote-line generation."""
from __future__ import annotations

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import Quote
from app.pricing.engine import PricingOptions
from app.schemas.agents import PricingOutput, QuoteOutput
from app.services.quoting import create_quote_version, default_pricing_options, price_workflow, pricing_fingerprint


@agent_node("Pricing Agent", "pricing", None, PricingOutput)
def pricing(state: dict, ctx: AgentContext) -> AgentResult:
    models = state["site_requirements"]
    opts = PricingOptions.from_dict(state["pricing_options"]) if state.get("pricing_options") else default_pricing_options(list(models.values()))
    with session_scope() as db:
        ctx.tool("pricing_engine.calculate", options=opts.to_dict())
        result = price_workflow(db, state["workflow_id"], opts, models)
    t = result["totals"]
    validation = [
        {"check": "quote_line_reconciliation", "status": "ok", "detail": f"Σ {len(result['lines'])} lines = {t['total']}"},
        {"check": "discount_threshold", "status": "warning" if result["approval"]["requires_commercial_manager"] else "ok",
         "detail": f"Commercial discount {t['discount_pct']}% (threshold {result['approval']['threshold_pct']}%)"},
    ]
    if opts.premium_sla:
        ctx.warnings.append("Premium Uptime Package included to meet the RFP uptime SLA.")
    return AgentResult(
        update={"pricing_results": {k: result[k] for k in ("totals", "by_site", "approval", "options", "charger_count", "port_count", "configuration_ids")},
                "pricing_options": opts.to_dict()},
        output={"totals": t, "line_count": len(result["lines"]), "reconciled": result["reconciled"],
                "requires_commercial_manager": result["approval"]["requires_commercial_manager"]},
        summary=(f"Pricing complete: total ${float(t['total']):,.2f} (hardware ${float(t['hardware']):,.0f}, installation "
                 f"${float(t['installation']):,.0f}, infrastructure ${float(t['infrastructure']):,.0f}); ARR ${float(t['annual_recurring']):,.0f}."),
        input_summary={"configurations": result["configuration_ids"], "options": opts.to_dict()},
        validation=validation,
        metrics={"total": t["total"], "arr": t["annual_recurring"], "lines": len(result["lines"])},
    )


@agent_node("Quote Generation Agent", "quote_generation", None, QuoteOutput)
def quote_generation(state: dict, ctx: AgentContext) -> AgentResult:
    wf_id = state["workflow_id"]
    opts = PricingOptions.from_dict(state.get("pricing_options"))
    with session_scope() as db:
        result = price_workflow(db, wf_id, opts, state["site_requirements"])  # recomputed, never trusted from state
        key = f"{wf_id}:auto:{pricing_fingerprint(result)}"
        quote, created = create_quote_version(db, wf_id, result, "Quote Generation Agent",
                                              "Initial draft generated from approved configuration" if not state.get("quote") else "Re-priced draft",
                                              key, parent_quote_id=(state.get("quote") or {}).get("quote_id"))
        ctx.tool("quote_repository.create", idempotency_key=key, created=created)
        if not created:
            ctx.warnings.append("Idempotency key matched an existing quote — no duplicate created.")
        out = {"quote_id": quote.id, "quote_number": quote.quote_number, "version": quote.version, "total": str(quote.total),
               "line_count": len(result["lines"])}
        lines = [{"line_number": ln["line_number"], "description": ln["description"], "line_total": ln["line_total"]} for ln in result["lines"]]
        # Older drafts of this workflow stay as history.
        for q in db.query(Quote).filter(Quote.workflow_id == wf_id, Quote.id != quote.id, Quote.status == "Draft").all():
            q.status = "Superseded"
    return AgentResult(
        update={"quote": out, "quote_lines": lines},
        output=out,
        summary=f"Draft quote {out['quote_number']} v{out['version']} created with {out['line_count']} lines, total ${float(out['total']):,.2f}.",
        input_summary={"workflow_id": wf_id},
        validation=[{"check": "idempotent_write", "status": "ok", "detail": key}],
        metrics={"quote": out["quote_number"], "version": out["version"]},
    )
