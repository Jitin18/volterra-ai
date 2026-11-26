"use client"

import { useParams } from "next/navigation"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { CheckCircle2, Download, Eye, FileCheck2, FileText, RefreshCcw, Rocket, XCircle } from "lucide-react"
import { api, proposalDownloadUrl } from "@/lib/api"
import { usd } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Loading, PageHeader, Panel } from "@/components/common/layout"
import { LinkButton } from "@/components/common/link-button"
import { Pill, RuleStatus } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { ApprovalDialog } from "@/features/approval-dialog"

const SECTIONS = [
  ["executive_summary", "Executive Summary"], ["customer_requirements", "Customer Requirements"], ["proposed_solution", "Proposed Charging Solution"],
  ["site_configurations", "Site-by-Site Configuration"], ["technical_specifications", "Technical Specifications"], ["infrastructure", "Infrastructure Considerations"],
  ["compliance", "Compliance Assessment"], ["commercial", "Commercial Quotation"], ["timeline", "Implementation Timeline"],
  ["assumptions", "Assumptions and Dependencies"], ["warranty_maintenance", "Warranty and Maintenance"], ["next_steps", "Next Steps"],
] as const

function H({ n, children }: { n: number; children: React.ReactNode }) {
  return <h2 className="mt-10 mb-3 border-b border-slate-200 pb-1.5 text-lg font-semibold text-slate-900">{n}. {children}</h2>
}
function T({ head, rows, right = [] }: { head: string[]; rows: React.ReactNode[][]; right?: number[] }) {
  return (
    <table className="my-3 w-full text-[12px]">
      <thead><tr className="bg-slate-800 text-left text-white">{head.map((h, i) => <th key={h} className={cn("px-2.5 py-1.5 font-medium", right.includes(i) && "text-right")}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i} className={cn("border-b border-slate-200", i % 2 && "bg-slate-50")}>{r.map((c, j) => <td key={j} className={cn("px-2.5 py-1.5 text-slate-700", right.includes(j) && "text-right tabular")}>{c}</td>)}</tr>)}</tbody>
    </table>
  )
}

