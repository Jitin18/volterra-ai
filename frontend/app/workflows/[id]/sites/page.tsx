"use client"

import { useParams } from "next/navigation"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { AlertTriangle, Building, Cable, CheckCircle2, CircleHelp, MapPin, ShieldAlert, Thermometer, Wifi } from "lucide-react"
import { api } from "@/lib/api"
import { num, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { Empty, Loading, Meter, PageHeader, Panel, Stat } from "@/components/common/layout"
import { Pill } from "@/components/common/status"
import { SiteLayout } from "@/features/site-layout"

function scoreTone(s: number) {
  return s >= 80 ? "text-emerald-300" : s >= 60 ? "text-amber-300" : "text-red-300"
}

export default function SitesPage() {
  const { id } = useParams<{ id: string }>()
  const sites = useQuery({ queryKey: ["wf", id, "sites"], queryFn: () => api.sites(id) })
  const [sel, setSel] = useState(0)
  if (sites.isLoading) return <Loading label="Loading site intelligence" />
  const list = (sites.data ?? []).filter((s) => s.assessment)
  if (!list.length) return <Empty icon={MapPin} title="Blueprint matching has not run yet">Approve the extracted requirements to start the Blueprint Matching Agent.</Empty>
  const site = list[Math.min(sel, list.length - 1)]
  const a = site.assessment!
  const m = site.model ?? {}
  const util = a.capacity_utilization_pct
  const peakUtil = a.grid_capacity_kw ? (a.peak_demand_estimate_kw / a.grid_capacity_kw) * 100 : null

  return (
    <div>
      <PageHeader
        eyebrow="Agent 2 · Blueprint matching"
        title="Site intelligence"
        description="Each RFP site is matched to a structured blueprint record and screened for grid, bay and installation constraints. Planning-level screen only — not a substitute for site surveys or licensed electrical engineering."
      />
      <div className="mb-6 grid gap-3 md:grid-cols-3">
        {list.map((s, i) => (
          <motion.button
            key={s.id}
            whileHover={{ y: -2 }}
            onClick={() => setSel(i)}
            className={cn("rounded-xl border bg-card/70 p-4 text-left transition-colors", i === sel ? "border-cyan-400/50 glow-brand" : "border-border hover:border-white/20")}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-white">{s.name}</div>
                <div className="text-xs text-muted-foreground">{s.location} · {s.site_type === "public" ? "Public charging" : "Fleet depot"}</div>
              </div>
              <div className={cn("text-xl font-semibold tabular", scoreTone(s.assessment!.compatibility_score))}>{s.assessment!.compatibility_score}</div>
            </div>
            <div className="mt-3 flex items-center justify-between text-[11px] text-muted-foreground">
              <span>Avg demand vs capacity</span>
              <span className="tabular">{pct(s.assessment!.capacity_utilization_pct)}</span>
            </div>
            <Meter className="mt-1" value={s.assessment!.capacity_utilization_pct ?? 0} tone={(s.assessment!.capacity_utilization_pct ?? 0) > 90 ? "danger" : (s.assessment!.capacity_utilization_pct ?? 0) > 70 ? "warning" : "brand"} />
          </motion.button>
        ))}
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          <Panel
            title={`${site.name} — schematic layout`}
            description={site.placement ? `${site.placement.selected ? "Selected" : "Recommended"} option: ${site.placement.num_chargers} chargers / ${site.placement.num_connectors} connectors (${site.placement.option_label})${site.placement.load_management ? " · load-managed" : ""}` : "Charger placement appears after configuration"}
            actions={<Pill tone="warning">Illustrative, generated from data</Pill>}
          >
            <SiteLayout site={site} />
          </Panel>

          <Panel title="Electrical capacity">
            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <div className="flex justify-between text-xs"><span className="text-muted-foreground">Average charging demand</span><span className="text-white tabular">{num(a.avg_demand_kw)} kW / {a.grid_capacity_kw ? `${num(a.grid_capacity_kw)} kW` : "unknown"}</span></div>
                <Meter className="mt-2 h-2" value={util ?? 0} tone={(util ?? 0) > 90 ? "danger" : (util ?? 0) > 70 ? "warning" : "success"} />
                <div className="mt-1 text-[11px] text-muted-foreground">{pct(util)} of available capacity over a {a.charging_window_hours} h window (incl. 5% losses)</div>
              </div>
              <div>
                <div className="flex justify-between text-xs"><span className="text-muted-foreground">Unmanaged peak estimate</span><span className="text-white tabular">{num(a.peak_demand_estimate_kw)} kW</span></div>
                <Meter className="mt-2 h-2" value={Math.min(peakUtil ?? 0, 100)} tone={(peakUtil ?? 0) > 100 ? "danger" : "brand"} />
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {peakUtil != null ? `${pct(peakUtil)} of capacity if all ${a.required_connectors} required connectors draw at full rate` : "Capacity unknown"}
                </div>
              </div>
            </div>
            <div className="mt-5 grid grid-cols-2 gap-4 md:grid-cols-4">
              <Stat label="Grid capacity" value={a.grid_capacity_kw ? `${num(a.grid_capacity_kw)} kW` : "Missing"} sub={a.grid_capacity_source.replace(/_/g, " ")} />
              <Stat label="Energy demand" value={`${num(a.energy_demand_kwh)} kWh`} sub={site.site_type === "public" ? "peak window" : "per night"} />
              <Stat label="Parking bays" value={a.parking_bays ?? "—"} sub={`${a.required_connectors} connectors required`} />
              <Stat label="Feasible categories" value={a.feasible_categories.join(", ") || "None"} sub={`${a.eligible_products.length} eligible products`} />
            </div>
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel title="Site profile">
            <div className="grid grid-cols-2 gap-4">
              <Stat label="Location" value={<span className="flex items-center gap-1"><MapPin className="size-3.5 text-muted-foreground" />{site.location}</span>} />
              <Stat label="Blueprint" value={site.blueprint?.id ?? "None"} sub={`match ${Math.round(a.match_confidence * 100)}%`} />
              {site.site_type === "depot" ? (
                <>
                  <Stat label="Fleet size" value={`${m.fleet_size ?? "—"} vehicles`} sub={`${m.daily_energy_kwh ?? "—"} kWh / vehicle / day`} />
                  <Stat label="Charging window" value={`${m.arrival_window ?? "?"} → ${m.departure_window ?? "?"}`} sub={m.rotation_allowed ? "vehicle rotation permitted" : "no rotation — 1 connector per vehicle"} />
                </>
              ) : (
                <>
                  <Stat label="Ports required" value={`${m.min_ports} × ≥${m.min_power_per_port_kw} kW`} />
                  <Stat label="Peak demand" value={`${m.peak_hour_sessions} sessions/h`} sub={`${m.session_energy_kwh} kWh · ${m.dwell_minutes} min dwell`} />
                </>
              )}
              <Stat label="Supply" value={`${site.blueprint?.supported_voltage_v ?? m.supply_voltage_v} V`} sub={site.blueprint?.transformer_kva ? `${site.blueprint.transformer_kva} kVA transformer` : "new transformer"} />
              <Stat label="Climate" value={<span className="flex items-center gap-1"><Thermometer className="size-3.5 text-muted-foreground" />{m.temp_min_c}° to {m.temp_max_c}°C</span>} />
              <Stat label="Network" value={<span className="flex items-center gap-1"><Wifi className="size-3.5 text-muted-foreground" />{site.blueprint?.network_availability.join(", ")}</span>} />
              <Stat label="Max footprint" value={`${site.blueprint?.max_charger_footprint_m2} m²`} sub={`labor factor ×${site.blueprint?.labor_cost_factor}`} />
            </div>
          </Panel>

          <Panel title={<span className="flex items-center gap-2"><ShieldAlert className="size-4 text-amber-300" />Infrastructure warnings</span>} description={`${a.warnings.length} findings`}>
            <ul className="space-y-2">
              {a.warnings.map((w, i) => (
                <li key={i} className="flex gap-2 text-[13px] text-slate-300"><AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-300" />{w}</li>
              ))}
              {!a.warnings.length && <li className="flex gap-2 text-sm text-emerald-300"><CheckCircle2 className="size-4" />No infrastructure warnings</li>}
            </ul>
          </Panel>

          {(a.missing_information.length > 0 || a.assumptions.length > 0) && (
            <Panel title={<span className="flex items-center gap-2"><CircleHelp className="size-4 text-red-300" />Missing information & assumptions</span>}>
              <ul className="space-y-1.5 text-[13px]">
                {a.missing_information.map((x, i) => <li key={`m${i}`} className="text-red-200/90">• Missing: {x}</li>)}
                {a.assumptions.map((x, i) => <li key={`a${i}`} className="text-slate-300">• Assumption: {x}</li>)}
              </ul>
            </Panel>
          )}

          <Panel title="Recommended next steps">
            <ol className="space-y-2">
              {a.next_steps.map((s, i) => (
                <li key={i} className="flex gap-2.5 text-[13px] text-slate-300">
                  <span className="grid size-5 shrink-0 place-items-center rounded-full bg-white/[0.06] text-[10px] text-white">{i + 1}</span>{s}
                </li>
              ))}
            </ol>
            {site.blueprint && (
              <div className="mt-4 space-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
                {site.blueprint.existing_infrastructure.map((x) => <div key={x} className="flex gap-1.5"><Cable className="mt-0.5 size-3" />{x}</div>)}
                {site.blueprint.permitting_assumptions.map((x) => <div key={x} className="flex gap-1.5"><Building className="mt-0.5 size-3" />{x}</div>)}
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  )
}
