"""Relational data model.

Account → Opportunity → RFP → Site → Requirement
WorkflowExecution → Configuration → ConfigurationItem → Product
ComplianceRule ← ComplianceResult → Configuration
Quote → QuoteLine ; Approval ; Proposal ; AgentTrace ; WorkflowEvent ; AuditEvent ; EvaluationResult
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base

Money = Numeric(14, 2)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    industry: Mapped[str] = mapped_column(String(120))
    region: Mapped[str] = mapped_column(String(160))
    hq_city: Mapped[str | None] = mapped_column(String(120))
    employees: Mapped[int | None] = mapped_column(Integer)
    annual_revenue_usd: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    customer_discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    description: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    opportunities: Mapped[list[Opportunity]] = relationship(back_populates="account")


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(60))
    value_usd: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    close_date: Mapped[date | None] = mapped_column(Date)
    owner: Mapped[str | None] = mapped_column(String(120))
    sample_key: Mapped[str | None] = mapped_column(String(40))
    is_synthetic_history: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    account: Mapped[Account] = relationship(back_populates="opportunities")
    rfps: Mapped[list[RFP]] = relationship(back_populates="opportunity", order_by="RFP.version")
    sites: Mapped[list[Site]] = relationship(back_populates="opportunity")


class RFP(Base):
    __tablename__ = "rfps"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("RFP"))
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255))
    filename: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(500))
    file_type: Mapped[str] = mapped_column(String(10))
    sample_key: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40), default="Uploaded")
    page_count: Mapped[int | None] = mapped_column(Integer)
    raw_text: Mapped[str | None] = mapped_column(Text)
    pages: Mapped[list | None] = mapped_column(JSON)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    opportunity: Mapped[Opportunity] = relationship(back_populates="rfps")
    requirements: Mapped[list[Requirement]] = relationship(back_populates="rfp", cascade="all, delete-orphan")
    sites: Mapped[list[Site]] = relationship(back_populates="rfp", cascade="all, delete-orphan")


class Blueprint(Base):
    __tablename__ = "blueprints"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    site_name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(10))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    grid_capacity_kw: Mapped[float | None] = mapped_column(Float)
    grid_capacity_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    grid_capacity_source: Mapped[str | None] = mapped_column(String(255))
    existing_load_kw: Mapped[float] = mapped_column(Float, default=0)
    transformer_kva: Mapped[float | None] = mapped_column(Float)
    supported_voltage_v: Mapped[int | None] = mapped_column(Integer)
    phase: Mapped[str | None] = mapped_column(String(20))
    parking_bays: Mapped[int] = mapped_column(Integer)
    max_charger_footprint_m2: Mapped[float] = mapped_column(Float)
    distance_to_panel_ft: Mapped[float] = mapped_column(Float)
    existing_infrastructure: Mapped[list] = mapped_column(JSON, default=list)
    network_availability: Mapped[list] = mapped_column(JSON, default=list)
    installation_constraints: Mapped[list] = mapped_column(JSON, default=list)
    environmental: Mapped[dict] = mapped_column(JSON, default=dict)
    permitting_assumptions: Mapped[list] = mapped_column(JSON, default=list)
    labor_cost_factor: Mapped[Decimal] = mapped_column(Numeric(5, 3), default=Decimal("1"))
    transformer_upgrade_required: Mapped[bool] = mapped_column(Boolean, default=False)
    layout: Mapped[dict] = mapped_column(JSON, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)


class Site(Base):
    __tablename__ = "sites"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("SITE"))
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id"), index=True)
    rfp_id: Mapped[str] = mapped_column(ForeignKey("rfps.id"), index=True)
    blueprint_id: Mapped[str | None] = mapped_column(ForeignKey("blueprints.id"))
    sequence: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    site_type: Mapped[str] = mapped_column(String(20), default="depot")  # depot | public
    match_assessment: Mapped[dict | None] = mapped_column(JSON)

    opportunity: Mapped[Opportunity] = relationship(back_populates="sites")
    rfp: Mapped[RFP] = relationship(back_populates="sites")
    blueprint: Mapped[Blueprint | None] = relationship()
    requirements: Mapped[list[Requirement]] = relationship(back_populates="site")


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("REQ"))
    rfp_id: Mapped[str] = mapped_column(ForeignKey("rfps.id"), index=True)
    site_id: Mapped[str | None] = mapped_column(ForeignKey("sites.id"), index=True)
    req_key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40))  # Business|Technical|Site|Commercial|Compliance
    value: Mapped[object | None] = mapped_column(JSON)
    display_value: Mapped[str | None] = mapped_column(String(500))
    unit: Mapped[str | None] = mapped_column(String(30))
    source_document: Mapped[str | None] = mapped_column(String(255))
    source_page: Mapped[int | None] = mapped_column(Integer)
    span_start: Mapped[int | None] = mapped_column(Integer)
    span_end: Mapped[int | None] = mapped_column(Integer)
    source_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(20))  # EXTRACTED|AMBIGUOUS|MISSING|EDITED|CONFIRMED
    mandatory: Mapped[bool] = mapped_column(Boolean, default=True)
    extraction_method: Mapped[str] = mapped_column(String(40))
    clarification_question: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    edited_by: Mapped[str | None] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    rfp: Mapped[RFP] = relationship(back_populates="requirements")
    site: Mapped[Site | None] = relationship(back_populates="requirements")


class Product(Base):
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(30))
    product_type: Mapped[str] = mapped_column(String(20))  # charger|accessory|software|service
    rated_power_kw: Mapped[float | None] = mapped_column(Float)
    connectors: Mapped[int | None] = mapped_column(Integer)
    connector_types: Mapped[list] = mapped_column(JSON, default=list)
    max_sessions: Mapped[int | None] = mapped_column(Integer)
    power_sharing: Mapped[bool] = mapped_column(Boolean, default=False)
    per_connector_max_kw: Mapped[float | None] = mapped_column(Float)
    supported_voltages_v: Mapped[list] = mapped_column(JSON, default=list)
    phase: Mapped[str | None] = mapped_column(String(20))
    electrical_load_kva: Mapped[float | None] = mapped_column(Float)
    efficiency: Mapped[float | None] = mapped_column(Float)
    standards: Mapped[list] = mapped_column(JSON, default=list)
    network: Mapped[list] = mapped_column(JSON, default=list)
    ocpp: Mapped[list] = mapped_column(JSON, default=list)
    warranty_years: Mapped[int | None] = mapped_column(Integer)
    max_warranty_extension_years: Mapped[int | None] = mapped_column(Integer)
    unit_price: Mapped[Decimal | None] = mapped_column(Money)
    install_cost: Mapped[Decimal | None] = mapped_column(Money)
    annual_maintenance: Mapped[Decimal | None] = mapped_column(Money)
    lead_time_weeks: Mapped[int | None] = mapped_column(Integer)
    temp_min_c: Mapped[float | None] = mapped_column(Float)
    temp_max_c: Mapped[float | None] = mapped_column(Float)
    availability: Mapped[str] = mapped_column(String(30))
    certifications: Mapped[list] = mapped_column(JSON, default=list)
    footprint_m2: Mapped[float | None] = mapped_column(Float)
    payment_terminal_support: Mapped[bool] = mapped_column(Boolean, default=False)
    load_management_support: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("WF"))
    rfp_id: Mapped[str] = mapped_column(ForeignKey("rfps.id"), index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id"), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="created")  # created|running|awaiting_approval|failed|completed
    current_stage: Mapped[str | None] = mapped_column(String(60))
    pending_checkpoint: Mapped[str | None] = mapped_column(String(60))
    llm_mode: Mapped[str] = mapped_column(String(10))
    revision_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)

    rfp: Mapped[RFP] = relationship()
    opportunity: Mapped[Opportunity] = relationship()


class Configuration(Base):
    __tablename__ = "configurations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("CFG"))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    option_key: Mapped[str] = mapped_column(String(30))  # cost_optimized|balanced|performance
    option_label: Mapped[str] = mapped_column(String(60))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    primary_product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    num_chargers: Mapped[int] = mapped_column(Integer)
    num_connectors: Mapped[int] = mapped_column(Integer)
    total_power_kw: Mapped[float] = mapped_column(Float)
    max_concurrent_sessions: Mapped[int] = mapped_column(Integer)
    energy_demand_kwh: Mapped[float] = mapped_column(Float)
    energy_delivered_kwh: Mapped[float] = mapped_column(Float)
    peak_grid_load_kw: Mapped[float] = mapped_column(Float)
    grid_capacity_kw: Mapped[float | None] = mapped_column(Float)
    grid_utilization_pct: Mapped[float] = mapped_column(Float)
    nameplate_utilization_pct: Mapped[float] = mapped_column(Float)
    requires_load_management: Mapped[bool] = mapped_column(Boolean, default=False)
    hardware_cost: Mapped[Decimal] = mapped_column(Money)
    installation_cost: Mapped[Decimal] = mapped_column(Money)
    annual_maintenance_cost: Mapped[Decimal] = mapped_column(Money)
    feasibility_status: Mapped[str] = mapped_column(String(20))  # FEASIBLE|PROVISIONAL|INFEASIBLE
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    assumptions: Mapped[list] = mapped_column(JSON, default=list)
    advantages: Mapped[list] = mapped_column(JSON, default=list)
    tradeoffs: Mapped[list] = mapped_column(JSON, default=list)
    rationale: Mapped[str] = mapped_column(Text)
    rationale_source: Mapped[str] = mapped_column(String(40))
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    site: Mapped[Site] = relationship()
    primary_product: Mapped[Product] = relationship()
    items: Mapped[list[ConfigurationItem]] = relationship(back_populates="configuration", cascade="all, delete-orphan")


class ConfigurationItem(Base):
    __tablename__ = "configuration_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    configuration_id: Mapped[str] = mapped_column(ForeignKey("configurations.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(30))
    notes: Mapped[str | None] = mapped_column(String(255))

    configuration: Mapped[Configuration] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()


class ComplianceRule(Base):
    __tablename__ = "compliance_rules"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40))
    mandatory: Mapped[bool] = mapped_column(Boolean)
    severity: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)


class ComplianceResult(Base):
    __tablename__ = "compliance_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    configuration_id: Mapped[str] = mapped_column(ForeignKey("configurations.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"))
    rule_id: Mapped[str] = mapped_column(ForeignKey("compliance_rules.id"))
    evaluation_round: Mapped[int] = mapped_column(Integer, default=1)
    requirement: Mapped[str] = mapped_column(Text)
    observed: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))  # PASS|FAIL|REVIEW|NOT_APPLICABLE
    explanation: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20))
    mandatory: Mapped[bool] = mapped_column(Boolean)
    recommended_action: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    rule: Mapped[ComplianceRule] = relationship()


class Quote(Base):
    __tablename__ = "quotes"
    __table_args__ = (UniqueConstraint("workflow_id", "version", name="uq_quote_workflow_version"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("QTE"))
    quote_number: Mapped[str] = mapped_column(String(40), index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    parent_quote_id: Mapped[str | None] = mapped_column(ForeignKey("quotes.id"))
    idempotency_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="Draft")  # Draft|Submitted|Approved|Superseded|Rejected
    approval_status: Mapped[str] = mapped_column(String(40), default="Not Submitted")
    issue_date: Mapped[date] = mapped_column(Date)
    expiration_date: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Money)
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    discount_amount: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    annual_recurring: Mapped[Decimal] = mapped_column(Money)
    pricing_inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    pricing_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    lines: Mapped[list[QuoteLine]] = relationship(
        back_populates="quote", cascade="all, delete-orphan", order_by="QuoteLine.line_number"
    )
    opportunity: Mapped[Opportunity] = relationship()
    account: Mapped[Account] = relationship()


class QuoteLine(Base):
    __tablename__ = "quote_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"), index=True)
    line_number: Mapped[int] = mapped_column(Integer)
    site_id: Mapped[str | None] = mapped_column(ForeignKey("sites.id"))
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id"))
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    line_total: Mapped[Decimal] = mapped_column(Money)
    recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    optional: Mapped[bool] = mapped_column(Boolean, default=False)

    quote: Mapped[Quote] = relationship(back_populates="lines")
    site: Mapped[Site | None] = relationship()


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("APR"))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    approval_type: Mapped[str] = mapped_column(String(60))
    decision: Mapped[str] = mapped_column(String(30))
    approver: Mapped[str] = mapped_column(String(120))
    approver_role: Mapped[str] = mapped_column(String(60))
    comments: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Proposal(Base):
    __tablename__ = "proposals"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("PRP"))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    opportunity_id: Mapped[str] = mapped_column(ForeignKey("opportunities.id"))
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="Draft")  # Draft|Released|Rejected
    file_path: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    consistency_check: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    released_at: Mapped[datetime | None] = mapped_column(DateTime)


class AgentTrace(Base):
    __tablename__ = "agent_traces"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("TRC"))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    agent_name: Mapped[str] = mapped_column(String(80))
    node_name: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20))  # completed|failed|interrupted
    started_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    input_schema: Mapped[str | None] = mapped_column(String(80))
    output_schema: Mapped[str | None] = mapped_column(String(80))
    input_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    output_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    validation: Mapped[list] = mapped_column(JSON, default=list)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    token_usage: Mapped[dict | None] = mapped_column(JSON)
    est_cost_usd: Mapped[float | None] = mapped_column(Float)
    llm_mode: Mapped[str] = mapped_column(String(10))
    summary: Mapped[str | None] = mapped_column(Text)


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_executions.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    stage: Mapped[str | None] = mapped_column(String(60))
    message: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    entity_id: Mapped[str] = mapped_column(String(40), index=True)
    workflow_id: Mapped[str | None] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(60))
    actor: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    suite: Mapped[str] = mapped_column(String(40))
    metric: Mapped[str] = mapped_column(String(80))
    value: Mapped[float] = mapped_column(Float)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
