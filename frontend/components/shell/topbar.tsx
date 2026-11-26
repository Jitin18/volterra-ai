"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { Bell, ChevronRight, FlaskConical, Radio } from "lucide-react"
import { api } from "@/lib/api"
import { CHECKPOINT_LABEL, CHECKPOINT_ROUTE } from "@/lib/format"
import { useCurrentWorkflow } from "@/hooks/use-current-workflow"
import { WorkflowStatusBadge } from "@/components/common/status"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"

export function Topbar() {
  const { current } = useCurrentWorkflow()
  const sys = useQuery({ queryKey: ["system"], queryFn: api.system, staleTime: 60_000 })
  const wf = useQuery({ queryKey: ["workflow", current], queryFn: () => api.workflow(current!), enabled: !!current })
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard, refetchInterval: 10_000 })
  const pending: any[] = dash.data?.pending_approvals ?? []
  const live = sys.data?.llm_mode === "live"

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-background/70 px-4 backdrop-blur-xl md:px-6">
      <div className="flex min-w-0 flex-1 items-center gap-2 text-sm">
        {wf.data ? (
          <Link href={`/workflows/${wf.data.id}`} className="flex min-w-0 items-center gap-2 rounded-md px-2 py-1 hover:bg-white/[0.04]">
            <span className="hidden text-muted-foreground sm:inline">Current opportunity</span>
            <ChevronRight className="hidden size-3.5 text-muted-foreground sm:inline" />
            <span className="truncate font-medium text-white">{wf.data.opportunity_name}</span>
            <WorkflowStatusBadge status={wf.data.status} checkpoint={wf.data.pending_checkpoint} />
          </Link>
        ) : (
          <span className="text-muted-foreground">No active workflow — <Link href="/rfp" className="text-brand hover:underline">process an RFP</Link></span>
        )}
      </div>

      <Tooltip>
        <TooltipTrigger
          render={
            <span
              className={
                live
                  ? "inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2.5 py-1 text-xs font-medium text-emerald-300"
                  : "inline-flex items-center gap-1.5 rounded-full border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-xs font-medium text-amber-300"
              }
            />
          }
        >
          {live ? <Radio className="size-3.5" /> : <FlaskConical className="size-3.5" />}
          {live ? `Live LLM · ${sys.data?.llm_model}` : "Demo Mode · Mock LLM"}
        </TooltipTrigger>
        <TooltipContent className="max-w-xs">
          {live
            ? "LLM used for requirement extraction, configuration rationale and executive summary. All arithmetic, compliance and pricing remain deterministic."
            : sys.data?.mock_reason ?? "Deterministic mode"}
        </TooltipContent>
      </Tooltip>

      <DropdownMenu>
        <DropdownMenuTrigger
          render={<button className="relative grid size-9 place-items-center rounded-md text-muted-foreground hover:bg-white/[0.05] hover:text-white" aria-label="Notifications" />}
        >
          <Bell className="size-[18px]" />
          {pending.length > 0 && (
            <span className="absolute top-1.5 right-1.5 grid size-4 place-items-center rounded-full bg-brand text-[10px] font-bold text-slate-950">{pending.length}</span>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-80">
          <DropdownMenuLabel>Pending approvals</DropdownMenuLabel>
          <DropdownMenuSeparator />
          {pending.length === 0 && <div className="px-2 py-3 text-sm text-muted-foreground">Nothing waiting on you.</div>}
          {pending.map((p) => (
            <DropdownMenuItem key={p.workflow_id} render={<Link href={`/workflows/${p.workflow_id}/${CHECKPOINT_ROUTE[p.checkpoint] ?? ""}`} />}>
              <div className="flex flex-col">
                <span className="text-sm text-white">{CHECKPOINT_LABEL[p.checkpoint] ?? p.checkpoint}</span>
                <span className="text-xs text-muted-foreground">{p.account} · {p.opportunity}</span>
              </div>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <div className="flex items-center gap-2.5 border-l border-border pl-3">
        <div className="grid size-8 place-items-center rounded-full bg-gradient-to-br from-slate-600 to-slate-800 text-xs font-semibold text-white ring-1 ring-white/10">DU</div>
        <div className="hidden leading-tight md:block">
          <div className="text-[13px] font-medium text-white">Demo User</div>
          <div className="text-[11px] text-muted-foreground">Solutions Engineer</div>
        </div>
      </div>
    </header>
  )
}
