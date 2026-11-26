"use client"

import { useParams, useRouter } from "next/navigation"
import { useEffect, useState } from "react"
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query"
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { AlertTriangle, Calculator, FileSignature, Loader2, Percent, ShieldCheck, Wallet } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import type { PricingOptions } from "@/lib/types"
import { compactUsd, usd, SERIES } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Kpi, Loading, PageHeader, Panel } from "@/components/common/layout"
import { Pill } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { Slider } from "@/components/ui/slider"
import { Switch } from "@/components/ui/switch"

const TT = { contentStyle: { background: "#0f1729", border: "1px solid rgba(148,163,194,0.2)", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#e6ebf5" }, cursor: { fill: "rgba(255,255,255,0.03)" } }

function useDebounced<T>(v: T, ms = 300) {
  const [d, setD] = useState(v)
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms)
    return () => clearTimeout(t)
  }, [v, ms])
  return d
}

export default function PricingPage() {
  const { id } = useParams<{ id: string }>()
  const router = useRouter()
  const { workflow } = useWorkflow(id)
  const base = useQuery({ queryKey: ["wf", id, "pricing"], queryFn: () => api.pricing(id), retry: false })
  const budget = useQuery({ queryKey: ["wf", id, "budget"], queryFn: () => api.budget(id) })
  const quotes = useQuery({ queryKey: ["wf", id, "quotes"], queryFn: () => api.quotes(id) })
  const [opts, setOpts] = useState<PricingOptions | null>(null)

  useEffect(() => {
    // Seed editable local state from server data (server remains the source of truth).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (base.data && !opts) setOpts({ ...base.data.options, additional_discount_pct: Number(base.data.options.additional_discount_pct) })
  }, [base.data, opts])

  const debounced = useDebounced(opts)
  const preview = useQuery({
    queryKey: ["wf", id, "pricing-preview", debounced],
    queryFn: () => api.pricingPreview(id, debounced!),
    enabled: !!debounced,
    placeholderData: keepPreviousData,
    retry: false,
  })
  const editable = workflow?.pending_checkpoint === "commercial_approval"
  const latest = quotes.data?.[0]

  const generate = useMutation({
    mutationFn: () =>
      api.reviseQuote(latest!.id, { ...opts!, additional_discount_pct: String(opts!.additional_discount_pct), change_summary: `Pricing workbench: ${opts!.additional_discount_pct}% negotiated discount${opts!.premium_sla ? ", premium SLA" : ""}` }, crypto.randomUUID()),
    onSuccess: (q) => {
      toast.success(`Quote v${q.version} generated`, { description: usd(q.total, 2) })
      router.push(`/workflows/${id}/quote`)
    },
    onError: (e: Error) => toast.error(e.message),
  })

  if (base.isLoading || !workflow) return <Loading label="Loading pricing" />
  if (base.isError || !base.data) return <Empty icon={Wallet} title="Pricing has not run yet">The Pricing Agent runs after compliance validation passes or is acknowledged.</Empty>
  const p = preview.data ?? base.data
  const t = p.totals
  const maxAdditional = Number(p.approval.max_discount_pct) - Number(p.customer_discount_pct)
  const overThreshold = p.approval.requires_commercial_manager
  const budgetN = budget.data?.budget_usd ? Number(budget.data.budget_usd) : null

  const breakdown = [
    ["Hardware", t.hardware], ["Installation", t.installation], ["Infrastructure", t.infrastructure], ["Software (yr 1)", t.software],
    ["Maintenance (yr 1)", t.maintenance], ["Warranty ext.", t.warranty], ["Project mgmt", t.project_management], ["Contingency", t.contingency], ["Optional", t.optional_services],
  ].map(([k, v]) => ({ name: k, value: Number(v) })).filter((x) => x.value > 0)
  const bySite = p.by_site.map((s) => ({ name: s.site_name.replace(/ (Distribution Center|Logistics Hub|Fleet Depot|Bus Operations Depot)$/, ""), Hardware: Number(s.hardware), Installation: Number(s.installation), Infrastructure: Number(s.infrastructure) }))

  return (
    <div>
      <PageHeader
        eyebrow="Agent 5 · Deterministic pricing engine (Decimal)"
        title="Pricing workbench"
        description="Every figure is computed by the backend pricing engine. Changing a control triggers a server-side recalculation — the browser never computes authoritative totals."
        actions={editable && latest && (
          <Button size="lg" onClick={() => generate.mutate()} disabled={generate.isPending || preview.isError}>
            {generate.isPending ? <Loader2 className="size-4 animate-spin" /> : <FileSignature className="size-4" />}Generate Quote
          </Button>
        )}
      />

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <Kpi label="Hardware" value={compactUsd(t.hardware)} />
        <Kpi label="Installation" value={compactUsd(t.installation)} />
        <Kpi label="Infrastructure" value={compactUsd(t.infrastructure)} />
        <Kpi label="Software (yr 1)" value={compactUsd(t.software)} />
        <Kpi label="Maintenance (yr 1)" value={compactUsd(t.maintenance)} />
        <Kpi label="Discounts" value={`−${compactUsd(Number(t.discount_amount) + Number(t.volume_discount) + Number(t.multi_site_discount))}`} hint={`${t.discount_pct}% commercial`} />
        <Kpi label="Total project value" value={compactUsd(t.total)} accent hint={`ARR ${compactUsd(t.annual_recurring)}`} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="space-y-6">
          <Panel title={<span className="flex items-center gap-2"><Percent className="size-4 text-brand" />Discount & options</span>} description={editable ? "Recalculated by the backend on every change" : "Read-only outside the commercial approval checkpoint"}>
            {opts && (
              <div className="space-y-5">
                <div>
                  <div className="flex items-baseline justify-between text-sm">
                    <span className="text-muted-foreground">Negotiated discount</span>
                    <span className="font-semibold text-white tabular">{Number(opts.additional_discount_pct).toFixed(1)}%</span>
                  </div>
                  <Slider
                    className="mt-3"
                    min={0}
                    max={maxAdditional + 3}
                    step={0.5}
                    disabled={!editable}
                    value={[Number(opts.additional_discount_pct)]}
                    onValueChange={(v) => setOpts({ ...opts, additional_discount_pct: Array.isArray(v) ? v[0] : (v as number) })}
                  />
                  <div className="mt-2 text-[11px] text-muted-foreground">
                    + {p.customer_discount_pct}% customer agreement = <span className="text-white">{t.discount_pct}% total</span> · threshold {p.approval.threshold_pct}% · max {p.approval.max_discount_pct}%
                  </div>
                  {preview.isError && <div className="mt-2 flex gap-1.5 rounded-md border border-red-400/25 bg-red-400/[0.07] p-2 text-xs text-red-200"><AlertTriangle className="size-3.5 shrink-0" />{(preview.error as Error).message}</div>}
                  {overThreshold && !preview.isError && (
                    <div className="mt-2 flex gap-1.5 rounded-md border border-amber-400/25 bg-amber-400/[0.07] p-2 text-xs text-amber-100"><AlertTriangle className="size-3.5 shrink-0 text-amber-300" />Above {p.approval.threshold_pct}% — commercial manager approval required.</div>
                  )}
                </div>
                <label className="flex items-center justify-between gap-3 text-sm">
                  <span><span className="text-white">Premium Uptime Package</span><span className="block text-[11px] text-muted-foreground">97% SLA target (+35% on maintenance)</span></span>
                  <Switch checked={opts.premium_sla} disabled={!editable} onCheckedChange={(v) => setOpts({ ...opts, premium_sla: !!v })} />
                </label>
                <label className="flex items-center justify-between gap-3 text-sm">
                  <span><span className="text-white">Extended warranty</span><span className="block text-[11px] text-muted-foreground">to the RFP-required term</span></span>
                  <Switch checked={opts.extended_warranty} disabled={!editable} onCheckedChange={(v) => setOpts({ ...opts, extended_warranty: !!v })} />
                </label>
                {[["VT-TRN", "Training days"], ["VT-SPK", "Spare parts kits"]].map(([pid, label]) => (
                  <div key={pid} className="flex items-center justify-between text-sm">
                    <span className="text-white">{label}</span>
                    <div className="flex items-center gap-1.5">
                      <Button size="icon-xs" variant="outline" disabled={!editable || !(opts.optional_items[pid] > 0)} onClick={() => setOpts({ ...opts, optional_items: { ...opts.optional_items, [pid]: Math.max(0, (opts.optional_items[pid] ?? 0) - 1) } })}>−</Button>
                      <span className="w-6 text-center tabular">{opts.optional_items[pid] ?? 0}</span>
                      <Button size="icon-xs" variant="outline" disabled={!editable} onClick={() => setOpts({ ...opts, optional_items: { ...opts.optional_items, [pid]: (opts.optional_items[pid] ?? 0) + 1 } })}>+</Button>
                    </div>
                  </div>
                ))}
                {preview.isFetching && <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground"><Loader2 className="size-3 animate-spin" />Recalculating on server…</div>}
              </div>
            )}
          </Panel>

          <Panel title={<span className="flex items-center gap-2"><Calculator className="size-4 text-brand" />Calculation order</span>} description="Published rule order; each step logged with values">
            <ol className="space-y-2 text-[11.5px] leading-relaxed text-muted-foreground">
              {p.calculation_steps.map((s, i) => <li key={i} className="font-mono">{s}</li>)}
            </ol>
          </Panel>
        </div>

        <div className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Cost breakdown" description="Gross amounts before discounts">
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={breakdown} layout="vertical" margin={{ left: 8, right: 16 }}>
                    <CartesianGrid stroke="rgba(148,163,194,0.08)" horizontal={false} />
                    <XAxis type="number" tick={{ fill: "#8b97b0", fontSize: 11 }} tickFormatter={compactUsd} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="name" tick={{ fill: "#c9d2e3", fontSize: 11 }} width={110} axisLine={false} tickLine={false} />
                    <Tooltip {...TT} formatter={(v: number) => [usd(v), "Amount"]} />
                    <Bar dataKey="value" fill={SERIES[0]} radius={[0, 4, 4, 0]} barSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
            <Panel title="Pricing by site" description="Hardware, installation and infrastructure per site">
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={bySite} margin={{ right: 8 }}>
                    <CartesianGrid stroke="rgba(148,163,194,0.08)" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: "#c9d2e3", fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fill: "#8b97b0", fontSize: 11 }} tickFormatter={compactUsd} axisLine={false} tickLine={false} width={56} />
                    <Tooltip {...TT} formatter={(v: number, n: string) => [usd(v), n]} />
                    <Legend wrapperStyle={{ fontSize: 11, color: "#c9d2e3" }} iconType="circle" iconSize={8} />
                    {["Hardware", "Installation", "Infrastructure"].map((k, i) => (
                      <Bar key={k} dataKey={k} stackId="a" fill={SERIES[i]} stroke="#0d1424" strokeWidth={2} radius={i === 2 ? [4, 4, 0, 0] : 0} barSize={36} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>

          {budgetN && (
            <div className={cn("flex items-center justify-between rounded-xl border px-5 py-3 text-sm", Number(t.total) <= budgetN ? "border-emerald-400/25 bg-emerald-400/[0.05]" : "border-amber-400/25 bg-amber-400/[0.05]")}>
              <span className="flex items-center gap-2 text-slate-200"><ShieldCheck className="size-4" />RFP indicative budget {usd(budgetN)}</span>
              <span className="tabular text-white">{Number(t.total) <= budgetN ? `${usd(budgetN - Number(t.total))} under budget` : `${usd(Number(t.total) - budgetN)} over budget`}</span>
            </div>
          )}

          <Panel title="Quote-line breakdown" description={`${p.lines.length} lines · Σ lines reconciles to total (checked server-side)`} bodyClassName="p-0">
            <div className="max-h-[460px] overflow-y-auto">
              <table className="w-full text-[12.5px]">
                <thead className="sticky top-0 bg-card">
                  <tr className="border-b border-border text-left text-[11px] text-muted-foreground">
                    <th className="px-4 py-2 font-medium">#</th><th className="px-2 py-2 font-medium">Description</th><th className="px-2 py-2 font-medium">Category</th>
                    <th className="px-2 py-2 text-right font-medium">Qty</th><th className="px-2 py-2 text-right font-medium">Unit</th><th className="px-4 py-2 text-right font-medium">Total</th>
                  </tr>
                </thead>
                <tbody className="tabular">
                  {p.lines.map((l) => (
                    <tr key={l.line_number} className="border-b border-white/[0.04]">
                      <td className="px-4 py-2 text-muted-foreground">{l.line_number}</td>
                      <td className="px-2 py-2 text-slate-200">{l.description}{l.recurring && <Pill className="ml-1.5" tone="blue">recurring</Pill>}</td>
                      <td className="px-2 py-2 text-muted-foreground">{l.category}</td>
                      <td className="px-2 py-2 text-right text-slate-300">{Number(l.quantity)}</td>
                      <td className="px-2 py-2 text-right text-slate-300">{usd(l.unit_price, 2)}</td>
                      <td className={cn("px-4 py-2 text-right", Number(l.line_total) < 0 ? "text-emerald-300" : "text-white")}>{usd(l.line_total, 2)}</td>
                    </tr>
                  ))}
                  <tr className="bg-white/[0.03] font-semibold">
                    <td colSpan={5} className="px-4 py-2.5 text-right text-white">Total</td>
                    <td className="px-4 py-2.5 text-right text-white">{usd(t.total, 2)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  )
}
