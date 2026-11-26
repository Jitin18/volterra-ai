export const usd = (v: string | number | null | undefined, digits = 0) => {
  if (v === null || v === undefined || v === "") return "—"
  const n = typeof v === "string" ? Number(v) : v
  return n.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export const compactUsd = (v: string | number | null | undefined) => {
  if (v === null || v === undefined) return "—"
  const n = Number(v)
  if (Math.abs(n) >= 1e6) return `$${(n / 1e6).toFixed(2)}M`
  if (Math.abs(n) >= 1e3) return `$${(n / 1e3).toFixed(0)}K`
  return usd(n)
}

export const num = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined ? "—" : v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: 0 })

export const pct = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? "—" : `${v.toFixed(digits)}%`)

export const ms = (v: number | null | undefined) => {
  if (v === null || v === undefined) return "—"
  return v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(2)} s`
}

export const dateTime = (iso: string | null | undefined) => {
  if (!iso) return "—"
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
}

export const timeOnly = (iso: string) => {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
  return d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", second: "2-digit" })
}

export const titleCase = (s: string) => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())

export const CHECKPOINT_LABEL: Record<string, string> = {
  requirements_review: "Requirements Review",
  configuration_selection: "Configuration Selection",
  compliance_review: "Technical & Compliance Review",
  commercial_approval: "Commercial Approval",
  proposal_release: "Proposal Release",
}

export const CHECKPOINT_ROUTE: Record<string, string> = {
  requirements_review: "requirements",
  configuration_selection: "configurations",
  compliance_review: "compliance",
  commercial_approval: "quote",
  proposal_release: "proposal",
}

// Validated categorical series palette for the dark surface (dataviz validator: PASS).
export const SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181"]
