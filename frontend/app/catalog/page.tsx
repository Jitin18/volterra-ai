"use client"

import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"
import { usd } from "@/lib/format"
import { Loading, PageHeader, Panel } from "@/components/common/layout"
import { Pill } from "@/components/common/status"

export default function CatalogPage() {
  const q = useQuery({ queryKey: ["products", "charger"], queryFn: () => api.products("charger") })
  if (q.isLoading) return <Loading label="Loading catalog" />
  return (
    <div>
      <PageHeader eyebrow="Synthetic data" title="Product catalog" description="Fictional Volterra charger family. All specifications, certifications, lead times and prices are invented demonstration data and do not describe any real manufacturer's products." />
      <Panel bodyClassName="p-0 overflow-x-auto">
        <table className="w-full min-w-[1100px] text-[12.5px]">
          <thead><tr className="border-b border-border text-left text-[11px] text-muted-foreground">
            {["Product", "Category", "Power", "Connectors", "Per port", "Voltage", "OCPP", "Temp °C", "Warranty", "Lead", "Availability", "Unit price", "Install"].map((h) => <th key={h} className="px-3 py-2.5 font-medium">{h}</th>)}
          </tr></thead>
          <tbody className="tabular">
            {q.data?.map((p) => (
              <tr key={p.id} className="border-b border-white/[0.04]">
                <td className="px-3 py-2.5 text-white">{p.name}<div className="font-mono text-[10.5px] text-muted-foreground">{p.id}</div></td>
                <td className="px-3 py-2.5"><Pill tone={p.category === "AC" ? "success" : p.category === "HPC" ? "blue" : "info"}>{p.category}</Pill></td>
                <td className="px-3 py-2.5 text-slate-200">{p.rated_power_kw} kW</td>
                <td className="px-3 py-2.5 text-slate-300">{p.connectors} × {p.connector_types.join("/")}{p.power_sharing && <span className="text-muted-foreground"> · shared</span>}</td>
                <td className="px-3 py-2.5 text-slate-300">{p.per_connector_max_kw} kW</td>
                <td className="px-3 py-2.5 text-slate-300">{p.supported_voltages_v.join("/")} V</td>
                <td className="px-3 py-2.5 text-slate-300">{p.ocpp.join(", ")}</td>
                <td className="px-3 py-2.5 text-slate-300">{p.temp_min_c}…{p.temp_max_c}</td>
                <td className="px-3 py-2.5 text-slate-300">{p.warranty_years} yr</td>
                <td className="px-3 py-2.5 text-slate-300">{p.lead_time_weeks} wk</td>
                <td className="px-3 py-2.5"><Pill tone={p.availability === "Available" ? "success" : p.availability === "Limited" ? "warning" : "danger"}>{p.availability}</Pill></td>
                <td className="px-3 py-2.5 text-white">{usd(p.unit_price)}</td>
                <td className="px-3 py-2.5 text-slate-300">{usd(p.install_cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  )
}
