"use client"

import { useQuery } from "@tanstack/react-query"
import { Building2 } from "lucide-react"
import { api } from "@/lib/api"
import { usd } from "@/lib/format"
import { Empty, Loading, PageHeader, Panel } from "@/components/common/layout"
import { LinkButton } from "@/components/common/link-button"
import { Pill } from "@/components/common/status"

export default function OpportunitiesPage() {
  const q = useQuery({ queryKey: ["opportunities"], queryFn: api.opportunities })
  if (q.isLoading) return <Loading label="Loading opportunities" />
  if (!q.data?.length) return <Empty icon={Building2} title="No opportunities" />
  return (
    <div>
      <PageHeader eyebrow="CRM view" title="Opportunities" description="Account → Opportunity → RFP → Sites → Quote → Proposal. Opportunities marked synthetic history are illustrative seed data; values on live opportunities come from approved quotes." />
      <Panel bodyClassName="p-0">
        <table className="w-full text-[13px]">
          <thead><tr className="border-b border-border text-left text-[11px] text-muted-foreground">
            <th className="px-4 py-2.5 font-medium">Opportunity</th><th className="px-2 py-2.5 font-medium">Account</th><th className="px-2 py-2.5 font-medium">Stage</th>
            <th className="px-2 py-2.5 text-right font-medium">Value</th><th className="px-2 py-2.5 font-medium">Close</th><th className="px-2 py-2.5 font-medium">Source</th><th className="px-4 py-2.5" /></tr></thead>
          <tbody>
            {q.data.map((o) => (
              <tr key={o.id} className="border-b border-white/[0.04]">
                <td className="px-4 py-3 text-white">{o.name}<div className="font-mono text-[11px] text-muted-foreground">{o.id}</div></td>
                <td className="px-2 py-3 text-slate-300">{o.account_name}</td>
                <td className="px-2 py-3"><Pill tone={o.stage.startsWith("Closed") ? "success" : o.stage === "Proposal Submitted" ? "info" : "neutral"}>{o.stage}</Pill></td>
                <td className="px-2 py-3 text-right text-white tabular">{o.value_usd ? usd(o.value_usd) : <span className="text-muted-foreground">calculated after pricing</span>}</td>
                <td className="px-2 py-3 text-slate-300">{o.close_date}</td>
                <td className="px-2 py-3">{o.is_synthetic_history ? <Pill tone="warning">Synthetic history</Pill> : <Pill tone="info">Live demo</Pill>}</td>
                <td className="px-4 py-3 text-right">{o.sample_key && <LinkButton size="sm" variant="outline" href="/rfp">Process RFP</LinkButton>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  )
}
