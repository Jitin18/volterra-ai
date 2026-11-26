"use client"

import { useParams } from "next/navigation"
import { useEffect, useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { Award, Ban, Check, CheckCircle2, Clock, Layers, Minus, Plus, RefreshCcw, Sparkles, Zap } from "lucide-react"
import { api } from "@/lib/api"
import type { ConfigOption } from "@/lib/types"
import { num, usd } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Loading, Meter, PageHeader, Panel, Stat } from "@/components/common/layout"
import { FeasibilityBadge, Pill } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { ApprovalDialog } from "@/features/approval-dialog"

const ACCENT: Record<string, string> = { cost_optimized: "#199e70", balanced: "#22d3ee", performance: "#3987e5" }

function OptionCard({ o, selected, onSelect, editable }: { o: ConfigOption; selected: boolean; onSelect: () => void; editable: boolean }) {
  const util = o.grid_utilization_pct
  const sim = o.simulation
  return (
    <motion.div
      layout
      whileHover={{ y: -3 }}
      onClick={editable ? onSelect : undefined}
      className={cn(
        "relative flex flex-col overflow-hidden rounded-xl border bg-card/80 transition-colors",
        editable && "cursor-pointer",
        selected ? "border-cyan-400/70 glow-brand" : o.is_recommended ? "border-cyan-400/30" : "border-border hover:border-white/20",
      )}
    >
      <div className="h-1" style={{ background: ACCENT[o.option_key] }} />
      <div className="flex flex-1 flex-col p-5">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="text-[11px] font-medium tracking-[0.1em] text-muted-foreground uppercase">{o.option_label}</div>
            <div className="mt-1 text-[17px] font-semibold text-white">{o.num_chargers} × {o.product.name}</div>
          </div>
          <div className="flex flex-col items-end gap-1">
            {o.is_recommended && <Pill tone="info" icon={Award}>Recommended</Pill>}
            {o.revision > 0 && <Pill tone="warning" icon={RefreshCcw}>Rev {o.revision}</Pill>}
          </div>
        </div>
        <div className="mt-4 text-3xl font-semibold tracking-tight text-white tabular">{usd(o.capex)}</div>
        <div className="text-[11px] text-muted-foreground">hardware + installation estimate · {usd(o.annual_maintenance_cost)}/yr maintenance</div>

        <div className="mt-4 grid grid-cols-3 gap-3 border-y border-border py-3">
          <Stat label="Connectors" value={o.num_connectors} />
          <Stat label="Installed" value={`${num(o.total_power_kw)} kW`} />
          <Stat label="Per port" value={`${o.product.per_connector_max_kw} kW`} />
        </div>

        <div className="mt-3 space-y-3">
          <div>
            <div className="flex justify-between text-xs"><span className="text-muted-foreground">Peak grid utilization</span><span className="text-white tabular">{num(o.peak_grid_load_kw)} / {o.grid_capacity_kw ? num(o.grid_capacity_kw) : "?"} kW</span></div>
            <Meter className="mt-1.5" value={util} tone={util > 99 ? "warning" : "brand"} />
          </div>
          <div className="flex items-center justify-between text-xs">
            <span className="text-muted-foreground">Charging feasibility</span>
            <FeasibilityBadge status={o.feasibility_status} />
          </div>
          <div className="flex items-center justify-between text-xs">
            <span className="text-muted-foreground">Demand served (simulation)</span>
            <span className="text-white tabular">{sim.completed}/{sim.vehicles} · {num(sim.energy_delivered_kwh)} kWh</span>
          </div>
          {sim.fleet_ready && (
            <div className="flex items-center justify-between text-xs">
              <span className="flex items-center gap-1 text-muted-foreground"><Clock className="size-3" />Ready by / worst margin</span>
              <span className="text-white tabular">{sim.fleet_ready} · {sim.min_margin_min} min</span>
            </div>
          )}
          {o.requires_load_management && <Pill tone="warning" icon={Zap}>Load-managed: import capped at {num(o.grid_capacity_kw)} kW</Pill>}
        </div>

        <ul className="mt-4 space-y-1.5 text-[12.5px]">
          {o.advantages.map((a) => <li key={a} className="flex gap-1.5 text-emerald-200/90"><Plus className="mt-0.5 size-3.5 shrink-0 text-emerald-400" />{a}</li>)}
          {o.tradeoffs.map((t) => <li key={t} className="flex gap-1.5 text-amber-100/85"><Minus className="mt-0.5 size-3.5 shrink-0 text-amber-400" />{t}</li>)}
        </ul>
        <p className="mt-4 border-t border-border pt-3 text-[11.5px] leading-relaxed text-muted-foreground">
          {o.rationale}
          <span className="mt-1 block text-[10.5px] text-muted-foreground/70">{o.rationale_source === "deterministic_template" ? "Rationale: deterministic template from computed metrics" : `Rationale: ${o.rationale_source} (numbers verified)`}</span>
        </p>
        {editable && (
          <Button className="mt-4 w-full" variant={selected ? "default" : "outline"} onClick={(e) => { e.stopPropagation(); onSelect() }}>
            {selected ? <><Check className="size-4" />Selected</> : "Select this option"}
          </Button>
        )}
        {!editable && o.is_selected && <Pill tone="success" icon={CheckCircle2} className="mt-4 justify-center py-1.5">Selected configuration</Pill>}
      </div>
    </motion.div>
  )
}

