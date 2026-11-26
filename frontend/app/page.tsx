"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { Activity, ArrowRight, Briefcase, CheckCircle2, Clock, FileCheck2, FileText, Gauge, PauseCircle, Rocket, TrendingUp } from "lucide-react"
import { api } from "@/lib/api"
import { CHECKPOINT_LABEL, CHECKPOINT_ROUTE, compactUsd, dateTime, ms, SERIES } from "@/lib/format"
import { Kpi, Loading, PageHeader, Panel } from "@/components/common/layout"
import { LinkButton } from "@/components/common/link-button"
import { Pill, WorkflowStatusBadge } from "@/components/common/status"

const TT = { contentStyle: { background: "#0f1729", border: "1px solid rgba(148,163,194,0.2)", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#e6ebf5" }, cursor: { fill: "rgba(255,255,255,0.03)" } }

export default function Dashboard() {
  const d = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard, refetchInterval: 10_000 })
  if (d.isLoading) return <Loading label="Loading dashboard" />
  if (d.isError) return <div className="rounded-xl border border-red-400/30 bg-red-400/10 p-6 text-sm text-red-200">Cannot reach the backend API at {process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}. Start it with <code>make backend</code>.</div>
  const k = d.data.kpis
  const pipeline = d.data.pipeline.map((p: any) => ({ stage: p.stage.replace("Proposal ", "Prop. "), "Seeded history (synthetic)": Number(p.synthetic_value), "Live workflows": Number(p.live_value), count: p.count }))
  const statuses = Object.entries(d.data.workflow_status as Record<string, number>)

  return (
    <div>
      <PageHeader
        eyebrow="Executive overview"
        title="Sales engineering command center"
        description="From RFP to approved proposal with seven LangGraph agents, deterministic engineering & pricing engines, and five human approval checkpoints."
        actions={<LinkButton href="/rfp" size="lg" className="h-10 px-4 text-[14px]"><Rocket className="size-4" />Process New RFP</LinkButton>}
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Total RFPs" value={k.total_rfps} icon={FileText} tag={<Pill tone="info">live</Pill>} />
        <Kpi label="Active opportunities" value={k.active_opportunities} icon={Briefcase} hint="incl. seeded history" />
        <Kpi label="RFPs in progress" value={k.rfps_in_progress} icon={Activity} tag={<Pill tone="info">live</Pill>} />
        <Kpi label="Proposals generated" value={k.proposals_generated} icon={FileCheck2} tag={<Pill tone="info">live</Pill>} />
        <Kpi label="Avg agent processing" value={k.avg_agent_processing_s != null ? `${k.avg_agent_processing_s}s` : "—"} icon={Gauge} hint={k.avg_end_to_end_min != null ? `${k.avg_end_to_end_min} min end-to-end incl. review` : "run a workflow"} tag={<Pill tone="info">measured</Pill>} />
        <Kpi label="Pipeline value" value={compactUsd(k.pipeline_value)} icon={TrendingUp} accent hint={`${compactUsd(k.pipeline_value_live)} live · ${compactUsd(k.pipeline_value_synthetic)} synthetic`} />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title="Opportunity pipeline by stage" description="Seeded synthetic history is shown separately from values produced by workflows in this app.">
          <div className="h-72">
            <ResponsiveContainer>
              <BarChart data={pipeline} margin={{ right: 8 }}>
                <CartesianGrid stroke="rgba(148,163,194,0.08)" vertical={false} />
                <XAxis dataKey="stage" tick={{ fill: "#c9d2e3", fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: "#8b97b0", fontSize: 11 }} tickFormatter={compactUsd} axisLine={false} tickLine={false} width={56} />
                <Tooltip {...TT} formatter={(v: number, n: string) => [compactUsd(v), n]} />
                <Legend wrapperStyle={{ fontSize: 11 }} iconType="circle" iconSize={8} />
                <Bar dataKey="Seeded history (synthetic)" stackId="a" fill={SERIES[0]} stroke="#0d1424" strokeWidth={2} barSize={34} />
                <Bar dataKey="Live workflows" stackId="a" fill={SERIES[1]} stroke="#0d1424" strokeWidth={2} radius={[4, 4, 0, 0]} barSize={34} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel title={<span className="flex items-center gap-2"><PauseCircle className="size-4 text-amber-300" />Pending approvals</span>} description="Workflows paused at a human checkpoint">
          {d.data.pending_approvals.length === 0 ? (
            <div className="py-10 text-center text-sm text-muted-foreground">No workflows are waiting for approval.</div>
          ) : (
            <ul className="space-y-2">
              {d.data.pending_approvals.map((p: any) => (
                <motion.li key={p.workflow_id} initial={{ opacity: 0, x: 6 }} animate={{ opacity: 1, x: 0 }}>
                  <Link href={`/workflows/${p.workflow_id}/${CHECKPOINT_ROUTE[p.checkpoint]}`} className="flex items-center justify-between gap-3 rounded-lg border border-amber-400/20 bg-amber-400/[0.04] px-3 py-2.5 hover:border-amber-400/40">
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-white">{CHECKPOINT_LABEL[p.checkpoint]}</div>
                      <div className="truncate text-xs text-muted-foreground">{p.account} · {p.opportunity}</div>
                    </div>
                    <ArrowRight className="size-4 shrink-0 text-amber-300" />
                  </Link>
                </motion.li>
              ))}
            </ul>
          )}
          <div className="mt-4 flex flex-wrap gap-1.5 border-t border-border pt-3">
            {statuses.length ? statuses.map(([s, n]) => <span key={s} className="flex items-center gap-1.5"><WorkflowStatusBadge status={s} /><span className="text-xs text-muted-foreground tabular">×{n}</span></span>) : <span className="text-xs text-muted-foreground">No workflows yet</span>}
          </div>
        </Panel>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Panel title="Recent RFP activity" bodyClassName="p-2">
          {d.data.recent_workflows.length === 0 && <div className="py-10 text-center text-sm text-muted-foreground">No RFPs processed yet — <Link href="/rfp" className="text-brand">launch one</Link>.</div>}
          <ul>
            {d.data.recent_workflows.map((w: any) => (
              <li key={w.id}>
                <Link href={`/workflows/${w.id}`} className="flex items-center justify-between gap-3 rounded-lg px-3 py-2.5 hover:bg-white/[0.03]">
                  <div className="min-w-0">
                    <div className="truncate text-sm text-white">{w.opportunity}</div>
                    <div className="truncate text-xs text-muted-foreground">{w.account} · {w.rfp_title} · {dateTime(w.started_at)}</div>
                  </div>
                  <WorkflowStatusBadge status={w.status} />
                </Link>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Agent execution activity" description="Latest traced agent runs" bodyClassName="p-2">
          {d.data.agent_activity.length === 0 && <div className="py-10 text-center text-sm text-muted-foreground">No agent executions yet.</div>}
          <ul>
            {d.data.agent_activity.map((t: any) => (
              <li key={t.id} className="flex items-start gap-3 rounded-lg px-3 py-2.5">
                {t.status === "completed" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" /> : <Clock className="mt-0.5 size-4 shrink-0 text-red-400" />}
                <div className="min-w-0 flex-1">
                  <div className="flex justify-between gap-2"><span className="text-sm text-white">{t.agent}</span><span className="text-xs text-muted-foreground tabular">{ms(t.duration_ms)}</span></div>
                  <div className="line-clamp-2 text-xs text-muted-foreground">{t.summary}</div>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  )
}
