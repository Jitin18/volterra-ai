"use client"

import { useParams } from "next/navigation"
import { useEffect, useMemo, useState } from "react"
import { AnimatePresence, motion } from "framer-motion"
import { ArrowRight, Bot, Brain, CheckCircle2, Cpu, FileSearch, Gauge, Layers, MapPinned, PauseCircle, Receipt, RefreshCcw, ShieldCheck, Sparkles, UserCheck, Wallet, Wifi, WifiOff, XCircle, AlertTriangle, FileText } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"
import { CHECKPOINT_LABEL, CHECKPOINT_ROUTE, ms, timeOnly } from "@/lib/format"
import type { Stage, WorkflowEvent } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Loading, Panel } from "@/components/common/layout"
import { LinkButton } from "@/components/common/link-button"
import { Pill, STAGE_STATUS_LABEL, StageIcon, WorkflowStatusBadge } from "@/components/common/status"

const ICONS: Record<string, React.ElementType> = {
  rfp_intake: FileSearch,
  requirement_extraction: Brain,
  requirements_review: UserCheck,
  blueprint_matching: MapPinned,
  candidate_configuration: Layers,
  configuration_selection: UserCheck,
  compliance_validation: ShieldCheck,
  compliance_review: UserCheck,
  pricing: Wallet,
  quote_generation: Receipt,
  commercial_approval: UserCheck,
  proposal_generation: FileText,
  proposal_release: UserCheck,
}

function useElapsed(start?: string, end?: string | null, live?: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!live) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [live])
  if (!start) return "—"
  const s = new Date(start + "Z").getTime()
  const e = end ? new Date(end + "Z").getTime() : now
  const sec = Math.max(0, Math.round((e - s) / 1000))
  return sec < 60 ? `${sec}s` : `${Math.floor(sec / 60)}m ${sec % 60}s`
}

function StageNode({ stage, index, isLast, wfId, revisionCount }: { stage: Stage; index: number; isLast: boolean; wfId: string; revisionCount: number }) {
  const Icon = ICONS[stage.key] ?? Bot
  const human = stage.kind === "human"
  const active = stage.status === "running" || stage.status === "needs_review"
  const route = CHECKPOINT_ROUTE[stage.key]
  return (
    <motion.li layout initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: index * 0.03 }} className="relative pl-14">
      {!isLast && (
        <div className="absolute top-11 bottom-[-10px] left-[21px] w-px bg-white/[0.08]">
          <motion.div
            className="w-px bg-gradient-to-b from-cyan-400 to-blue-500"
            initial={{ height: 0 }}
            animate={{ height: stage.status === "completed" || stage.status === "skipped" ? "100%" : "0%" }}
            transition={{ duration: 0.5 }}
          />
        </div>
      )}
      <div
        className={cn(
          "absolute top-2 left-0 grid size-11 place-items-center border transition-all",
          human ? "rounded-xl rotate-0" : "rounded-full",
          stage.status === "completed" && "border-emerald-400/30 bg-emerald-400/10",
          stage.status === "running" && "border-cyan-300/60 bg-cyan-400/15 glow-brand",
          stage.status === "needs_review" && "border-amber-300/60 bg-amber-400/15 shadow-[0_0_24px_-6px_rgba(251,191,36,0.6)]",
          stage.status === "failed" && "border-red-400/50 bg-red-400/10",
          (stage.status === "pending" || stage.status === "skipped") && "border-white/10 bg-white/[0.03]",
        )}
      >
        {stage.status === "running" && <span className="absolute inset-0 animate-ping rounded-full bg-cyan-400/20" />}
        <Icon className={cn("size-[18px]", stage.status === "pending" || stage.status === "skipped" ? "text-slate-500" : "text-white")} />
      </div>
      <div
        className={cn(
          "rounded-xl border px-4 py-3 transition-colors",
          active ? "border-white/15 bg-white/[0.045]" : "border-transparent",
          stage.status === "skipped" && "opacity-50",
        )}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className={cn("text-sm font-medium", stage.status === "pending" ? "text-slate-400" : "text-white")}>{stage.label}</span>
          {human ? <Pill tone="neutral" icon={UserCheck}>Human checkpoint</Pill> : <Pill tone="neutral" icon={Cpu}>Agent</Pill>}
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            <StageIcon status={stage.status} className="size-3.5" /> {STAGE_STATUS_LABEL[stage.status]}
          </span>
          {stage.duration_ms != null && !human && <span className="text-xs text-muted-foreground tabular">· {ms(stage.duration_ms)}</span>}
          {stage.runs > 1 && <Pill tone="blue" icon={RefreshCcw}>{stage.runs} runs</Pill>}
          {stage.key === "candidate_configuration" && revisionCount > 0 && <Pill tone="warning" icon={RefreshCcw}>{revisionCount} compliance revision{revisionCount > 1 ? "s" : ""}</Pill>}
        </div>
        {stage.summary && <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{stage.summary}</p>}
        {stage.status === "needs_review" && route && (
          <LinkButton size="sm" href={`/workflows/${wfId}/${route}`} className="mt-2.5">
            Open {CHECKPOINT_LABEL[stage.key]} <ArrowRight className="size-3.5" />
          </LinkButton>
        )}
      </div>
    </motion.li>
  )
}

