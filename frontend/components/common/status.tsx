import { AlertTriangle, CheckCircle2, CircleDashed, Clock, Loader2, MinusCircle, PauseCircle, XCircle } from "lucide-react"
import { cn } from "@/lib/utils"
import type { StageStatus } from "@/lib/types"

const TONE = {
  success: "border-emerald-400/25 bg-emerald-400/10 text-emerald-300",
  warning: "border-amber-400/25 bg-amber-400/10 text-amber-300",
  danger: "border-red-400/25 bg-red-400/10 text-red-300",
  info: "border-cyan-400/25 bg-cyan-400/10 text-cyan-300",
  neutral: "border-white/10 bg-white/[0.04] text-slate-300",
  blue: "border-blue-400/25 bg-blue-400/10 text-blue-300",
} as const

export function Pill({ tone = "neutral", icon: Icon, children, className }: { tone?: keyof typeof TONE; icon?: React.ElementType; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap", TONE[tone], className)}>
      {Icon && <Icon className="size-3" />}
      {children}
    </span>
  )
}

export function RuleStatus({ status }: { status: string }) {
  if (status === "PASS") return <Pill tone="success" icon={CheckCircle2}>Pass</Pill>
  if (status === "FAIL") return <Pill tone="danger" icon={XCircle}>Fail</Pill>
  if (status === "REVIEW") return <Pill tone="warning" icon={AlertTriangle}>Review</Pill>
  return <Pill tone="neutral" icon={MinusCircle}>N/A</Pill>
}

export function FeasibilityBadge({ status }: { status: string }) {
  if (status === "FEASIBLE") return <Pill tone="success" icon={CheckCircle2}>Feasible</Pill>
  if (status === "PROVISIONAL") return <Pill tone="warning" icon={AlertTriangle}>Provisional</Pill>
  return <Pill tone="danger" icon={XCircle}>Infeasible</Pill>
}

export function ReqStatus({ status }: { status: string }) {
  const map: Record<string, [keyof typeof TONE, React.ElementType, string]> = {
    EXTRACTED: ["info", CheckCircle2, "Extracted"],
    CONFIRMED: ["success", CheckCircle2, "Confirmed"],
    EDITED: ["blue", CheckCircle2, "Edited"],
    AMBIGUOUS: ["warning", AlertTriangle, "Ambiguous"],
    MISSING: ["danger", XCircle, "Missing"],
  }
  const [tone, icon, label] = map[status] ?? ["neutral", CircleDashed, status]
  return <Pill tone={tone} icon={icon}>{label}</Pill>
}

export function WorkflowStatusBadge({ status, checkpoint }: { status: string; checkpoint?: string | null }) {
  if (status === "running" || status === "created") return <Pill tone="info" icon={Loader2} className="[&_svg]:animate-spin">Running</Pill>
  if (status === "awaiting_approval") return <Pill tone="warning" icon={PauseCircle}>Needs review{checkpoint ? "" : ""}</Pill>
  if (status === "completed") return <Pill tone="success" icon={CheckCircle2}>Completed</Pill>
  if (status === "failed") return <Pill tone="danger" icon={XCircle}>Failed</Pill>
  if (status === "rejected") return <Pill tone="neutral" icon={MinusCircle}>Rejected</Pill>
  return <Pill>{status}</Pill>
}

export function StageIcon({ status, className }: { status: StageStatus; className?: string }) {
  const c = cn("size-4", className)
  switch (status) {
    case "completed":
      return <CheckCircle2 className={cn(c, "text-emerald-400")} />
    case "running":
      return <Loader2 className={cn(c, "animate-spin text-cyan-300")} />
    case "needs_review":
      return <PauseCircle className={cn(c, "text-amber-300")} />
    case "failed":
      return <XCircle className={cn(c, "text-red-400")} />
    case "skipped":
      return <MinusCircle className={cn(c, "text-slate-500")} />
    default:
      return <Clock className={cn(c, "text-slate-500")} />
  }
}

export const STAGE_STATUS_LABEL: Record<StageStatus, string> = {
  pending: "Pending",
  running: "Running",
  completed: "Completed",
  needs_review: "Needs Review",
  failed: "Failed",
  skipped: "Skipped",
}
