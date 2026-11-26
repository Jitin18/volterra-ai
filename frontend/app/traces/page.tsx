"use client"

import { useEffect, useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Activity, AlertTriangle, CheckCircle2, Wrench, XCircle } from "lucide-react"
import { api } from "@/lib/api"
import type { Trace } from "@/lib/types"
import { dateTime, ms, timeOnly } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useCurrentWorkflow } from "@/hooks/use-current-workflow"
import { Empty, Loading, PageHeader, Panel, Stat } from "@/components/common/layout"
import { Pill } from "@/components/common/status"

function Json({ v }: { v: unknown }) {
  return <pre className="max-h-72 overflow-auto rounded-lg border border-border bg-[#0a101e] p-3 font-mono text-[11px] leading-relaxed text-slate-300">{JSON.stringify(v, null, 2)}</pre>
}

export default function TracesPage() {
  const { current } = useCurrentWorkflow()
  const workflows = useQuery({ queryKey: ["workflows"], queryFn: api.workflows })
  const [wf, setWf] = useState<string | null>(null)
  // Initialise the selector once workflows/current workflow are known.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { if (!wf && (current || workflows.data?.[0])) setWf(current ?? workflows.data![0].id) }, [current, workflows.data, wf])
  const traces = useQuery({ queryKey: ["traces", wf], queryFn: () => api.traces(wf!), enabled: !!wf })
  const [sel, setSel] = useState<Trace | null>(null)
  const list = useMemo(() => traces.data ?? [], [traces.data])
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { setSel(list[0] ?? null) }, [list])

  const span = useMemo(() => {
    if (!list.length) return null
    const start = Math.min(...list.map((t) => new Date(t.started_at + "Z").getTime()))
    const end = Math.max(...list.map((t) => new Date((t.ended_at ?? t.started_at) + "Z").getTime()))
    return { start, total: Math.max(end - start, 1) }
  }, [list])

  if (workflows.isLoading) return <Loading label="Loading traces" />
  if (!workflows.data?.length) return <Empty icon={Activity} title="No executions to trace yet">Launch a workflow to generate agent traces.</Empty>
  const totalMs = list.reduce((a, t) => a + (t.duration_ms ?? 0), 0)

  return (
    <div>
      <PageHeader
        eyebrow="Observability"
        title="Agent traces"
        description="Structured execution records for every agent run: schemas, tool calls, validation results, errors, retries and token usage. Inputs are summarized — no secrets or raw document contents are logged."
        actions={
          <select value={wf ?? ""} onChange={(e) => setWf(e.target.value)} className="h-9 rounded-lg border border-input bg-transparent px-2.5 text-sm text-white [&>option]:bg-slate-900">
            {workflows.data.map((w) => <option key={w.id} value={w.id}>{w.opportunity_name} · {w.id}</option>)}
          </select>
        }
      />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[["Agent runs", list.length], ["Total agent time", ms(totalMs)], ["Failures", list.filter((t) => t.status === "failed").length], ["LLM tokens", list.reduce((a, t) => a + Number((t.token_usage as any)?.prompt_tokens ?? 0) + Number((t.token_usage as any)?.completion_tokens ?? 0), 0) || "n/a (mock)"]].map(([l, v]) => (
          <div key={String(l)} className="rounded-xl border border-border bg-card/70 px-4 py-3"><div className="text-[11px] text-muted-foreground">{l}</div><div className="mt-1 text-lg font-semibold text-white tabular">{v}</div></div>
        ))}
      </div>

      {span && (
        <Panel title="Timeline" description="Wall-clock position of each agent run (gaps are human review time)" className="mb-6">
          <div className="space-y-1.5">
            {list.map((t) => {
              const s = new Date(t.started_at + "Z").getTime() - span.start
              const left = (s / span.total) * 100
              const width = Math.max(((t.duration_ms ?? 0) / span.total) * 100, 0.6)
              return (
                <button key={t.id} onClick={() => setSel(t)} className={cn("grid w-full grid-cols-[200px_minmax(0,1fr)] items-center gap-3 rounded-md px-2 py-1 text-left hover:bg-white/[0.03]", sel?.id === t.id && "bg-white/[0.05]")}>
                  <span className="truncate text-[12px] text-slate-300">{t.agent_name}</span>
                  <span className="relative h-4 rounded bg-white/[0.03]">
                    <span className={cn("absolute top-0.5 h-3 rounded-sm", t.status === "completed" ? "bg-cyan-400/80" : "bg-red-400/80")} style={{ left: `${left}%`, width: `${width}%` }} />
                  </span>
                </button>
              )
            })}
          </div>
        </Panel>
      )}

      {traces.isLoading ? <Loading /> : (
        <div className="grid gap-6 xl:grid-cols-[380px_minmax(0,1fr)]">
          <Panel title="Executions" bodyClassName="p-2">
            <ul className="max-h-[720px] overflow-y-auto">
              {list.map((t) => (
                <li key={t.id}>
                  <button onClick={() => setSel(t)} className={cn("flex w-full items-start gap-2.5 rounded-lg px-3 py-2.5 text-left", sel?.id === t.id ? "bg-cyan-400/[0.07]" : "hover:bg-white/[0.03]")}>
                    {t.status === "completed" ? <CheckCircle2 className="mt-0.5 size-4 text-emerald-400" /> : <XCircle className="mt-0.5 size-4 text-red-400" />}
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-2"><span className="text-sm text-white">{t.agent_name}</span><span className="text-xs text-muted-foreground tabular">{ms(t.duration_ms)}</span></div>
                      <div className="text-[11px] text-muted-foreground">{timeOnly(t.started_at)} · {t.node_name}</div>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {sel && (
            <Panel title={sel.agent_name} description={sel.summary} actions={<Pill tone={sel.llm_mode === "live" ? "success" : "warning"}>{sel.llm_mode === "live" ? "Live LLM" : "Mock mode"}</Pill>}>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <Stat label="Execution ID" value={<span className="font-mono text-xs">{sel.id}</span>} />
                <Stat label="Start / end" value={dateTime(sel.started_at)} sub={sel.ended_at ? timeOnly(sel.ended_at) : "—"} />
                <Stat label="Duration" value={ms(sel.duration_ms)} sub={`${sel.retry_count} retries`} />
                <Stat label="Tokens / cost" value={sel.token_usage ? `${(sel.token_usage as any).prompt_tokens + (sel.token_usage as any).completion_tokens}` : "n/a"} sub={sel.est_cost_usd != null ? `$${sel.est_cost_usd.toFixed(4)}` : "no LLM calls"} />
                <Stat label="Input schema" value={sel.input_schema ?? "—"} />
                <Stat label="Output schema" value={sel.output_schema ?? "—"} />
                <Stat label="Status" value={sel.status} />
                <Stat label="Workflow" value={<span className="font-mono text-xs">{sel.workflow_id}</span>} />
              </div>
              {(sel.errors.length > 0 || sel.warnings.length > 0) && (
                <div className="mt-4 space-y-1">
                  {sel.errors.map((e) => <div key={e} className="flex gap-1.5 text-xs text-red-300"><XCircle className="size-3.5 shrink-0" />{e}</div>)}
                  {sel.warnings.map((w) => <div key={w} className="flex gap-1.5 text-xs text-amber-200"><AlertTriangle className="size-3.5 shrink-0" />{w}</div>)}
                </div>
              )}
              <div className="mt-5">
                <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-white"><Wrench className="size-3.5" />Tool calls ({sel.tool_calls.length})</div>
                <div className="space-y-1">
                  {sel.tool_calls.map((c, i) => (
                    <div key={i} className="rounded-md border border-border px-3 py-1.5 font-mono text-[11px] text-slate-300">
                      <span className="text-cyan-300">{String(c.tool)}</span>({Object.entries(c).filter(([k]) => k !== "tool" && k !== "at").map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})
                    </div>
                  ))}
                </div>
              </div>
              <div className="mt-5">
                <div className="mb-2 text-xs font-medium text-white">Validation results</div>
                <div className="flex flex-wrap gap-1.5">
                  {sel.validation.map((v, i) => <Pill key={i} tone={v.status === "ok" ? "success" : v.status === "failed" ? "danger" : "warning"}>{v.check}{v.detail ? `: ${v.detail}` : ""}</Pill>)}
                </div>
              </div>
              <div className="mt-5 grid gap-4 lg:grid-cols-2">
                <div><div className="mb-2 text-xs font-medium text-white">Input summary</div><Json v={sel.input_summary} /></div>
                <div><div className="mb-2 text-xs font-medium text-white">Output (validated against {sel.output_schema})</div><Json v={sel.output_summary} /></div>
              </div>
            </Panel>
          )}
        </div>
      )}
    </div>
  )
}