export default function ConfigurationsPage() {
  const { id } = useParams<{ id: string }>()
  const { workflow } = useWorkflow(id)
  const q = useQuery({ queryKey: ["wf", id, "configs"], queryFn: () => api.configurations(id) })
  const [siteIdx, setSiteIdx] = useState(0)
  const [selections, setSelections] = useState<Record<string, string>>({})
  const [confirm, setConfirm] = useState(false)
  const [hover, setHover] = useState<string | null>(null)
  const editable = workflow?.pending_checkpoint === "configuration_selection"

  useEffect(() => {
    if (!q.data) return
    const init: Record<string, string> = {}
    for (const s of q.data.sites) {
      const pick = s.options.find((o) => o.is_selected) ?? s.options.find((o) => o.is_recommended) ?? s.options[0]
      if (pick) init[s.site_id] = pick.id
    }
    // Seed editable local state from server data (server remains the source of truth).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setSelections(init)
  }, [q.data])

  const site = q.data?.sites[Math.min(siteIdx, (q.data?.sites.length ?? 1) - 1)]
  const chartOpt = site?.options.find((o) => o.id === (hover ?? selections[site.site_id])) ?? site?.options[0]
  const chartData = useMemo(() => chartOpt?.simulation.load_profile ?? [], [chartOpt])

  if (q.isLoading || !workflow) return <Loading label="Loading configurations" />
  if (!q.data?.sites.length || !site) return <Empty icon={Layers} title="No configurations yet">The Candidate Configuration Agent runs after blueprint matching.</Empty>

  const selectStrategy = (key: string) => {
    const next: Record<string, string> = {}
    for (const s of q.data!.sites) next[s.site_id] = (s.options.find((o) => o.option_key === key) ?? s.options.find((o) => o.is_recommended) ?? s.options[0]).id
    setSelections(next)
  }
  const chosen = q.data.sites.map((s) => s.options.find((o) => o.id === selections[s.site_id])).filter(Boolean) as ConfigOption[]
  const total = chosen.reduce((a, o) => a + Number(o.capex), 0)
  const excluded = site.options[0]?.excluded_products ?? []

  return (
    <div className="pb-24">
      <PageHeader
        eyebrow="Agent 3 · Constraint-based configuration"
        title="Configuration comparison"
        description={`${site.options[0]?.candidates_evaluated ?? 0} product × quantity candidates were simulated for ${site.site_name}; ${site.options[0]?.feasible_candidates ?? 0} met every vehicle's energy need. Three options are selected by cost, balance and readiness margin.`}
        actions={editable && (
          <>
            <Button variant="outline" onClick={() => selectStrategy("cost_optimized")}>All cost-optimized</Button>
            <Button variant="outline" onClick={() => selectStrategy("balanced")}><Sparkles className="size-4" />All balanced</Button>
          </>
        )}
      />

      <div className="mb-5 flex flex-wrap gap-2">
        {q.data.sites.map((s, i) => {
          const sel = s.options.find((o) => o.id === selections[s.site_id])
          return (
            <button
              key={s.site_id}
              onClick={() => setSiteIdx(i)}
              className={cn("rounded-lg border px-3.5 py-2 text-left transition-colors", i === siteIdx ? "border-cyan-400/50 bg-cyan-400/[0.07]" : "border-border hover:border-white/20")}
            >
              <div className="text-[13px] font-medium text-white">{s.site_name}</div>
              <div className="text-[11px] text-muted-foreground">{sel ? `${sel.option_label} · ${sel.num_chargers} × ${sel.product.name}` : "—"}</div>
            </button>
          )
        })}
      </div>

      <div className="grid gap-4 lg:grid-cols-3" onMouseLeave={() => setHover(null)}>
        {site.options.map((o) => (
          <div key={o.id} onMouseEnter={() => setHover(o.id)}>
            <OptionCard o={o} editable={editable} selected={selections[site.site_id] === o.id} onSelect={() => setSelections((p) => ({ ...p, [site.site_id]: o.id }))} />
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Panel title={`Simulated grid import — ${chartOpt?.option_label}`} description="Site import (kW) every 30 min from the vehicle-level schedule simulation; dashed line = available grid capacity. Hover a card to compare.">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="load" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0" stopColor="#3987e5" stopOpacity={0.45} />
                    <stop offset="1" stopColor="#3987e5" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(148,163,194,0.08)" vertical={false} />
                <XAxis dataKey="t" tick={{ fill: "#8b97b0", fontSize: 11 }} tickLine={false} axisLine={false} interval="preserveStartEnd" minTickGap={24} />
                <YAxis tick={{ fill: "#8b97b0", fontSize: 11 }} tickLine={false} axisLine={false} width={48} unit=" kW" />
                <Tooltip
                  contentStyle={{ background: "#0f1729", border: "1px solid rgba(148,163,194,0.2)", borderRadius: 8, fontSize: 12 }}
                  labelStyle={{ color: "#e6ebf5" }}
                  formatter={(v: number, n: string) => [n === "kw" ? `${num(v)} kW` : v, n === "kw" ? "Grid import" : n === "plugged" ? "Vehicles plugged" : "Queued"]}
                />
                {chartOpt?.grid_capacity_kw && (
                  <ReferenceLine y={chartOpt.grid_capacity_kw} stroke="#fbbf24" strokeDasharray="5 4" label={{ value: `Capacity ${num(chartOpt.grid_capacity_kw)} kW`, fill: "#fbbf24", fontSize: 11, position: "insideTopRight" }} />
                )}
                <Area type="stepAfter" dataKey="kw" stroke="#3987e5" strokeWidth={2} fill="url(#load)" isAnimationActive />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel title="Side-by-side comparison" bodyClassName="p-0">
          <table className="w-full text-[12.5px]">
            <thead>
              <tr className="border-b border-border text-left text-[11px] text-muted-foreground">
                <th className="px-4 py-2.5 font-medium">Metric</th>
                {site.options.map((o) => <th key={o.id} className="px-3 py-2.5 font-medium">{o.option_label}</th>)}
              </tr>
            </thead>
            <tbody className="tabular">
              {([
                ["Charger", (o: ConfigOption) => o.product.name],
                ["Chargers / connectors", (o: ConfigOption) => `${o.num_chargers} / ${o.num_connectors}`],
                ["Installed power", (o: ConfigOption) => `${num(o.total_power_kw)} kW`],
                ["Peak import", (o: ConfigOption) => `${num(o.peak_grid_load_kw)} kW`],
                ["Grid utilization", (o: ConfigOption) => `${o.grid_utilization_pct}%`],
                ["Load management", (o: ConfigOption) => (o.requires_load_management ? "Required" : "No")],
                ["Fleet ready", (o: ConfigOption) => o.simulation.fleet_ready ?? "—"],
                ["Worst-case margin", (o: ConfigOption) => (o.simulation.min_margin_min != null ? `${o.simulation.min_margin_min} min` : "—")],
                ["Connector utilization", (o: ConfigOption) => `${o.simulation.connector_utilization_pct}%`],
                ["Lead time", (o: ConfigOption) => `${o.product.lead_time_weeks} wks`],
                ["Hardware", (o: ConfigOption) => usd(o.hardware_cost)],
                ["Installation", (o: ConfigOption) => usd(o.installation_cost)],
                ["Capex", (o: ConfigOption) => usd(o.capex)],
              ] as const).map(([label, f]) => (
                <tr key={label} className="border-b border-white/[0.04] last:border-0">
                  <td className="px-4 py-2 text-muted-foreground">{label}</td>
                  {site.options.map((o) => <td key={o.id} className={cn("px-3 py-2 text-slate-200", selections[site.site_id] === o.id && "text-white font-medium")}>{f(o)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>

      {excluded.length > 0 && (
        <Panel className="mt-6" title={<span className="flex items-center gap-2"><Ban className="size-4 text-muted-foreground" />Products excluded by hard constraints</span>} description="The engine filters the catalog before searching; these never reach the option set.">
          <div className="grid gap-2 md:grid-cols-2">
            {excluded.map((e) => (
              <div key={e.product_id} className="rounded-lg border border-border px-3 py-2 text-[12.5px]">
                <span className="font-medium text-white">{e.name}</span>
                <span className="text-muted-foreground"> — {e.reasons.join("; ")}</span>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {editable && (
        <motion.div initial={{ y: 40, opacity: 0 }} animate={{ y: 0, opacity: 1 }} className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-background/85 backdrop-blur-xl lg:left-60">
          <div className="mx-auto flex max-w-[1480px] items-center justify-between gap-4 px-4 py-3 md:px-8">
            <div className="text-sm">
              <span className="text-muted-foreground">Selected across {chosen.length} site(s): </span>
              <span className="font-semibold text-white tabular">{usd(total)}</span>
              <span className="text-muted-foreground"> estimated capex (final pricing is computed by the pricing engine)</span>
            </div>
            <Button size="lg" onClick={() => setConfirm(true)} disabled={chosen.length !== q.data.sites.length}>
              <Check className="size-4" />Confirm selection & validate compliance
            </Button>
          </div>
        </motion.div>
      )}

      <ApprovalDialog
        open={confirm}
        onOpenChange={setConfirm}
        workflowId={id}
        title="Confirm configuration selection"
        description="The Compliance Validation Agent will evaluate each selected configuration against 20 deterministic rules. Mandatory failures route the workflow back to configuration."
        payload={{ checkpoint: "configuration_selection", decision: "select", selections }}
        confirmLabel="Confirm & validate"
      >
        <ul className="space-y-1 rounded-lg border border-border p-3 text-sm">
          {chosen.map((o) => <li key={o.id} className="flex justify-between gap-2"><span className="text-muted-foreground">{o.site_name}</span><span className="text-white">{o.option_label} · {o.num_chargers} × {o.product.name}</span></li>)}
        </ul>
      </ApprovalDialog>
    </div>
  )
}