function Document({ c, draft }: { c: Record<string, any>; draft: boolean }) {
  return (
    <div className="relative mx-auto max-w-[820px] overflow-hidden rounded-lg bg-white text-slate-800 shadow-[0_30px_80px_-20px_rgba(0,0,0,0.7)]">
      {draft && <div className="pointer-events-none absolute top-40 left-1/2 -translate-x-1/2 -rotate-[35deg] text-[120px] font-black text-red-500/[0.06]">DRAFT</div>}
      <div className="bg-[#0B1220] px-12 pt-12 pb-10 text-white">
        <div className="text-xs font-bold tracking-[0.2em] text-cyan-300">VOLTERRA AI</div>
        <div className="mt-10 h-1 w-24 bg-cyan-400" />
        <h1 className="mt-4 text-[26px] leading-tight font-bold">{c.cover.title}</h1>
        <p className="mt-2 text-slate-300">Prepared for {c.cover.customer} · {c.cover.industry}</p>
        <div className="mt-8 grid grid-cols-3 gap-4 text-xs">
          <div><div className="text-slate-500">QUOTE</div><div>{c.cover.quote_number} (v{c.cover.quote_version})</div></div>
          <div><div className="text-slate-500">DATE</div><div>{c.cover.date}</div></div>
          <div><div className="text-slate-500">STATUS</div><div>{draft ? "Draft — pending release" : "Released"}</div></div>
        </div>
        <p className="mt-8 text-[10.5px] text-slate-500">{c.cover.disclaimer}</p>
      </div>
      <div className="px-12 pb-14">
        <section id="executive_summary"><H n={1}>Executive Summary</H><p className="text-[13.5px] leading-relaxed">{c.executive_summary.text}</p>
          <p className="mt-1 text-[11px] text-slate-400">Source: {c.executive_summary.source.replace(/_/g, " ")}</p></section>
        <section id="customer_requirements"><H n={2}>Customer Requirements</H>
          <T head={["Site", "Location", "Demand", "Grid", "Connectors"]} rows={c.customer_requirements.sites.map((r: any) => [r.site, r.location, r.demand, r.grid, r.connectors])} />
          <T head={["Project requirement", "Value"]} rows={c.customer_requirements.project.map(([k, v]: [string, string]) => [k, v])} /></section>
        <section id="proposed_solution"><H n={3}>Proposed Charging Solution</H><p className="text-[13.5px]">{c.proposed_solution.text}</p></section>
        <section id="site_configurations"><H n={4}>Site-by-Site Configuration</H>
          <T head={["Site", "Option", "Charger", "Qty", "Conn.", "kW", "Peak / grid", "Site price"]} right={[3, 4, 5, 7]}
            rows={c.site_configurations.map((s: any) => [s.site, s.option, s.product, s.chargers, s.connectors, s.power_kw.toLocaleString(), `${Math.round(s.peak_kw)} / ${s.grid_kw ?? "?"} kW`, usd(s.site_quote_total)])} />
          {c.site_configurations.map((s: any) => <p key={s.site} className="mb-1 text-[11.5px] text-slate-500"><b className="text-slate-700">{s.site}:</b> {s.rationale}</p>)}</section>
        <section id="technical_specifications"><H n={5}>Technical Specifications</H>
          <T head={["Product", "Power", "Connectors", "Per port", "OCPP", "Temp °C", "Warranty", "Lead"]}
            rows={c.technical_specifications.map((t: any) => [t.name, `${t.rated_power_kw} kW`, `${t.connectors} × ${t.connector_types.join("/")}`, `${t.per_connector_max_kw} kW`, t.ocpp.join(", "), `${t.temp_min_c}…${t.temp_max_c}`, `${t.warranty_years} yr`, `${t.lead_time_weeks} wk`])} />
          <p className="text-[11px] text-slate-400">Specifications reproduced from the synthetic catalog.</p></section>
        <section id="infrastructure"><H n={6}>Infrastructure Considerations</H>
          {c.infrastructure.map((i: any) => <div key={i.site} className="mb-3"><div className="text-[13px] font-semibold">{i.site} — compatibility {i.score}/100</div>
            <ul className="ml-4 list-disc text-[12px] text-slate-600">{i.warnings.map((w: string) => <li key={w}>{w}</li>)}</ul></div>)}</section>
        <section id="compliance"><H n={7}>Compliance Assessment</H>
          <T head={["Site", "Passed", "Review", "Mandatory failed", "Preferences unmet"]} right={[1, 2, 3, 4]} rows={c.compliance.sites.map((s: any) => [s.site, s.passed, s.review, s.failed, s.preference_unmet])} />
          {c.compliance.pending_validations.length > 0 && <><div className="mt-2 text-[12px] font-semibold">Pending validations</div><ul className="ml-4 list-disc text-[12px] text-slate-600">{c.compliance.pending_validations.map((p: string) => <li key={p}>{p}</li>)}</ul></>}
          <p className="mt-2 text-[11px] text-slate-400">{c.compliance.note}</p></section>
        <section id="commercial"><H n={8}>Commercial Quotation</H>
          <T head={["#", "Description", "Qty", "Unit", "Total"]} right={[2, 3, 4]} rows={c.commercial.lines.map((l: any) => [l.n, l.description, Number(l.qty), usd(l.unit, 2), usd(l.total, 2)])} />
          <div className="ml-auto w-72 space-y-1 text-[13px] tabular">
            <div className="flex justify-between"><span>Subtotal</span><span>{usd(c.commercial.subtotal, 2)}</span></div>
            <div className="flex justify-between"><span>Discount ({c.commercial.discount_pct}%)</span><span>−{usd(c.commercial.discount_amount, 2)}</span></div>
            <div className="flex justify-between border-t-2 border-cyan-600 pt-1 font-bold"><span>TOTAL</span><span>{usd(c.commercial.total, 2)}</span></div>
          </div></section>
        <section id="timeline"><H n={9}>Implementation Timeline</H>
          <T head={["Phase", "Start", "End"]} rows={c.timeline.phases.map((p: any) => [p.phase, p.start, p.end])} />
          <p className="text-[11.5px] text-slate-500">Estimated completion {c.timeline.estimated_completion}{c.timeline.rfp_target ? ` vs RFP target ${c.timeline.rfp_target}` : ""}. {c.timeline.note}</p></section>
        <section id="assumptions"><H n={10}>Assumptions and Dependencies</H><ul className="ml-4 list-disc space-y-0.5 text-[12px] text-slate-600">{c.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul></section>
        <section id="warranty_maintenance"><H n={11}>Warranty and Maintenance</H>
          <T head={["Product", "Base", "Extension", "Total"]} rows={c.warranty_maintenance.warranty.map((w: any) => [w.product, `${w.base_warranty_years} yr`, `+${w.extension_years} yr`, `${w.total_years} yr`])} />
          <p className="text-[12.5px]">Service plan: {c.warranty_maintenance.service_plan}. Annual recurring services: {usd(c.warranty_maintenance.annual_recurring, 2)}.</p></section>
        <section id="next_steps"><H n={12}>Next Steps</H><ol className="ml-4 list-decimal space-y-0.5 text-[12.5px]">{c.next_steps.map((n: string) => <li key={n}>{n}</li>)}</ol></section>
      </div>
    </div>
  )
}

export default function ProposalPage() {
  const { id } = useParams<{ id: string }>()
  const { workflow } = useWorkflow(id)
  const prop = useQuery({ queryKey: ["wf", id, "proposal"], queryFn: () => api.proposal(id) })
  const [dialog, setDialog] = useState<null | "approve" | "regenerate">(null)
  const [pdf, setPdf] = useState(false)

  if (prop.isLoading || !workflow) return <Loading label="Loading proposal" />
  const p = prop.data
  if (!p) return <Empty icon={FileText} title="No proposal yet">The Proposal Generation Agent runs after the commercial quotation is approved.</Empty>
  const pending = workflow.pending_checkpoint === "proposal_release"
  const draft = p.status !== "Released"

  return (
    <div>
      <PageHeader
        eyebrow="Agent 7 · Proposal generation"
        title="Proposal studio"
        description="Generated only from the approved quote, selected configurations, compliance results and catalog — the single source of truth. Gaps appear as assumptions or pending validations."
        actions={
          <>
            <Button variant="outline" onClick={() => setPdf((v) => !v)}><Eye className="size-4" />{pdf ? "Document view" : "PDF view"}</Button>
            <LinkButton variant="outline" href={proposalDownloadUrl(p.id)} external><Download className="size-4" />Download PDF</LinkButton>
            {pending && <Button variant="outline" onClick={() => setDialog("regenerate")}><RefreshCcw className="size-4" />Regenerate draft</Button>}
            {pending && <Button onClick={() => setDialog("approve")} disabled={!p.consistency_check.passed}><Rocket className="size-4" />Generate Final Proposal</Button>}
          </>
        }
      />
      <div className="grid gap-6 xl:grid-cols-[260px_minmax(0,1fr)_300px]">
        <Panel title="Sections" bodyClassName="p-2" className="xl:sticky xl:top-20 xl:self-start">
          <a href="#" className="block rounded-md px-2.5 py-1.5 text-[13px] text-slate-300 hover:bg-white/[0.04]">0. Cover page</a>
          {SECTIONS.map(([k, l], i) => (
            <a key={k} href={`#${k}`} className="flex items-center justify-between rounded-md px-2.5 py-1.5 text-[13px] text-slate-300 hover:bg-white/[0.04]">
              {i + 1}. {l}{p.content[k] ? <CheckCircle2 className="size-3.5 text-emerald-400" /> : <XCircle className="size-3.5 text-red-400" />}
            </a>
          ))}
        </Panel>
        <div>{pdf ? <iframe src={proposalDownloadUrl(p.id)} className="h-[1100px] w-full rounded-lg border border-border bg-white" title="Proposal PDF" /> : <Document c={p.content} draft={draft} />}</div>
        <div className="space-y-6 xl:sticky xl:top-20 xl:self-start">
          <Panel title="Status">
            <div className="space-y-2 text-sm">
              <div className="flex justify-between"><span className="text-muted-foreground">Version</span><span className="text-white">v{p.version}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Status</span><Pill tone={draft ? "warning" : "success"} icon={draft ? FileText : FileCheck2}>{p.status}</Pill></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Total</span><span className="text-white tabular">{usd(p.content.commercial.total, 2)}</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Summary</span><span className="text-slate-300">{p.generated_by.replace(/_/g, " ")}</span></div>
            </div>
          </Panel>
          <Panel title="Consistency checks" description="Automated before release; failures block approval">
            <ul className="space-y-2.5">
              {p.consistency_check.checks.map((c) => (
                <li key={c.check} className="text-[12.5px]">
                  <div className="flex items-center justify-between gap-2"><span className="text-white">{c.check.replace(/_/g, " ")}</span><RuleStatus status={c.passed ? "PASS" : "FAIL"} /></div>
                  <div className="text-[11px] text-muted-foreground">{c.detail}</div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
      <ApprovalDialog open={dialog === "approve"} onOpenChange={(o) => !o && setDialog(null)} workflowId={id} title="Release customer-facing proposal"
        description="Renders the final PDF (no draft watermark), marks the proposal Released and the opportunity Proposal Submitted." payload={{ checkpoint: "proposal_release", decision: "approve" }}
        defaultRole="director" confirmLabel="Approve & generate final" />
      <ApprovalDialog open={dialog === "regenerate"} onOpenChange={(o) => !o && setDialog(null)} workflowId={id} title="Regenerate draft"
        description="Routes back to the Proposal Generation Agent to rebuild the draft from current approved data." payload={{ checkpoint: "proposal_release", decision: "regenerate" }} confirmLabel="Regenerate" />
    </div>
  )
}
