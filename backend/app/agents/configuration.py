"""Agent 3 — Candidate configuration generation (constraint engine + optional LLM narrative)."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import select

from app.database.session import session_scope
from app.graph.tracing import AgentContext, AgentResult, agent_node
from app.models import Configuration, ConfigurationItem, Site
from app.schemas.agents import ConfigurationOutput
from app.services.catalog import products_map
from app.services.configuration_engine import generate
from app.services.llm import LLMClient, LLMUnavailable, numbers_grounded
from app.services.site_model import SiteModel

RATIONALE_SYSTEM = (
    "You write concise (max 70 words) rationale for an EV charging configuration for a sales engineer. Use ONLY the facts "
    "given. Do not introduce any number that is not in the facts. Do not claim certification or guarantees. "
    'Return JSON {"rationale": "..."}'
)


def llm_rationale(llm: LLMClient, option: dict, site_name: str) -> tuple[str, str]:
    facts = {k: option[k] for k in ("option_label", "product_name", "num_chargers", "num_connectors", "total_power_kw", "peak_grid_load_kw",
                                    "grid_capacity_kw", "grid_utilization_pct", "requires_load_management", "hardware_cost", "installation_cost")}
    facts["vehicles_served"] = f"{option['simulation']['completed']}/{option['simulation']['vehicles']}"
    facts["advantages"], facts["tradeoffs"], facts["site"] = option["advantages"], option["tradeoffs"], site_name
    facts_s = json.dumps(facts)
    try:
        out = llm.complete_json("configuration_rationale", RATIONALE_SYSTEM, facts_s, max_tokens=2000)
        text = str(out.get("rationale", "")).strip()
        if text and numbers_grounded(text, facts_s + option["rationale"]):
            return text, f"llm:{llm.calls[-1].model}"
    except LLMUnavailable:
        pass
    return option["rationale"], "deterministic_template"


def option_summary(c: Configuration) -> dict:
    return {
        "id": c.id, "site_id": c.site_id, "option_key": c.option_key, "option_label": c.option_label, "product_id": c.primary_product_id,
        "product_name": c.primary_product.name if c.primary_product else c.primary_product_id, "num_chargers": c.num_chargers,
        "num_connectors": c.num_connectors, "total_power_kw": c.total_power_kw, "grid_utilization_pct": c.grid_utilization_pct,
        "feasibility_status": c.feasibility_status, "hardware_cost": str(c.hardware_cost), "installation_cost": str(c.installation_cost),
        "is_recommended": c.is_recommended, "requires_load_management": c.requires_load_management, "revision": c.revision,
    }


@agent_node("Candidate Configuration Agent", "candidate_configuration", None, ConfigurationOutput)
def candidate_configuration(state: dict, ctx: AgentContext) -> AgentResult:
    wf_id = state["workflow_id"]
    rev_ctx = state.get("revision_context") or {}
    revising = bool(rev_ctx.get("sites"))
    revision = int(state.get("revision_count", 0)) + (1 if revising else 0)
    site_models = state["site_requirements"]
    targets = list(rev_ctx["sites"].keys()) if revising else list(site_models.keys())
    out_sites: dict[str, list[dict]] = dict(state.get("candidate_configurations") or {}) if revising else {}
    families: set[str] = set()
    n_options = 0
    with session_scope() as db:
        products = list(products_map(db).values())
        for site_id in targets:
            site = db.get(Site, site_id)
            model = SiteModel.from_dict(site_models[site_id])
            exclude = set((rev_ctx.get("sites") or {}).get(site_id, {}).get("exclude", []))
            ctx.tool("configuration_engine.generate", site=site.name, exclude=sorted(exclude), revision=revision)
            gen = generate(model, products, exclude)
            ctx.tool("charging_sim.simulate", site=site.name, candidates=gen["candidates_evaluated"], feasible=gen["feasible_candidates"])
            families.update(gen["eligible_families"])
            for old in db.scalars(select(Configuration).where(Configuration.workflow_id == wf_id, Configuration.site_id == site_id,
                                                              Configuration.superseded.is_(False))).all():
                old.superseded = True
                old.is_selected = False
            rows = []
            if ctx.llm.is_live and gen["options"]:
                # Independent narrative calls run concurrently; each is number-checked with template fallback.
                with ThreadPoolExecutor(max_workers=len(gen["options"])) as pool:
                    narratives = list(pool.map(lambda o: llm_rationale(ctx.llm, o, site.name), gen["options"]))
            else:
                narratives = [(o["rationale"], "deterministic_template") for o in gen["options"]]
            for o, (rationale, source) in zip(gen["options"], narratives):
                row = Configuration(
                    workflow_id=wf_id, site_id=site_id, option_key=o["option_key"], option_label=o["option_label"], revision=revision,
                    primary_product_id=o["product_id"], num_chargers=o["num_chargers"], num_connectors=o["num_connectors"],
                    total_power_kw=o["total_power_kw"], max_concurrent_sessions=o["max_concurrent_sessions"],
                    energy_demand_kwh=o["energy_demand_kwh"], energy_delivered_kwh=o["energy_delivered_kwh"],
                    peak_grid_load_kw=o["peak_grid_load_kw"], grid_capacity_kw=o["grid_capacity_kw"],
                    grid_utilization_pct=o["grid_utilization_pct"], nameplate_utilization_pct=o["nameplate_utilization_pct"],
                    requires_load_management=o["requires_load_management"], hardware_cost=Decimal(o["hardware_cost"]),
                    installation_cost=Decimal(o["installation_cost"]), annual_maintenance_cost=Decimal(o["annual_maintenance_cost"]),
                    feasibility_status=o["feasibility_status"],
                    metrics={"simulation": o["simulation"], "nameplate_grid_kw": o["nameplate_grid_kw"], "category": o["category"],
                             "excluded_products": gen["excluded_products"], "eligible_products": gen["eligible_products"],
                             "candidates_evaluated": gen["candidates_evaluated"], "feasible_candidates": gen["feasible_candidates"]},
                    assumptions=o["assumptions"], advantages=o["advantages"], tradeoffs=o["tradeoffs"], rationale=rationale,
                    rationale_source=source, is_recommended=o["is_recommended"],
                )
                row.items = [ConfigurationItem(product_id=i["product_id"], quantity=i["quantity"], role=i["role"], notes=i.get("notes")) for i in o["items"]]
                db.add(row)
                rows.append(row)
            db.flush()
            if not rows:
                ctx.warnings.append(f"{site.name}: no technically eligible product/quantity combination found.")
            out_sites[site_id] = [option_summary(r) for r in rows]
            n_options += len(rows)
            if any(r.feasibility_status == "INFEASIBLE" for r in rows):
                ctx.warnings.append(f"{site.name}: no fully feasible configuration — best-effort options shown.")
    validation = [{"check": "three_options", "status": "ok" if len(v) == 3 else "warning", "detail": f"{len(v)} options for site {k}"} for k, v in out_sites.items()]
    verb = f"Revision {revision}: regenerated" if revising else "Generated"
    return AgentResult(
        update={
            "candidate_configurations": out_sites,
            "revision_count": revision,
            "revision_context": {"history": rev_ctx.get("history", {}), "last_revised_sites": targets if revising else []},
            "selected_configurations": {k: v for k, v in (state.get("selected_configurations") or {}).items() if k not in targets},
        },
        output={"revision": revision, "sites": out_sites},
        summary=f"{verb} {n_options} candidate configurations for {len(targets)} site(s) from {len(families)} feasible charger families.",
        input_summary={"sites": targets, "revision": revision, "exclusions": {k: v.get("exclude", []) for k, v in (rev_ctx.get("sites") or {}).items()}},
        validation=validation,
        metrics={"options": n_options, "families": len(families), "revision": revision},
    )
