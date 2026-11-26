"""LangGraph StateGraph definition: nodes, conditional edges, checkpoints."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents.blueprint import blueprint_matching
from app.agents.compliance import compliance_validation
from app.agents.configuration import candidate_configuration
from app.agents.extraction import requirement_extraction
from app.agents.intake import rfp_intake
from app.agents.pricing import pricing, quote_generation
from app.agents.proposal import proposal_generation
from app.config import get_settings
from app.graph import human
from app.graph.state import WorkflowState

# Ordered stage list used by the UI and status endpoint
STAGES = [
    ("rfp_intake", "RFP Intake", "agent"),
    ("requirement_extraction", "Requirement Extraction", "agent"),
    ("requirements_review", "Requirements Review", "human"),
    ("blueprint_matching", "Blueprint Matching", "agent"),
    ("candidate_configuration", "Candidate Configuration", "agent"),
    ("configuration_selection", "Configuration Selection", "human"),
    ("compliance_validation", "Compliance Validation", "agent"),
    ("compliance_review", "Compliance Review", "human"),
    ("pricing", "Pricing", "agent"),
    ("quote_generation", "Quote Generation", "agent"),
    ("commercial_approval", "Commercial Approval", "human"),
    ("proposal_generation", "Proposal Generation", "agent"),
    ("proposal_release", "Proposal Release", "human"),
]


def route_after_requirements(state: WorkflowState) -> str:
    return "requirement_extraction" if state.get("last_decision") == "re_extract" else "blueprint_matching"


def route_after_compliance(state: WorkflowState) -> str:
    status = state.get("compliance_status")
    if status == "FAIL":
        if int(state.get("revision_count", 0)) < get_settings().max_auto_revisions:
            return "candidate_configuration"
        return "compliance_review"
    if status == "REVIEW":
        return "compliance_review"
    return "pricing"


def route_after_compliance_review(state: WorkflowState) -> str:
    d = state.get("last_decision")
    if d == "revise":
        return "candidate_configuration"
    if d == "reject":
        return END
    return "pricing"


def route_after_commercial(state: WorkflowState) -> str:
    d = state.get("last_decision")
    if d == "request_changes":
        return "pricing"
    if d == "reject":
        return END
    return "proposal_generation"


def route_after_release(state: WorkflowState) -> str:
    return "proposal_generation" if state.get("last_decision") == "regenerate" else END


def build_graph(checkpointer=None):
    g = StateGraph(WorkflowState)
    g.add_node("rfp_intake", rfp_intake)
    g.add_node("requirement_extraction", requirement_extraction)
    g.add_node("requirements_review", human.requirements_review)
    g.add_node("blueprint_matching", blueprint_matching)
    g.add_node("candidate_configuration", candidate_configuration)
    g.add_node("configuration_selection", human.configuration_selection)
    g.add_node("compliance_validation", compliance_validation)
    g.add_node("compliance_review", human.compliance_review)
    g.add_node("pricing", pricing)
    g.add_node("quote_generation", quote_generation)
    g.add_node("commercial_approval", human.commercial_approval)
    g.add_node("proposal_generation", proposal_generation)
    g.add_node("proposal_release", human.proposal_release)

    g.add_edge(START, "rfp_intake")
    g.add_edge("rfp_intake", "requirement_extraction")
    g.add_edge("requirement_extraction", "requirements_review")
    g.add_conditional_edges("requirements_review", route_after_requirements, ["requirement_extraction", "blueprint_matching"])
    g.add_edge("blueprint_matching", "candidate_configuration")
    g.add_edge("candidate_configuration", "configuration_selection")
    g.add_edge("configuration_selection", "compliance_validation")
    g.add_conditional_edges("compliance_validation", route_after_compliance, ["candidate_configuration", "compliance_review", "pricing"])
    g.add_conditional_edges("compliance_review", route_after_compliance_review, ["candidate_configuration", "pricing", END])
    g.add_edge("pricing", "quote_generation")
    g.add_edge("quote_generation", "commercial_approval")
    g.add_conditional_edges("commercial_approval", route_after_commercial, ["pricing", "proposal_generation", END])
    g.add_edge("proposal_generation", "proposal_release")
    g.add_conditional_edges("proposal_release", route_after_release, ["proposal_generation", END])
    return g.compile(checkpointer=checkpointer)
