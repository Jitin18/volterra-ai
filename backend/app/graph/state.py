"""Shared LangGraph state."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class WorkflowState(TypedDict, total=False):
    workflow_id: str
    opportunity_id: str
    rfp_id: str
    llm_mode: str
    uploaded_document: dict[str, Any]
    parsed_document: dict[str, Any]
    extracted_requirements: list[dict[str, Any]]
    site_requirements: dict[str, dict[str, Any]]  # site_id -> SiteModel dict
    blueprint_matches: list[dict[str, Any]]
    candidate_configurations: dict[str, list[dict[str, Any]]]  # site_id -> options
    selected_configurations: dict[str, str]  # site_id -> configuration_id
    compliance_results: dict[str, Any]
    compliance_status: str
    pricing_options: dict[str, Any]
    pricing_results: dict[str, Any]
    quote: dict[str, Any]
    quote_lines: list[dict[str, Any]]
    approval_status: dict[str, str]
    proposal: dict[str, Any]
    execution_history: Annotated[list[dict[str, Any]], operator.add]
    validation_errors: list[str]
    current_stage: str
    revision_count: int
    revision_context: dict[str, Any]
    compliance_round: int
    last_decision: str
    final_status: str
