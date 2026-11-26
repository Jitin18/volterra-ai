"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { CheckCircle2, FlaskConical, Info, Loader2, Play, XCircle } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import { ms, SERIES } from "@/lib/format"
import { cn } from "@/lib/utils"
import { Kpi, Loading, PageHeader, Panel } from "@/components/common/layout"
import { Pill } from "@/components/common/status"
import { Button } from "@/components/ui/button"

const TT = { contentStyle: { background: "#0f1729", border: "1px solid rgba(148,163,194,0.2)", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#e6ebf5" }, cursor: { fill: "rgba(255,255,255,0.03)" } }
const pctOr = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`)

export default function AnalyticsPage() {
  const qc = useQueryClient()
  const a = useQuery({ queryKey: ["analytics"], queryFn: api.analytics })
  const ev = useQuery({ queryKey: ["evaluation"], queryFn: api.evaluation })
  const run = useMutation({
    mutationFn: api.runEvaluation,
    onSuccess: (r) => { toast.success(`Evaluation ${r.run_id} complete`); qc.invalidateQueries({ queryKey: ["evaluation"] }); qc.invalidateQueries({ queryKey: ["analytics"] }) },
    onError: (e: Error) => toast.error(e.message),
  })
  if (a.isLoading) return <Loading label="Loading analytics" />
  const m = a.data.metrics
  const mva = a.data.manual_vs_ai
  const manual = Object.entries(mva.manual_hours_illustrative as Record<string, number>).map(([k, v]) => ({ name: k, hours: v }))
  const suites = ["extraction", "configuration", "compliance", "pricing", "proposal"]
  const results: any[] = ev.data?.results ?? []

  return (
    <div>
      <PageHeader
        eyebrow="Analytics & evaluation"
        title="Operational value and agent quality"
        description="Metrics below are measured from this application's database (workflows, traces, approvals, evaluation runs) unless explicitly labelled as illustrative."
        actions={<Button onClick={() => run.mutate()} disabled={run.isPending}>{run.isPending ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}Run evaluation suite</Button>}
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="RFPs processed" value={m.rfps_processed} hint={`${m.workflows_completed} completed`} />
        <Kpi label="Avg end-to-end" value={m.avg_end_to_end_min != null ? `${m.avg_end_to_end_min} min` : "—"} hint="incl. human review time" />
        <Kpi label="Extraction exact match" value={pctOr(m.extraction_exact_match)} hint="vs. ground truth (latest eval)" accent />
        <Kpi label="Compliance failure rate" value={pctOr(m.compliance_failure_rate)} hint={`${m.compliance_rounds} evaluation rounds`} />
        <Kpi label="Avg configuration revisions" value={m.avg_configuration_revisions ?? "—"} hint="compliance-driven loops" />
        <Kpi label="Proposal success rate" value={pctOr(m.proposal_success_rate)} hint={`${m.proposals} proposals, consistency passed`} />
        <Kpi label="Human approvals" value={m.approvals} hint="recorded decisions" />
        <Kpi label="Avg human wait / workflow" value={mva.measured_human_review_seconds_per_workflow == null ? "—" : mva.measured_human_review_seconds_per_workflow < 60 ? `${mva.measured_human_review_seconds_per_workflow} s` : `${Math.round(mva.measured_human_review_seconds_per_workflow / 60)} min`} hint="measured from events" />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Panel title="Manual vs AI-assisted effort" description={mva.label}>
          <div className="mb-3 flex flex-wrap gap-2">
            <Pill tone="warning" icon={Info}>Manual: {mva.manual_total_hours_illustrative} h — illustrative assumption</Pill>
            <Pill tone="info" icon={CheckCircle2}>Agent compute: {mva.measured_agent_seconds_per_workflow ?? "—"} s — measured</Pill>
          </div>
          <div className="h-60">
            <ResponsiveContainer>
              <BarChart data={manual} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid stroke="rgba(148,163,194,0.08)" horizontal={false} />
                <XAxis type="number" tick={{ fill: "#8b97b0", fontSize: 11 }} unit=" h" axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="name" tick={{ fill: "#c9d2e3", fontSize: 11 }} width={190} axisLine={false} tickLine={false} />
                <Tooltip {...TT} formatter={(v: number) => [`${v} h (illustrative)`, "Manual estimate"]} />
                <Bar dataKey="hours" fill={SERIES[1]} radius={[0, 4, 4, 0]} barSize={14} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-[11px] text-muted-foreground">Savings are not presented as verified business results. AI-assisted time excludes customer clarification cycles and site surveys.</p>
        </Panel>
        <Panel title="Agent processing duration" description="Average measured duration per agent across all runs">
          <div className="h-72">
            <ResponsiveContainer>
              <BarChart data={a.data.agent_durations} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid stroke="rgba(148,163,194,0.08)" horizontal={false} />
                <XAxis type="number" tick={{ fill: "#8b97b0", fontSize: 11 }} unit=" ms" axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="agent" tick={{ fill: "#c9d2e3", fontSize: 11 }} width={190} axisLine={false} tickLine={false} />
                <Tooltip {...TT} formatter={(v: number, _n, p: any) => [`${ms(v)} avg · p95 ${ms(p.payload.p95_ms)} · ${p.payload.runs} runs`, "Duration"]} />
                <Bar dataKey="avg_ms" fill={SERIES[0]} radius={[0, 4, 4, 0]} barSize={14} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <Panel className="mt-6" title={<span className="flex items-center gap-2"><FlaskConical className="size-4 text-brand" />Evaluation dashboard</span>}
        description={ev.data?.run_id ? `Latest run ${ev.data.run_id} · ${results.filter((r) => r.passed).length}/${results.length} metrics at quality gate` : "No evaluation run yet — click Run evaluation suite"}>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
          {suites.map((s) => {
            const rows = results.filter((r) => r.suite === s)
            return (
              <div key={s} className="rounded-lg border border-border p-3">
                <div className="mb-2 text-xs font-semibold tracking-wide text-white uppercase">{s}</div>
                {!rows.length && <div className="text-xs text-muted-foreground">—</div>}
                <ul className="space-y-2">
                  {rows.map((r) => (
                    <li key={r.metric}>
                      <div className="flex items-center justify-between gap-2 text-[12px]">
                        <span className="text-slate-300">{r.metric.replace(/_/g, " ")}</span>
                        {r.passed === false ? <XCircle className="size-3.5 text-red-400" /> : r.passed ? <CheckCircle2 className="size-3.5 text-emerald-400" /> : null}
                      </div>
                      <div className={cn("text-sm font-semibold tabular", r.metric === "false_pass_rate" ? (r.value === 0 ? "text-emerald-300" : "text-red-300") : "text-white")}>
                        {`${(r.value * 100).toFixed(1)}%`}
                      </div>
                      {r.details?.wrong?.length > 0 && <div className="text-[10.5px] text-red-300">{r.details.wrong.map((w: any) => w.case).join(", ")}</div>}
                      {r.details?.note && <div className="text-[10.5px] text-muted-foreground">{r.details.note}</div>}
                    </li>
                  ))}
                </ul>
              </div>
            )
          })}
        </div>
        {ev.data?.history?.length > 1 && (
          <div className="mt-4 flex flex-wrap gap-2 border-t border-border pt-3 text-[11px] text-muted-foreground">
            Run history: {ev.data.history.map((h: any) => <Pill key={h.run_id}>{h.run_id} · {h.passed}/{h.total}</Pill>)}
          </div>
        )}
      </Panel>
    </div>
  )
}
