// Types mirror the FastAPI response schemas (Decimal values arrive as strings).

export type Money = string

export type StageStatus = "pending" | "running" | "completed" | "needs_review" | "failed" | "skipped"
export type Checkpoint =
  | "requirements_review"
  | "configuration_selection"
  | "compliance_review"
  | "commercial_approval"
  | "proposal_release"

export interface Stage {
  key: string
  label: string
  kind: "agent" | "human"
  status: StageStatus
  summary: string | null
  duration_ms: number | null
  runs: number
}

export interface Workflow {
  id: string
  rfp_id: string
  opportunity_id: string
  status: "created" | "running" | "awaiting_approval" | "failed" | "completed" | "rejected"
  current_stage: string | null
  pending_checkpoint: Checkpoint | null
  llm_mode: "mock" | "live"
  revision_count: number
  error: string | null
  started_at: string
  completed_at: string | null
  stages: Stage[]
  pending: Record<string, unknown> | null
  account_name: string | null
  opportunity_name: string | null
  rfp_title: string | null
  is_running: boolean
}

export interface WorkflowEvent {
  id: number
  workflow_id: string
  event_type: string
  stage: string | null
  message: string | null
  payload: Record<string, any>
  created_at: string
}

export interface Sample {
  key: string
  title: string
  account_id: string
  opportunity_id: string
  customer: string
  industry: string
  project_type: string
  site_count: number
  fleet_size: number | null
  complexity: string
  highlights: string[]
}

export interface RFP {
  id: string
  opportunity_id: string
  version: number
  title: string
  filename: string
  file_type: string
  sample_key: string | null
  status: string
  page_count: number | null
  uploaded_at: string
}

export interface RFPDocument {
  rfp_id: string
  filename: string
  page_count: number
  pages: { page: number; text: string }[]
}

export interface Requirement {
  id: string
  rfp_id: string
  site_id: string | null
  req_key: string
  label: string
  category: "Business" | "Technical" | "Site" | "Commercial" | "Compliance"
  value: unknown
  display_value: string | null
  unit: string | null
  source_document: string | null
  source_page: number | null
  span_start: number | null
  span_end: number | null
  source_text: string | null
  confidence: number
  status: "EXTRACTED" | "AMBIGUOUS" | "MISSING" | "EDITED" | "CONFIRMED"
  mandatory: boolean
  extraction_method: string
  clarification_question: string | null
  notes: string | null
  edited_by: string | null
}

export interface Blueprint {
  id: string
  site_name: string
  city: string
  state: string
  grid_capacity_kw: number | null
  grid_capacity_verified: boolean
  grid_capacity_source: string | null
  transformer_kva: number | null
  supported_voltage_v: number | null
  parking_bays: number
  max_charger_footprint_m2: number
  distance_to_panel_ft: number
  existing_infrastructure: string[]
  network_availability: string[]
  installation_constraints: string[]
  environmental: { temp_min_c?: number; temp_max_c?: number; flood_zone?: boolean; notes?: string }
  permitting_assumptions: string[]
  labor_cost_factor: string
  transformer_upgrade_required: boolean
  layout: { bay_rows: number[]; panel_position: string; building_position: string; entrance: string }
}

export interface SiteAssessment {
  site_id: string
  site_name: string
  site_type: "depot" | "public"
  blueprint_id: string | null
  match_confidence: number
  compatibility_score: number
  grid_capacity_kw: number | null
  grid_capacity_source: string
  avg_demand_kw: number
  peak_demand_estimate_kw: number
  capacity_utilization_pct: number | null
  parking_bays: number | null
  required_connectors: number
  energy_demand_kwh: number
  feasible_categories: string[]
  eligible_products: string[]
  warnings: string[]
  missing_information: string[]
  next_steps: string[]
  assumptions: string[]
  charging_window_hours: number
}

export interface SiteData {
  id: string
  name: string
  location: string | null
  site_type: "depot" | "public"
  sequence: number
  blueprint: Blueprint | null
  assessment: SiteAssessment | null
  model: Record<string, any> | null
  placement: {
    configuration_id: string
    option_label: string
    product_id: string
    num_chargers: number
    num_connectors: number
    connectors_per_charger: number
    selected: boolean
    load_management: boolean
  } | null
}

export interface Simulation {
  vehicles: number
  completed: number
  completion_pct: number
  energy_required_kwh: number
  energy_delivered_kwh: number
  grid_energy_kwh: number
  peak_grid_kw: number
  avg_grid_kw: number
  fleet_ready: string | null
  min_margin_min: number | null
  connector_utilization_pct: number
  max_queue: number
  feasible: boolean
  load_profile: { t: string; kw: number; plugged: number; queued: number }[]
}

export interface ConfigOption {
  id: string
  site_id: string
  site_name: string
  option_key: "cost_optimized" | "balanced" | "performance"
  option_label: string
  revision: number
  product: {
    id: string
    name: string
    category: string
    rated_power_kw: number
    connectors: number
    per_connector_max_kw: number
    lead_time_weeks: number
    availability: string
  }
  items: { product_id: string; name: string; quantity: number; role: string; notes: string | null }[]
  num_chargers: number
  num_connectors: number
  total_power_kw: number
  max_concurrent_sessions: number
  energy_demand_kwh: number
  energy_delivered_kwh: number
  peak_grid_load_kw: number
  grid_capacity_kw: number | null
  grid_utilization_pct: number
  nameplate_utilization_pct: number
  requires_load_management: boolean
  hardware_cost: Money
  installation_cost: Money
  annual_maintenance_cost: Money
  capex: Money
  feasibility_status: "FEASIBLE" | "PROVISIONAL" | "INFEASIBLE"
  simulation: Simulation
  excluded_products: { product_id: string; name: string; reasons: string[] }[]
  candidates_evaluated: number
  feasible_candidates: number
  assumptions: string[]
  advantages: string[]
  tradeoffs: string[]
  rationale: string
  rationale_source: string
  is_recommended: boolean
  is_selected: boolean
  superseded: boolean
}