function EventItem({ ev }: { ev: WorkflowEvent }) {
  const map: Record<string, [React.ElementType, string]> = {
    agent_completed: [CheckCircle2, "text-emerald-400"],
    agent_started: [Cpu, "text-cyan-300"],
    awaiting_approval: [PauseCircle, "text-amber-300"],
    approval_recorded: [UserCheck, "text-blue-300"],
    agent_failed: [XCircle, "text-red-400"],
    workflow_failed: [XCircle, "text-red-400"],
    workflow_completed: [Sparkles, "text-brand"],
    workflow_started: [Sparkles, "text-brand"],
    quote_revised: [Receipt, "text-blue-300"],
    requirement_edited: [UserCheck, "text-blue-300"],
    agent_retry: [RefreshCcw, "text-amber-300"],
  }
  const [Icon, color] = map[ev.event_type] ?? [Bot, "text-slate-400"]
  const metrics = ev.payload?.metrics as Record<string, unknown> | undefined
  const warnings = (ev.payload?.warnings as string[]) ?? []
  return (
    <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="relative flex gap-3 py-2.5">
      <Icon className={cn("mt-0.5 size-4 shrink-0", color)} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className="truncate text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{ev.payload?.agent ?? ev.event_type.replace(/_/g, " ")}</span>
          <span className="shrink-0 text-[10px] text-muted-foreground/70 tabular">{timeOnly(ev.created_at)}</span>
        </div>
        <p className="mt-0.5 text-[13px] leading-snug text-slate-200">{ev.message}</p>
        {metrics && Object.keys(metrics).length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {Object.entries(metrics).slice(0, 4).map(([k, v]) => (
              <span key={k} className="rounded bg-white/[0.05] px-1.5 py-0.5 text-[10.5px] text-slate-300 tabular">
                {k.replace(/_/g, " ")}: {String(v)}
              </span>
            ))}
          </div>
        )}
        {warnings.length > 0 && (
          <ul className="mt-1.5 space-y-0.5">
            {warnings.slice(0, 3).map((w, i) => (
              <li key={i} className="flex gap-1.5 text-[11.5px] text-amber-200/90"><AlertTriangle className="mt-0.5 size-3 shrink-0" />{w}</li>
            ))}
          </ul>
        )}
      </div>
    </motion.li>
  )
}

