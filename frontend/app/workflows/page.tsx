"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { GitBranch, Rocket } from "lucide-react"
import { api } from "@/lib/api"
import { CHECKPOINT_LABEL, dateTime } from "@/lib/format"
import { Empty, Loading, PageHeader, Panel } from "@/components/common/layout"
import { LinkButton } from "@/components/common/link-button"
import { Pill, WorkflowStatusBadge } from "@/components/common/status"

export default function WorkflowsPage() {
  const q = useQuery({ queryKey: ["workflows"], queryFn: api.workflows, refetchInterval: 5000 })
  if (q.isLoading) return <Loading label="Loading workflows" />
  return (
    <div>
      <PageHeader eyebrow="Agent workflow" title="Workflow executions" description="Every RFP processed by the LangGraph workflow, with its durable checkpoint state." actions={<LinkButton href="/rfp"><Rocket className="size-4" />Process New RFP</LinkButton>} />
      {!q.data?.length ? (
        <Empty icon={GitBranch} title="No workflows yet">Launch a sample RFP from the RFP Workspace.</Empty>
      ) : (
        <Panel bodyClassName="p-0">
          <table className="w-full text-[13px]">
            <thead><tr className="border-b border-border text-left text-[11px] text-muted-foreground">
              <th className="px-4 py-2.5 font-medium">Opportunity</th><th className="px-2 py-2.5 font-medium">Workflow</th><th className="px-2 py-2.5 font-medium">Progress</th>
              <th className="px-2 py-2.5 font-medium">Waiting at</th><th className="px-2 py-2.5 font-medium">Mode</th><th className="px-4 py-2.5 text-right font-medium">Status</th></tr></thead>
            <tbody>
              {q.data.map((w) => {
                const done = w.stages.filter((s) => s.status === "completed" || s.status === "skipped").length
                return (
                  <tr key={w.id} className="border-b border-white/[0.04] hover:bg-white/[0.02]">
                    <td className="px-4 py-3"><Link href={`/workflows/${w.id}`} className="text-white hover:text-brand">{w.opportunity_name}</Link><div className="text-xs text-muted-foreground">{w.account_name} · {dateTime(w.started_at)}</div></td>
                    <td className="px-2 py-3 font-mono text-xs text-muted-foreground">{w.id}</td>
                    <td className="px-2 py-3"><div className="flex items-center gap-2"><div className="h-1.5 w-24 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-cyan-400" style={{ width: `${(done / w.stages.length) * 100}%` }} /></div><span className="text-xs text-muted-foreground tabular">{done}/{w.stages.length}</span></div></td>
                    <td className="px-2 py-3 text-xs text-slate-300">{w.pending_checkpoint ? CHECKPOINT_LABEL[w.pending_checkpoint] : "—"}</td>
                    <td className="px-2 py-3"><Pill tone={w.llm_mode === "live" ? "success" : "warning"}>{w.llm_mode}</Pill></td>
                    <td className="px-4 py-3 text-right"><WorkflowStatusBadge status={w.status} /></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  )
}