export interface ComplianceRuleResult {
  id: number
  rule_id: string
  name: string
  category: string
  requirement: string
  observed: string
  expected: string
  status: "PASS" | "FAIL" | "REVIEW" | "NOT_APPLICABLE"
  explanation: string
  evidence: string
  severity: string
  mandatory: boolean
  recommended_action: string | null
}

export interface ComplianceSummary {
  passed: number
  failed: number
  review: number
  not_applicable: number
  mandatory_passed: number
  mandatory_failed: number
  mandatory_total: number
  critical_issues: number
  compliance_pct: number
  status: "PASS" | "FAIL" | "REVIEW"
}

export interface ComplianceData {
  round: number
  rounds: { round: number; status: string }[]
  status: "PASS" | "FAIL" | "REVIEW" | null
  summary: ComplianceSummary | null
  disclaimer?: string
  sites: {
    site_id: string
    site_name: string
    configuration_id: string
    configuration: { option_label: string; product_name: string; num_chargers: number }
    summary: ComplianceSummary
    results: ComplianceRuleResult[]
  }[]
}

export interface PricingLine {
  line_number: number
  category: string
  description: string
  quantity: string
  unit_price: Money
  line_total: Money
  site_id: string | null
  product_id: string | null
  recurring: boolean
  optional: boolean
  discount_pct: string
}

export interface PricingResult {
  currency: string
  lines: PricingLine[]
  totals: Record<string, Money>
  by_site: { site_id: string; site_name: string; hardware: Money; installation: Money; infrastructure: Money; total_before_project_items: Money }[]
  charger_count: number
  port_count: number
  calculation_steps: string[]
  calculation_order: string[]
  approval: { threshold_pct: string; requires_commercial_manager: boolean; max_discount_pct: string }
  options: PricingOptions
  customer_discount_pct: string
}

export interface PricingOptions {
  additional_discount_pct: string | number
  premium_sla: boolean
  extended_warranty: boolean
  optional_items: Record<string, number>
}

export interface QuoteLine {
  id: number
  line_number: number
  site_id: string | null
  product_id: string | null
  category: string
  description: string
  quantity: string
  unit_price: Money
  discount_pct: string
  line_total: Money
  recurring: boolean
  optional: boolean
}

export interface Quote {
  id: string
  quote_number: string
  opportunity_id: string
  account_id: string
  workflow_id: string
  parent_quote_id: string | null
  version: number
  status: "Draft" | "Submitted" | "Approved" | "Superseded" | "Rejected"
  approval_status: string
  issue_date: string
  expiration_date: string
  currency: string
  subtotal: Money
  discount_pct: string
  discount_amount: Money
  total: Money
  annual_recurring: Money
  pricing_inputs: PricingOptions
  pricing_snapshot: { totals: Record<string, Money>; approval: PricingResult["approval"]; configuration_ids: string[] }
  change_summary: string | null
  created_by: string
  created_at: string
  lines?: QuoteLine[]
}

export interface Approval {
  id: string
  workflow_id: string
  approval_type: string
  decision: string
  approver: string
  approver_role: string
  comments: string | null
  payload: Record<string, unknown>
  created_at: string
}

export interface Proposal {
  id: string
  workflow_id: string
  opportunity_id: string
  quote_id: string
  version: number
  status: "Draft" | "Released" | "Rejected"
  content: Record<string, any>
  consistency_check: { passed: boolean; checks: { check: string; passed: boolean; detail: string }[] }
  generated_by: string
  created_at: string
  released_at: string | null
}

export interface Trace {
  id: string
  workflow_id: string
  agent_name: string
  node_name: string
  status: string
  started_at: string
  ended_at: string | null
  duration_ms: number | null
  input_schema: string | null
  output_schema: string | null
  input_summary: Record<string, unknown>
  output_summary: Record<string, unknown>
  tool_calls: Record<string, unknown>[]
  validation: { check: string; status: string; detail?: string }[]
  errors: string[]
  warnings: string[]
  retry_count: number
  token_usage: Record<string, unknown> | null
  est_cost_usd: number | null
  llm_mode: string
  summary: string | null
}

export interface Product {
  id: string
  name: string
  category: string
  product_type: string
  rated_power_kw: number | null
  connectors: number | null
  connector_types: string[]
  per_connector_max_kw: number | null
  supported_voltages_v: number[]
  efficiency: number | null
  ocpp: string[]
  network: string[]
  warranty_years: number | null
  unit_price: Money | null
  install_cost: Money | null
  annual_maintenance: Money | null
  lead_time_weeks: number | null
  temp_min_c: number | null
  temp_max_c: number | null
  availability: string
  certifications: string[]
  footprint_m2: number | null
  power_sharing: boolean
  payment_terminal_support: boolean
  notes: string | null
}

export interface Opportunity {
  id: string
  account_id: string
  account_name: string | null
  name: string
  stage: string
  value_usd: Money | null
  close_date: string | null
  owner: string | null
  sample_key: string | null
  is_synthetic_history: boolean
}
