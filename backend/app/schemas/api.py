"""Request/response schemas for the REST API (OpenAPI at /docs)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountOut(ORM):
    id: str
    name: str
    industry: str
    region: str
    hq_city: str | None
    employees: int | None
    annual_revenue_usd: Decimal | None
    customer_discount_pct: Decimal
    description: str | None
    is_synthetic: bool


class OpportunityOut(ORM):
    id: str
    account_id: str
    name: str
    stage: str
    value_usd: Decimal | None
    currency: str
    close_date: date | None
    owner: str | None
    sample_key: str | None
    is_synthetic_history: bool
    account_name: str | None = None


class ProductOut(ORM):
    id: str
    name: str
    category: str
    product_type: str
    rated_power_kw: float | None
    connectors: int | None
    connector_types: list[str]
    max_sessions: int | None
    power_sharing: bool
    per_connector_max_kw: float | None
    supported_voltages_v: list[int]
    phase: str | None
    electrical_load_kva: float | None
    efficiency: float | None
    standards: list[str]
    network: list[str]
    ocpp: list[str]
    warranty_years: int | None
    max_warranty_extension_years: int | None
    unit_price: Decimal | None
    install_cost: Decimal | None
    annual_maintenance: Decimal | None
    lead_time_weeks: int | None
    temp_min_c: float | None
    temp_max_c: float | None
    availability: str
    certifications: list[str]
    footprint_m2: float | None
    payment_terminal_support: bool
    load_management_support: bool
    notes: str | None
    is_synthetic: bool


class BlueprintOut(ORM):
    id: str
    site_name: str
    city: str
    state: str
    grid_capacity_kw: float | None
    grid_capacity_verified: bool
    grid_capacity_source: str | None
    transformer_kva: float | None
    supported_voltage_v: int | None
    parking_bays: int
    max_charger_footprint_m2: float
    distance_to_panel_ft: float
    existing_infrastructure: list[str]
    network_availability: list[str]
    installation_constraints: list[str]
    environmental: dict
    permitting_assumptions: list[str]
    labor_cost_factor: Decimal
    transformer_upgrade_required: bool
    layout: dict
    is_synthetic: bool


class RFPOut(ORM):
    id: str
    opportunity_id: str
    version: int
    title: str
    filename: str
    file_type: str
    sample_key: str | None
    status: str
    page_count: int | None
    uploaded_at: datetime


class RFPDocumentOut(BaseModel):
    rfp_id: str
    filename: str
    page_count: int
    pages: list[dict]


class SampleOut(BaseModel):
    key: str
    title: str
    account_id: str
    opportunity_id: str
    customer: str
    industry: str
    project_type: str
    site_count: int
    fleet_size: int | None
    complexity: str
    highlights: list[str]


class RequirementOut(ORM):
    id: str
    rfp_id: str
    site_id: str | None
    req_key: str
    label: str
    category: str
    value: Any = None
    display_value: str | None
    unit: str | None
    source_document: str | None
    source_page: int | None
    span_start: int | None
    span_end: int | None
    source_text: str | None
    confidence: float
    status: str
    mandatory: bool
    extraction_method: str
    clarification_question: str | None
    notes: str | None
    edited_by: str | None


class RequirementPatch(BaseModel):
    value: Any = Field(..., description="New value (number, string, list or boolean as appropriate)")
    display_value: str | None = None
    edited_by: str = "Demo User"
    notes: str | None = None


class WorkflowCreate(BaseModel):
    rfp_id: str
    idempotency_key: str | None = Field(None, max_length=120)


class StageOut(BaseModel):
    key: str
    label: str
    kind: Literal["agent", "human"]
    status: Literal["pending", "running", "completed", "needs_review", "failed", "skipped"]
    summary: str | None = None
    duration_ms: int | None = None
    runs: int = 0


class WorkflowOut(ORM):
    id: str
    rfp_id: str
    opportunity_id: str
    status: str
    current_stage: str | None
    pending_checkpoint: str | None
    llm_mode: str
    revision_count: int
    error: str | None
    started_at: datetime
    completed_at: datetime | None


class WorkflowDetail(WorkflowOut):
    stages: list[StageOut] = []
    pending: dict | None = None
    account_name: str | None = None
    opportunity_name: str | None = None
    rfp_title: str | None = None
    is_running: bool = False


class ResumeRequest(BaseModel):
    checkpoint: Literal["requirements_review", "configuration_selection", "compliance_review", "commercial_approval", "proposal_release"]
    decision: str = "approve"
    approver: str = "Demo User"
    approver_role: Literal["sales_engineer", "engineering_lead", "sales_manager", "commercial_manager", "director"] = "sales_engineer"
    comments: str | None = None
    selections: dict[str, str] | None = None
    strategy: Literal["cost_optimized", "balanced", "performance"] | None = None
    acknowledge_review_items: bool = False
    exclude_current: bool = False
    exclude_products: list[str] = []
    quote_id: str | None = None
    pricing_options: dict | None = None


class PricingOptionsIn(BaseModel):
    additional_discount_pct: Decimal = Field(Decimal("0"), ge=0, le=100)
    premium_sla: bool = False
    extended_warranty: bool = True
    optional_items: dict[str, int] = {}


class QuoteRevisionRequest(PricingOptionsIn):
    change_summary: str = "Revision"
    created_by: str = "Demo User"


class QuoteLineOut(ORM):
    id: int
    line_number: int
    site_id: str | None
    product_id: str | None
    category: str
    description: str
    quantity: Decimal
    unit_price: Decimal
    discount_pct: Decimal
    line_total: Decimal
    recurring: bool
    optional: bool


class QuoteOut(ORM):
    id: str
    quote_number: str
    opportunity_id: str
    account_id: str
    workflow_id: str
    parent_quote_id: str | None
    version: int
    status: str
    approval_status: str
    issue_date: date
    expiration_date: date
    currency: str
    subtotal: Decimal
    discount_pct: Decimal
    discount_amount: Decimal
    total: Decimal
    annual_recurring: Decimal
    pricing_inputs: dict
    pricing_snapshot: dict
    change_summary: str | None
    created_by: str
    created_at: datetime


class QuoteDetail(QuoteOut):
    lines: list[QuoteLineOut] = []


class ApprovalOut(ORM):
    id: str
    workflow_id: str
    approval_type: str
    decision: str
    approver: str
    approver_role: str
    comments: str | None
    payload: dict
    created_at: datetime


class ProposalOut(ORM):
    id: str
    workflow_id: str
    opportunity_id: str
    quote_id: str
    version: int
    status: str
    content: dict
    consistency_check: dict
    generated_by: str
    created_at: datetime
    released_at: datetime | None


class TraceOut(ORM):
    id: str
    workflow_id: str
    agent_name: str
    node_name: str
    status: str
    started_at: datetime
    ended_at: datetime | None
    duration_ms: int | None
    input_schema: str | None
    output_schema: str | None
    input_summary: dict
    output_summary: dict
    tool_calls: list
    validation: list
    errors: list
    warnings: list
    retry_count: int
    token_usage: dict | None
    est_cost_usd: float | None
    llm_mode: str
    summary: str | None


class EventOut(ORM):
    id: int
    workflow_id: str
    event_type: str
    stage: str | None
    message: str | None
    payload: dict
    created_at: datetime


class AuditOut(ORM):
    id: int
    entity_type: str
    entity_id: str
    workflow_id: str | None
    action: str
    actor: str
    details: dict
    created_at: datetime
