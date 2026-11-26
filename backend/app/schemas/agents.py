"""Pydantic contracts for each agent's structured input and output.

Every agent node validates its output against these models before the state update is committed
(see ``graph.tracing.agent_node``). Validation failures fail the node and are traced.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class IntakeInput(BaseModel):
    rfp_id: str
    filename: str
    file_type: Literal["pdf", "docx", "txt"]


class IntakeOutput(BaseModel):
    filename: str
    file_type: str
    page_count: int = Field(ge=1)
    char_count: int = Field(ge=1)


class ExtractionInput(BaseModel):
    rfp_id: str
    page_count: int


class RequirementOut(BaseModel):
    id: str
    site: str | None
    req_key: str
    category: Literal["Business", "Technical", "Site", "Commercial", "Compliance"]
    value: object | None
    status: Literal["EXTRACTED", "AMBIGUOUS", "MISSING", "EDITED", "CONFIRMED"]
    confidence: float = Field(ge=0, le=1)
    source_page: int | None


class ExtractionOutput(BaseModel):
    method: Literal["rule_based", "llm"]
    requirement_count: int
    site_count: int = Field(ge=0)
    missing_count: int
    ambiguous_count: int
    sites: list[str]
    requirements: list[RequirementOut]


class SiteAssessment(BaseModel):
    site_id: str
    site_name: str
    site_type: Literal["depot", "public"]
    blueprint_id: str | None
    match_confidence: float = Field(ge=0, le=1)
    compatibility_score: int = Field(ge=0, le=100)
    grid_capacity_kw: float | None
    grid_capacity_source: str
    avg_demand_kw: float
    peak_demand_estimate_kw: float
    capacity_utilization_pct: float | None
    parking_bays: int | None
    required_connectors: int
    energy_demand_kwh: float
    feasible_categories: list[str]
    warnings: list[str]
    missing_information: list[str]
    next_steps: list[str]
    assumptions: list[str]


class BlueprintOutput(BaseModel):
    matches: list[SiteAssessment]


class ConfigOptionOut(BaseModel):
    id: str
    site_id: str
    option_key: Literal["cost_optimized", "balanced", "performance"]
    product_id: str
    num_chargers: int = Field(ge=1)
    num_connectors: int = Field(ge=1)
    total_power_kw: float
    grid_utilization_pct: float
    feasibility_status: Literal["FEASIBLE", "PROVISIONAL", "INFEASIBLE"]
    hardware_cost: str
    installation_cost: str
    is_recommended: bool


class ConfigurationOutput(BaseModel):
    revision: int
    sites: dict[str, list[ConfigOptionOut]]


class SiteCompliance(BaseModel):
    site_id: str
    site_name: str
    configuration_id: str
    status: Literal["PASS", "FAIL", "REVIEW"]
    passed: int
    failed: int
    review: int
    compliance_pct: float
    critical_issues: int


class ComplianceOutput(BaseModel):
    round: int
    status: Literal["PASS", "FAIL", "REVIEW"]
    sites: list[SiteCompliance]


class PricingOutput(BaseModel):
    totals: dict[str, str]
    line_count: int = Field(ge=1)
    reconciled: Literal[True]
    requires_commercial_manager: bool


class QuoteOutput(BaseModel):
    quote_id: str
    quote_number: str
    version: int
    total: str
    line_count: int


class ProposalOutput(BaseModel):
    proposal_id: str
    version: int
    status: str
    sections: list[str]
    consistency_passed: bool