export default function LiveWorkflowPage() {
  const { id } = useParams<{ id: string }>()
  const { workflow, events, connected, isLoading } = useWorkflow(id)
  const history = useQuery({ queryKey: ["wf", id, "eventlog"], queryFn: () => api.eventLog(id), enabled: !!id })
  const live = workflow?.status === "running" || workflow?.status === "awaiting_approval" || workflow?.status === "created"
  const elapsed = useElapsed(workflow?.started_at, workflow?.completed_at, live)

  const feed = useMemo(() => {
    const byId = new Map<number, WorkflowEvent>()
    for (const e of history.data ?? []) byId.set(e.id, e)
    for (const e of events) byId.set(e.id, e)
    return [...byId.values()].filter((e) => e.event_type !== "agent_started").sort((a, b) => b.id - a.id)
  }, [history.data, events])

  if (isLoading || !workflow) return <Loading label="Loading workflow" />
  const current = workflow.stages.find((s) => s.status === "running") ?? workflow.stages.find((s) => s.status === "needs_review")
  const done = workflow.stages.filter((s) => s.status === "completed" || s.status === "skipped").length
  const agentMs = workflow.stages.filter((s) => s.kind === "agent").reduce((a, s) => a + (s.duration_ms ?? 0), 0)

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="mb-1.5 text-[11px] font-medium tracking-[0.12em] text-brand uppercase">Live agent workflow · LangGraph</div>
          <h1 className="text-2xl font-semibold tracking-tight text-white md:text-[28px]">{workflow.opportunity_name}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {workflow.account_name} · {workflow.rfp_title} · <span className="font-mono text-xs">{workflow.id}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <WorkflowStatusBadge status={workflow.status} />
          <Pill tone={workflow.llm_mode === "live" ? "success" : "warning"}>{workflow.llm_mode === "live" ? "Live LLM" : "Mock LLM (deterministic)"}</Pill>
          <Pill tone={connected ? "info" : "neutral"} icon={connected ? Wifi : WifiOff}>{connected ? "Streaming events" : "Stream idle"}</Pill>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ["Progress", `${done}/${workflow.stages.length} stages`, Gauge],
          ["Current step", current ? current.label : workflow.status === "completed" ? "Done" : "—", Cpu],
          ["Agent compute time", ms(agentMs), Bot],
          ["Elapsed (incl. human review)", elapsed, RefreshCcw],
        ].map(([label, value, Icon]: any) => (
          <div key={label} className="rounded-xl border border-border bg-card/70 px-4 py-3">
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground"><Icon className="size-3.5" />{label}</div>
            <div className="mt-1 truncate text-[15px] font-semibold text-white tabular">{value}</div>
          </div>
        ))}
      </div>
      <div className="h-1 w-full overflow-hidden rounded-full bg-white/[0.06]">
        <motion.div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-blue-500" animate={{ width: `${(done / workflow.stages.length) * 100}%` }} transition={{ duration: 0.6 }} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <Panel title="Execution graph" description="Real node transitions from the LangGraph StateGraph. Circles are agents; rounded squares are human interrupt checkpoints." bodyClassName="p-4">
          <ol className="space-y-2.5">
            {workflow.stages.map((s, i) => (
              <StageNode key={s.key} stage={s} index={i} isLast={i === workflow.stages.length - 1} wfId={id} revisionCount={workflow.revision_count} />
            ))}
          </ol>
        </Panel>

        <div className="space-y-4 xl:sticky xl:top-20 xl:self-start">
          <Panel
            title={<span className="flex items-center gap-2"><Sparkles className="size-4 text-brand" />Agent Intelligence</span>}
            description="Observable execution summaries streamed via SSE. No hidden reasoning is shown."
            bodyClassName="px-4 py-1"
          >
            <ul className="max-h-[640px] divide-y divide-white/[0.05] overflow-y-auto pr-1">
              <AnimatePresence initial={false}>
                {feed.map((e) => <EventItem key={e.id} ev={e} />)}
              </AnimatePresence>
              {feed.length === 0 && <li className="py-6 text-center text-sm text-muted-foreground">Waiting for the first agent event…</li>}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  )
}
