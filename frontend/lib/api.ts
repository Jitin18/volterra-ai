import type {
  Approval,
  ComplianceData,
  ConfigOption,
  Opportunity,
  PricingOptions,
  PricingResult,
  Product,
  Proposal,
  Quote,
  RFP,
  RFPDocument,
  Requirement,
  Sample,
  SiteData,
  Trace,
  Workflow,
  WorkflowEvent,
} from "./types"

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "")

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

async function request<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, headers, ...rest } = init || {}
  const res = await fetch(`${API_URL}${path}`, {
    ...rest,
    headers: { ...(json !== undefined ? { "content-type": "application/json" } : {}), ...(headers || {}) },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
    cache: "no-store",
  })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const body = await res.json()
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body)
    } catch {}
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

export interface ResumePayload {
  checkpoint: string
  decision?: string
  approver?: string
  approver_role?: string
  comments?: string
  selections?: Record<string, string>
  strategy?: string
  acknowledge_review_items?: boolean
  exclude_current?: boolean
  quote_id?: string
  pricing_options?: Partial<PricingOptions>
}

export const api = {
  system: () => request<{ llm_mode: string; llm_model: string | null; mock_reason: string | null }>("/api/system"),
  dashboard: () => request<any>("/api/dashboard"),
  analytics: () => request<any>("/api/analytics"),
  opportunities: () => request<Opportunity[]>("/api/opportunities"),
  products: (type?: string) => request<Product[]>(`/api/products${type ? `?product_type=${type}` : ""}`),
  samples: () => request<Sample[]>("/api/rfps/samples"),
  samplePreview: (key: string) => request<RFPDocument>(`/api/rfps/samples/${key}/preview`),
  loadSample: (key: string) => request<RFP>(`/api/rfps/samples/${key}/load`, { method: "POST" }),
  rfps: () => request<RFP[]>("/api/rfps"),
  upload: (form: FormData) => request<RFP>("/api/rfps/upload", { method: "POST", body: form }),
  parseRfp: (id: string) => request<RFPDocument>(`/api/rfps/${id}/parse`, { method: "POST" }),
  document: (rfpId: string) => request<RFPDocument>(`/api/rfps/${rfpId}/document`),
  startWorkflow: (rfp_id: string, idempotency_key?: string) =>
    request<Workflow>("/api/workflows", { method: "POST", json: { rfp_id, idempotency_key } }),
  workflows: () => request<Workflow[]>("/api/workflows"),
  workflow: (id: string) => request<Workflow>(`/api/workflows/${id}`),
  eventLog: (id: string) => request<WorkflowEvent[]>(`/api/workflows/${id}/event-log`),
  resume: (id: string, body: ResumePayload) => request<Workflow>(`/api/workflows/${id}/resume`, { method: "POST", json: body }),
  retry: (id: string) => request<Workflow>(`/api/workflows/${id}/retry`, { method: "POST" }),
  requirements: (id: string) => request<Requirement[]>(`/api/workflows/${id}/requirements`),
  editRequirement: (id: string, reqId: string, body: { value: unknown; edited_by?: string; notes?: string }) =>
    request<Requirement>(`/api/workflows/${id}/requirements/${reqId}`, { method: "PATCH", json: body }),
  sites: (id: string) => request<SiteData[]>(`/api/workflows/${id}/sites`),
  configurations: (id: string, includeSuperseded = false) =>
    request<{ sites: { site_id: string; site_name: string; site_type: string; options: ConfigOption[] }[] }>(
      `/api/workflows/${id}/configurations${includeSuperseded ? "?include_superseded=true" : ""}`,
    ),
  compliance: (id: string, round?: number) => request<ComplianceData>(`/api/workflows/${id}/compliance${round ? `?round=${round}` : ""}`),
  pricing: (id: string) => request<PricingResult>(`/api/workflows/${id}/pricing`),
  pricingPreview: (id: string, body: Partial<PricingOptions>) =>
    request<PricingResult>(`/api/workflows/${id}/pricing/preview`, { method: "POST", json: body }),
  quotes: (id: string) => request<Quote[]>(`/api/workflows/${id}/quotes`),
  quote: (quoteId: string) => request<Quote>(`/api/quotes/${quoteId}`),
  reviseQuote: (quoteId: string, body: Partial<PricingOptions> & { change_summary: string; created_by?: string }, key: string) =>
    request<Quote>(`/api/quotes/${quoteId}/revisions`, { method: "POST", json: body, headers: { "Idempotency-Key": key } }),
  submitQuote: (quoteId: string) => request<Quote>(`/api/quotes/${quoteId}/submit`, { method: "POST" }),
  compareQuotes: (a: string, b: string) => request<any>(`/api/quotes/${a}/compare/${b}`),
  quoteAudit: (quoteId: string) => request<any[]>(`/api/quotes/${quoteId}/audit`),
  approvals: (id: string) => request<Approval[]>(`/api/workflows/${id}/approvals`),
  proposal: (id: string) => request<Proposal | null>(`/api/workflows/${id}/proposal`),
  budget: (id: string) => request<{ budget_usd: string | null }>(`/api/workflows/${id}/budget`),
  traces: (workflowId?: string) => request<Trace[]>(`/api/traces${workflowId ? `?workflow_id=${workflowId}` : ""}`),
  evaluation: () => request<any>("/api/evaluation/results"),
  runEvaluation: () => request<any>("/api/evaluation/run", { method: "POST" }),
}

export const proposalDownloadUrl = (proposalId: string) => `${API_URL}/api/proposals/${proposalId}/download`
export const rfpFileUrl = (rfpId: string) => `${API_URL}/api/rfps/${rfpId}/file`
export const eventsUrl = (workflowId: string) => `${API_URL}/api/workflows/${workflowId}/events`
