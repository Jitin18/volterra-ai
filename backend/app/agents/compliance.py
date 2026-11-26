"""Agent 4 — Deterministic compliance & technical validation of the selected configurations."""
from __future__ import annotations

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import ComplianceResult, Configuration
from app.rules.engine import FAIL, REVIEW, evaluate, overall_status, summarize
from app.schemas.agents import ComplianceOutput
from app.services.catalog import products_map
from app.services.quoting import config_option_dict
from app.services.site_model import SiteModel

# Failures of these rules are attributable to the product itself → exclude it in the revision round.
PRODUCT_LEVEL_RULES = {"CR-001", "CR-002", "CR-005", "CR-006", "CR-007", "CR-008", "CR-009", "CR-010", "CR-011", "CR-012", "CR-013", "CR-015", "CR-016"}


@agent_node("Compliance Validation Agent", "compliance_validation", None, ComplianceOutput)
def compliance_validation(state: dict, ctx: AgentContext) -> AgentResult:
    wf_id = state["workflow_id"]
    rnd = int(state.get("compliance_round", 0)) + 1
    selections = state.get("selected_configurations") or {}
    if not selections:
        raise ValueError("No configurations selected")
    per_site, revision_sites = [], {}
    all_outcomes = []
    with session_scope() as db:
        products = products_map(db)
        for site_id, cfg_id in selections.items():
            cfg = db.get(Configuration, cfg_id)
            model = SiteModel.from_dict(state["site_requirements"][site_id])
            outcomes = [o.to_dict() for o in evaluate(model, config_option_dict(cfg), products[cfg.primary_product_id])]
            ctx.tool("rule_engine.evaluate", site=model.name, configuration=cfg_id, rules=len(outcomes))
            for o in outcomes:
                db.add(ComplianceResult(
                    workflow_id=wf_id, configuration_id=cfg_id, site_id=site_id, rule_id=o["rule_id"], evaluation_round=rnd,
                    requirement=o["requirement"], observed=o["observed"], expected=o["expected"], status=o["status"],
                    explanation=o["explanation"], evidence=o["evidence"], severity=o["severity"], mandatory=o["mandatory"],
                    recommended_action=o["recommended_action"],
                ))
            s = summarize(outcomes)
            per_site.append({"site_id": site_id, "site_name": model.name, "configuration_id": cfg_id, "status": s["status"],
                             "passed": s["passed"], "failed": s["failed"], "review": s["review"], "compliance_pct": s["compliance_pct"],
                             "critical_issues": s["critical_issues"]})
            all_outcomes.extend(outcomes)
            fails = [o for o in outcomes if o["status"] == FAIL and o["mandatory"]]
            if fails:
                excl = sorted({cfg.primary_product_id} if any(o["rule_id"] in PRODUCT_LEVEL_RULES for o in fails) else set())
                revision_sites[site_id] = {"exclude": excl, "reasons": [f"{o['rule_id']} {o['name']}: {o['explanation']}" for o in fails]}
    status = overall_status(all_outcomes)
    n_fail = sum(1 for o in all_outcomes if o["status"] == FAIL and o["mandatory"])
    n_review = sum(1 for o in all_outcomes if o["status"] == REVIEW and o["mandatory"])
    update = {"compliance_status": status, "compliance_round": rnd,
              "compliance_results": {"round": rnd, "status": status, "sites": per_site}}
    if status == FAIL:
        # carry previous exclusions forward so a revision never re-proposes a failed product
        prev = (state.get("revision_context") or {}).get("history", {})
        for sid, v in revision_sites.items():
            v["exclude"] = sorted(set(v["exclude"]) | set(prev.get(sid, [])))
        update["revision_context"] = {"sites": revision_sites, "history": {sid: v["exclude"] for sid, v in revision_sites.items()}}
    return AgentResult(
        update=update,
        output={"round": rnd, "status": status, "sites": per_site},
        summary=f"Compliance round {rnd}: {status}. {n_fail} mandatory failures, {n_review} items need review across {len(per_site)} site(s).",
        input_summary={"selections": selections},
        validation=[{"check": "rules_executed", "status": "ok", "detail": f"{len(all_outcomes)} rule evaluations"}],
        metrics={"status": status, "failed": n_fail, "review": n_review, "round": rnd},
    )
