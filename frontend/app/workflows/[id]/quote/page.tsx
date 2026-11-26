"use client"

import { useParams } from "next/navigation"
import { useEffect, useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { ArrowRight, CheckCircle2, GitCompare, History, Loader2, ReceiptText, Save, Send, XCircle } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import type { Quote } from "@/lib/types"
import { dateTime, usd } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Loading, PageHeader, Panel, Stat } from "@/components/common/layout"
import { Pill } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { ApprovalDialog } from "@/features/approval-dialog"

function QuoteStatus({ q }: { q: Quote }) {
  const tone = { Draft: "neutral", Submitted: "info", Approved: "success", Superseded: "neutral", Rejected: "danger" }[q.status] as any
  return <Pill tone={tone}>{q.status}</Pill>
}

export default function QuotePage() {
  const { id } = useParams<{ id: string }>()
  const qc = useQueryClient()
  const { workflow } = useWorkflow(id)
  const quotes = useQuery({ queryKey: ["wf", id, "quotes"], queryFn: () => api.quotes(id) })
  const sites = useQuery({ queryKey: ["wf", id, "sites"], queryFn: () => api.sites(id) })
  const approvals = useQuery({ queryKey: ["wf", id, "approvals"], queryFn: () => api.approvals(id) })
  const [selId, setSelId] = useState<string | null>(null)
  const [compareId, setCompareId] = useState<string | null>(null)
  const sel = selId ?? quotes.data?.[0]?.id ?? null
  const quote = useQuery({ queryKey: ["wf", id, "quote", sel], queryFn: () => api.quote(sel!), enabled: !!sel })
  const audit = useQuery({ queryKey: ["wf", id, "audit", sel], queryFn: () => api.quoteAudit(sel!), enabled: !!sel })
  const diff = useQuery({ queryKey: ["wf", id, "diff", compareId, sel], queryFn: () => api.compareQuotes(compareId!, sel!), enabled: !!compareId && !!sel && compareId !== sel })
  const [dialog, setDialog] = useState<null | "approve" | "changes">(null)
  const [form, setForm] = useState({ discount: "0", premium: false, training: 0, spares: 0, summary: "" })

  const q = quote.data
  useEffect(() => {
    if (!q) return
    // Seed editable local state from server data (server remains the source of truth).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setForm({
      discount: String(Number(q.pricing_inputs.additional_discount_pct)),
      premium: q.pricing_inputs.premium_sla,
      training: q.pricing_inputs.optional_items?.["VT-TRN"] ?? 0,
      spares: q.pricing_inputs.optional_items?.["VT-SPK"] ?? 0,
      summary: "",
    })
  }, [q?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const editable = workflow?.pending_checkpoint === "commercial_approval"
  const invalidate = () => { qc.invalidateQueries({ queryKey: ["wf", id] }) }
  const save = useMutation({
    mutationFn: () =>
      api.reviseQuote(q!.id, {
        additional_discount_pct: form.discount,
        premium_sla: form.premium,
        optional_items: { "VT-TRN": form.training, "VT-SPK": form.spares },
        change_summary: form.summary || "Quote builder revision",
      }, crypto.randomUUID()),
    onSuccess: (nq) => { toast.success(`Saved quote v${nq.version}`, { description: usd(nq.total, 2) }); setSelId(nq.id); invalidate() },
    onError: (e: Error) => toast.error("Revision rejected", { description: e.message }),
  })
  const submit = useMutation({
    mutationFn: () => api.submitQuote(q!.id),
    onSuccess: () => { toast.success("Submitted for approval"); invalidate() },
    onError: (e: Error) => toast.error(e.message),
  })

  const siteName = useMemo(() => new Map((sites.data ?? []).map((s) => [s.id, s.name])), [sites.data])
  if (quotes.isLoading || !workflow) return <Loading label="Loading quotes" />
  if (!quotes.data?.length) return <Empty icon={ReceiptText} title="No quote yet">The Quote Generation Agent creates a draft after pricing.</Empty>
  if (!q) return <Loading label="Loading quote" />

  const lines = q.lines ?? []
  const groups = new Map<string, typeof lines>()
  for (const l of lines) {
    const k = l.site_id ? siteName.get(l.site_id) ?? "Site" : l.recurring ? "Recurring services (year 1)" : "Project-level"
    groups.set(k, [...(groups.get(k) ?? []), l])
  }
  const needsMgr = q.pricing_snapshot.approval?.requires_commercial_manager
  const actionable = editable && (q.status === "Draft" || q.status === "Submitted")
  const commercialApprovals = (approvals.data ?? []).filter((a) => a.approval_type === "commercial_approval")

  return (
    <div>
      <PageHeader
        eyebrow="Agent 6 · Quote & quote lines"
        title="Quote builder"
        description={
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="text-white">{workflow.opportunity_name}</span><ArrowRight className="size-3" />
            <span className="text-white">{q.quote_number} v{q.version}</span><ArrowRight className="size-3" />
            <span>{lines.length} quote lines</span>
          </span>
        }
        actions={actionable && (
          <>
            {q.status === "Draft" && <Button variant="outline" onClick={() => submit.mutate()} disabled={submit.isPending}><Send className="size-4" />Submit for approval</Button>}
            <Button variant="outline" onClick={() => setDialog("changes")}><XCircle className="size-4" />Request changes</Button>
            <Button onClick={() => setDialog("approve")}><CheckCircle2 className="size-4" />Approve quotation</Button>
          </>
        )}
      />

      <div className="grid gap-6 xl:grid-cols-[280px_minmax(0,1fr)_340px]">
        <Panel title={<span className="flex items-center gap-2"><History className="size-4" />Versions</span>} bodyClassName="p-2">
          <div className="space-y-1">
            {quotes.data.map((v) => (
              <button key={v.id} onClick={() => setSelId(v.id)} className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors", v.id === sel ? "border-cyan-400/40 bg-cyan-400/[0.06]" : "border-transparent hover:bg-white/[0.03]")}>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white">v{v.version}</span>
                  <QuoteStatus q={v} />
                </div>
                <div className="mt-0.5 text-sm text-slate-200 tabular">{usd(v.total, 2)}</div>
                <div className="truncate text-[11px] text-muted-foreground">{v.change_summary}</div>
                <div className="text-[10.5px] text-muted-foreground/70">{v.created_by} · {dateTime(v.created_at)}</div>
              </button>
            ))}
          </div>
          {quotes.data.length > 1 && (
            <div className="mt-2 border-t border-border p-2">
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground"><GitCompare className="size-3.5" />Compare selected with</div>
              <select value={compareId ?? ""} onChange={(e) => setCompareId(e.target.value || null)} className="h-8 w-full rounded-lg border border-input bg-transparent px-2 text-sm text-white [&>option]:bg-slate-900">
                <option value="">—</option>
                {quotes.data.filter((v) => v.id !== sel).map((v) => <option key={v.id} value={v.id}>v{v.version} · {usd(v.total)}</option>)}
              </select>
            </div>
          )}
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
              <Stat label="Quote number" value={q.quote_number} sub={`version ${q.version}`} />
              <Stat label="Customer" value={workflow.account_name} />
              <Stat label="Issued / expires" value={q.issue_date} sub={q.expiration_date} />
              <Stat label="Approval" value={<QuoteStatus q={q} />} sub={q.approval_status} />
            </div>
          </Panel>

          {diff.data && (
            <Panel title={`Comparison: v${diff.data.a.version} → v${diff.data.b.version}`} description={`Total change ${usd(diff.data.total_delta, 2)}`} bodyClassName="p-0">
              <table className="w-full text-[12.5px] tabular">
                <tbody>
                  {diff.data.lines.map((l: any) => (
                    <tr key={l.description} className="border-b border-white/[0.04]">
                      <td className="px-4 py-2 text-slate-200">{l.description}<Pill className="ml-2" tone={l.change === "added" ? "success" : l.change === "removed" ? "danger" : "info"}>{l.change}</Pill></td>
                      <td className="px-2 py-2 text-right text-muted-foreground">{usd(l.a_total, 2)}</td>
                      <td className="px-2 py-2 text-right text-white">{usd(l.b_total, 2)}</td>
                      <td className={cn("px-4 py-2 text-right", Number(l.delta) < 0 ? "text-emerald-300" : "text-amber-300")}>{Number(l.delta) > 0 ? "+" : ""}{usd(l.delta, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          )}

          <Panel title="Quote lines" description="Each product and service is a separate line; site lines roll up to the site." bodyClassName="p-0">
            <table className="w-full text-[12.5px]">
              <thead>
                <tr className="border-b border-border text-left text-[11px] text-muted-foreground">
                  <th className="px-4 py-2 font-medium">#</th><th className="px-2 py-2 font-medium">Product / service</th>
                  <th className="px-2 py-2 text-right font-medium">Qty</th><th className="px-2 py-2 text-right font-medium">Unit price</th><th className="px-4 py-2 text-right font-medium">Total</th>
                </tr>
              </thead>
                {[...groups.entries()].map(([g, ls]) => (
                  <motion.tbody key={g} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="tabular">
                    <tr className="bg-white/[0.025]"><td colSpan={5} className="px-4 py-1.5 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{g}</td></tr>
                    {ls.map((l) => (
                      <tr key={l.id} className="border-b border-white/[0.04]">
                        <td className="px-4 py-2 text-muted-foreground">{l.line_number}</td>
                        <td className="px-2 py-2 text-slate-200">{l.description}{l.optional && <Pill className="ml-1.5">optional</Pill>}</td>
                        <td className="px-2 py-2 text-right text-slate-300">{Number(l.quantity)}</td>
                        <td className="px-2 py-2 text-right text-slate-300">{usd(l.unit_price, 2)}</td>
                        <td className={cn("px-4 py-2 text-right", Number(l.line_total) < 0 ? "text-emerald-300" : "text-white")}>{usd(l.line_total, 2)}</td>
                      </tr>
                    ))}
                  </motion.tbody>
                ))}
            </table>
            <div className="ml-auto max-w-sm space-y-1.5 border-t border-border p-4 text-sm tabular">
              <div className="flex justify-between"><span className="text-muted-foreground">Subtotal</span><span className="text-white">{usd(q.subtotal, 2)}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Commercial discount ({q.discount_pct}%)</span><span className="text-emerald-300">−{usd(q.discount_amount, 2)}</span></div>
              <div className="flex justify-between border-t border-border pt-2 text-base font-semibold"><span className="text-white">Total</span><span className="text-white">{usd(q.total, 2)}</span></div>
              <div className="flex justify-between text-xs"><span className="text-muted-foreground">Annual recurring (services)</span><span className="text-slate-300">{usd(q.annual_recurring, 2)}</span></div>
            </div>
          </Panel>
        </div>

        <div className="space-y-6">
          {actionable && (
            <Panel title={<span className="flex items-center gap-2"><Save className="size-4" />New revision</span>} description="Saved as a new immutable version; totals recalculated on the server">
              <div className="space-y-3.5 text-sm">
                <div>
                  <label className="text-xs text-muted-foreground">Negotiated discount % (customer {Number(q.discount_pct) - Number(q.pricing_inputs.additional_discount_pct)}% applies automatically)</label>
                  <Input className="mt-1" type="number" step="0.5" min="0" value={form.discount} onChange={(e) => setForm({ ...form, discount: e.target.value })} />
                </div>
                <label className="flex items-center justify-between"><span className="text-white">Premium Uptime Package</span><Switch checked={form.premium} onCheckedChange={(v) => setForm({ ...form, premium: !!v })} /></label>
                <div className="grid grid-cols-2 gap-2">
                  <div><label className="text-xs text-muted-foreground">Training days</label><Input className="mt-1" type="number" min="0" value={form.training} onChange={(e) => setForm({ ...form, training: Math.max(0, Number(e.target.value)) })} /></div>
                  <div><label className="text-xs text-muted-foreground">Spare kits</label><Input className="mt-1" type="number" min="0" value={form.spares} onChange={(e) => setForm({ ...form, spares: Math.max(0, Number(e.target.value)) })} /></div>
                </div>
                <Input placeholder="Change summary" value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} />
                <Button className="w-full" onClick={() => save.mutate()} disabled={save.isPending}>
                  {save.isPending ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />}Recalculate & save revision
                </Button>
                {needsMgr && <p className="text-xs text-amber-200">This version exceeds the 10% discount threshold: approver role must be Commercial Manager.</p>}
              </div>
            </Panel>
          )}
          <Panel title="Audit trail">
            <ol className="relative space-y-3 border-l border-white/10 pl-4">
              {[...(audit.data ?? []).map((a: any) => ({ at: a.created_at, who: a.actor, what: `Quote ${a.action}${a.details?.version ? ` (v${a.details.version})` : ""}`, detail: a.details?.change_summary ?? a.details?.total })),
                ...commercialApprovals.map((a) => ({ at: a.created_at, who: `${a.approver} (${a.approver_role.replace("_", " ")})`, what: `Commercial ${a.decision}`, detail: a.comments }))]
                .sort((a, b) => a.at.localeCompare(b.at))
                .map((e, i) => (
                  <li key={i} className="text-[12.5px]">
                    <span className="absolute -left-[4.5px] mt-1.5 size-2 rounded-full bg-cyan-400/80" />
                    <div className="text-white">{e.what}</div>
                    <div className="text-[11px] text-muted-foreground">{e.who} · {dateTime(e.at)}</div>
                    {e.detail && <div className="text-[11px] text-slate-400">{String(e.detail)}</div>}
                  </li>
                ))}
            </ol>
          </Panel>
        </div>
      </div>

      <ApprovalDialog
        open={dialog === "approve"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title={`Approve quote ${q.quote_number} v${q.version}`}
        description={`Total ${usd(q.total, 2)} at ${q.discount_pct}% commercial discount.${needsMgr ? " Discount exceeds 10%: only a Commercial Manager may approve." : ""}`}
        payload={{ checkpoint: "commercial_approval", decision: "approve", quote_id: q.id }}
        defaultRole={needsMgr ? "commercial_manager" : "sales_manager"}
        confirmLabel="Approve quotation"
      />
      <ApprovalDialog
        open={dialog === "changes"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title="Request pricing changes"
        description="Routes the workflow back to the Pricing Agent with this version's options; a new draft quote is generated."
        payload={{ checkpoint: "commercial_approval", decision: "request_changes", pricing_options: q.pricing_inputs }}
        confirmLabel="Send back to pricing"
      />
    </div>
  )
}
