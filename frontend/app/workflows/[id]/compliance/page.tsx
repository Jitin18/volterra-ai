"use client"

import { useParams } from "next/navigation"
import { Fragment, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { AnimatePresence, motion } from "framer-motion"
import { AlertTriangle, CheckCircle2, ChevronDown, ListChecks, RefreshCcw, ShieldCheck, ShieldX, XCircle } from "lucide-react"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Kpi, Loading, PageHeader, Panel } from "@/components/common/layout"
import { Pill, RuleStatus } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { ApprovalDialog } from "@/features/approval-dialog"

export default function CompliancePage() {
  const { id } = useParams<{ id: string }>()
  const { workflow } = useWorkflow(id)
  const [round, setRound] = useState<number | undefined>()
  const q = useQuery({ queryKey: ["wf", id, "compliance", round], queryFn: () => api.compliance(id, round) })
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [filter, setFilter] = useState<"issues" | "all">("issues")
  const [dialog, setDialog] = useState<null | "approve" | "revise">(null)
  const [ack, setAck] = useState(false)
  const [excludeCurrent, setExcludeCurrent] = useState(true)

  if (q.isLoading || !workflow) return <Loading label="Loading compliance" />
  const d = q.data
  if (!d || !d.summary) return <Empty icon={ShieldCheck} title="Compliance has not been evaluated yet">Select configurations to trigger the Compliance Validation Agent.</Empty>
  const s = d.summary
  const pending = workflow.pending_checkpoint === "compliance_review" && (!round || round === d.rounds.length)
  const toggle = (rid: number) => setOpen((p) => { const n = new Set(p); if (n.has(rid)) n.delete(rid); else n.add(rid); return n })

  const banner = {
    PASS: ["border-emerald-400/25 bg-emerald-400/[0.07]", ShieldCheck, "text-emerald-300", "All mandatory rules pass"],
    REVIEW: ["border-amber-400/25 bg-amber-400/[0.07]", AlertTriangle, "text-amber-300", "No mandatory failures — items require human review"],
    FAIL: ["border-red-400/25 bg-red-400/[0.07]", ShieldX, "text-red-300", "Mandatory failures — approval blocked, configuration must be revised"],
  }[s.status] as [string, React.ElementType, string, string]
  const BannerIcon = banner[1]

  return (
    <div>
      <PageHeader
        eyebrow="Agent 4 · Deterministic compliance engine"
        title="Compliance & technical validation"
        description={d.disclaimer}
        actions={pending && (
          <>
            <Button variant="outline" onClick={() => setDialog("revise")}><RefreshCcw className="size-4" />Revise Configuration</Button>
            <Button onClick={() => setDialog("approve")} disabled={s.status === "FAIL"}><CheckCircle2 className="size-4" />Acknowledge & continue to pricing</Button>
          </>
        )}
      />

      <div className={cn("mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-5 py-4", banner[0])}>
        <div className="flex items-center gap-3">
          <BannerIcon className={cn("size-6", banner[2])} />
          <div>
            <div className="text-sm font-semibold text-white">Overall status: {s.status}</div>
            <div className="text-xs text-muted-foreground">{banner[3]}</div>
          </div>
        </div>
        {d.rounds.length > 1 && (
          <div className="flex items-center gap-1.5 text-xs">
            <span className="text-muted-foreground">Evaluation rounds:</span>
            {d.rounds.map((r) => (
              <button key={r.round} onClick={() => setRound(r.round)} className={cn("rounded-md border px-2 py-1", (round ?? d.rounds.length) === r.round ? "border-white/30 bg-white/10 text-white" : "border-border text-muted-foreground")}>
                R{r.round} · <span className={r.status === "FAIL" ? "text-red-300" : r.status === "REVIEW" ? "text-amber-300" : "text-emerald-300"}>{r.status}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Kpi label="Compliance (mandatory)" value={`${s.compliance_pct}%`} accent icon={ListChecks} hint={`${s.mandatory_passed}/${s.mandatory_total} mandatory rules`} />
        <Kpi label="Passed rules" value={s.passed} icon={CheckCircle2} />
        <Kpi label="Mandatory failed" value={s.mandatory_failed} icon={XCircle} hint={s.mandatory_failed ? "blocks approval" : "none"} />
        <Kpi label="Review required" value={s.review} icon={AlertTriangle} hint="missing evidence → REVIEW" />
        <Kpi label="Critical issues" value={s.critical_issues} icon={ShieldX} />
      </div>

      <div className="mb-3 flex gap-2">
        {(["issues", "all"] as const).map((f) => (
          <button key={f} onClick={() => setFilter(f)} className={cn("rounded-full border px-3 py-1 text-xs", filter === f ? "border-cyan-400/50 bg-cyan-400/10 text-white" : "border-border text-muted-foreground")}>
            {f === "issues" ? "Issues first" : "All rules"}
          </button>
        ))}
      </div>

      <div className="space-y-6">
        {d.sites.map((site) => {
          const order = { FAIL: 0, REVIEW: 1, PASS: 2, NOT_APPLICABLE: 3 }
          const rows = [...site.results].sort((a, b) => (filter === "issues" ? order[a.status] - order[b.status] : a.rule_id.localeCompare(b.rule_id)))
          return (
            <Panel
              key={site.configuration_id}
              title={<span className="flex items-center gap-2">{site.site_name}<RuleStatus status={site.summary.status} /></span>}
              description={`${site.configuration.option_label}: ${site.configuration.num_chargers} × ${site.configuration.product_name} · ${site.summary.passed} pass · ${site.summary.review} review · ${site.summary.mandatory_failed} mandatory fail`}
              bodyClassName="p-0"
            >
              <table className="w-full text-[12.5px]">
                <thead>
                  <tr className="border-b border-border text-left text-[11px] text-muted-foreground">
                    <th className="w-20 px-4 py-2 font-medium">Rule</th>
                    <th className="px-2 py-2 font-medium">Requirement</th>
                    <th className="hidden px-2 py-2 font-medium md:table-cell">Observed</th>
                    <th className="hidden px-2 py-2 font-medium md:table-cell">Expected</th>
                    <th className="px-2 py-2 font-medium">Type</th>
                    <th className="px-4 py-2 text-right font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <Fragment key={r.id}>
                      <tr onClick={() => toggle(r.id)} className={cn("cursor-pointer border-b border-white/[0.04] hover:bg-white/[0.02]", r.status === "NOT_APPLICABLE" && "opacity-50")}>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                          <ChevronDown className={cn("mr-1 inline size-3 transition-transform", open.has(r.id) && "rotate-180")} />{r.rule_id}
                        </td>
                        <td className="px-2 py-2.5 text-white">{r.name}</td>
                        <td className="hidden max-w-[220px] truncate px-2 py-2.5 text-slate-300 md:table-cell">{r.observed}</td>
                        <td className="hidden max-w-[220px] truncate px-2 py-2.5 text-slate-300 md:table-cell">{r.expected}</td>
                        <td className="px-2 py-2.5">{r.mandatory ? <Pill>Mandatory</Pill> : <Pill tone="blue">Preference</Pill>}</td>
                        <td className="px-4 py-2.5 text-right"><RuleStatus status={r.status} /></td>
                      </tr>
                      <AnimatePresence>
                        {open.has(r.id) && (
                          <tr className="border-b border-white/[0.04] bg-white/[0.015]">
                            <td colSpan={6} className="px-4 py-0">
                              <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                                <div className="grid gap-4 py-4 md:grid-cols-2">
                                  <div className="space-y-2">
                                    <Detail k="Requirement" v={r.requirement} />
                                    <Detail k="Observed value" v={r.observed} />
                                    <Detail k="Expected value" v={r.expected} />
                                    <Detail k="Severity" v={`${r.severity} · ${r.category}`} />
                                  </div>
                                  <div className="space-y-2">
                                    <Detail k="Explanation" v={r.explanation} />
                                    <Detail k="Evidence" v={r.evidence} mono />
                                    {r.recommended_action && <Detail k="Recommended action" v={r.recommended_action} highlight />}
                                  </div>
                                </div>
                              </motion.div>
                            </td>
                          </tr>
                        )}
                      </AnimatePresence>
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </Panel>
          )
        })}
      </div>

      <ApprovalDialog
        open={dialog === "approve"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title="Technical & compliance review"
        description="Approval records that the open REVIEW items are understood and will be resolved before contract. Mandatory failures can never be approved."
        payload={{ checkpoint: "compliance_review", decision: "approve", acknowledge_review_items: ack }}
        defaultRole="engineering_lead"
        confirmLabel="Approve & continue"
      >
        <label className="flex items-start gap-2.5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-3 text-sm">
          <Checkbox checked={ack} onCheckedChange={(v) => setAck(!!v)} />
          <span className="text-amber-100">I acknowledge the {s.review} REVIEW item(s); they will be listed as pending validations in the proposal.</span>
        </label>
      </ApprovalDialog>
      <ApprovalDialog
        open={dialog === "revise"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title="Revise configuration"
        description="Routes the LangGraph workflow back to the Candidate Configuration Agent, then to configuration selection."
        payload={{ checkpoint: "compliance_review", decision: "revise", exclude_current: excludeCurrent }}
        confirmLabel="Send back for revision"
      >
        <div className="flex items-center gap-2.5 text-sm">
          <Checkbox id="excl" checked={excludeCurrent} onCheckedChange={(v) => setExcludeCurrent(!!v)} />
          <Label htmlFor="excl">Exclude the currently selected products from the next round</Label>
        </div>
      </ApprovalDialog>
    </div>
  )
}

function Detail({ k, v, mono, highlight }: { k: string; v: string; mono?: boolean; highlight?: boolean }) {
  return (
    <div>
      <div className="text-[10.5px] tracking-wide text-muted-foreground uppercase">{k}</div>
      <div className={cn("text-[12.5px] text-slate-200", mono && "font-mono text-[11.5px] text-slate-300", highlight && "text-cyan-200")}>{v}</div>
    </div>
  )
}
