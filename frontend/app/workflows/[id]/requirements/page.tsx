"use client"

import { useParams } from "next/navigation"
import { useMemo, useRef, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { AlertTriangle, Check, CheckCheck, FileText, HelpCircle, Pencil, RotateCcw, X } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import type { Requirement } from "@/lib/types"
import { cn } from "@/lib/utils"
import { useWorkflow } from "@/hooks/use-workflow"
import { Empty, Loading, PageHeader, Panel } from "@/components/common/layout"
import { Pill, ReqStatus } from "@/components/common/status"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ApprovalDialog } from "@/features/approval-dialog"

const CATEGORIES = ["Business", "Technical", "Site", "Commercial", "Compliance"] as const

function parseEdit(original: unknown, text: string): unknown {
  const t = text.trim()
  if (t === "") return null
  if (typeof original === "number" || (original === null && /^-?\d+(\.\d+)?$/.test(t.replace(/,/g, "")))) {
    const n = Number(t.replace(/,/g, "").replace(/[^\d.-]/g, ""))
    return Number.isFinite(n) ? n : t
  }
  if (typeof original === "boolean") return /^(y|yes|true|permitted)/i.test(t)
  if (Array.isArray(original)) return t.split(",").map((x) => x.trim()).filter(Boolean)
  return t
}

function editText(r: Requirement) {
  if (r.value === null || r.value === undefined) return ""
  if (Array.isArray(r.value)) return r.value.join(", ")
  if (typeof r.value === "boolean") return r.value ? "Yes" : "No"
  return String(r.value)
}

function ReqRow({ r, editable, active, onFocus, wfId }: { r: Requirement; editable: boolean; active: boolean; onFocus: () => void; wfId: string }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(editText(r))
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: () => api.editRequirement(wfId, r.id, { value: parseEdit(r.value, text), edited_by: "Demo User" }),
    onSuccess: () => {
      setEditing(false)
      qc.invalidateQueries({ queryKey: ["wf", wfId, "requirements"] })
      toast.success(`${r.label} updated`)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const conf = Math.round(r.confidence * 100)
  return (
    <div
      onClick={onFocus}
      className={cn(
        "group cursor-pointer rounded-lg border px-3 py-2.5 transition-colors",
        active ? "border-cyan-400/40 bg-cyan-400/[0.05]" : "border-transparent hover:border-white/10 hover:bg-white/[0.02]",
        r.status === "MISSING" && "border-red-400/20 bg-red-400/[0.04]",
        r.status === "AMBIGUOUS" && !active && "border-amber-400/20 bg-amber-400/[0.03]",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[13px] font-medium text-white">{r.label}</span>
            {!r.mandatory && <Pill>Preference</Pill>}
          </div>
          {editing ? (
            <div className="mt-1.5 flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
              <Input autoFocus value={text} onChange={(e) => setText(e.target.value)} className="h-7 text-sm" onKeyDown={(e) => e.key === "Enter" && save.mutate()} />
              <Button size="icon-sm" onClick={() => save.mutate()} disabled={save.isPending}><Check /></Button>
              <Button size="icon-sm" variant="ghost" onClick={() => setEditing(false)}><X /></Button>
            </div>
          ) : (
            <div className={cn("mt-0.5 text-sm tabular", r.value === null ? "text-red-300 italic" : "text-slate-200")}>
              {r.display_value ?? "Not provided in RFP"}
            </div>
          )}
          {r.clarification_question && (
            <div className="mt-1.5 flex gap-1.5 text-xs text-amber-200/90"><HelpCircle className="mt-0.5 size-3.5 shrink-0" />{r.clarification_question}</div>
          )}
          {r.notes && <div className="mt-1 text-[11px] text-muted-foreground">{r.notes}</div>}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <ReqStatus status={r.status} />
          <div className="flex items-center gap-1.5 text-[10.5px] text-muted-foreground tabular">
            <span className="h-1 w-10 overflow-hidden rounded-full bg-white/10">
              <span className={cn("block h-full rounded-full", conf >= 85 ? "bg-emerald-400" : conf >= 65 ? "bg-amber-400" : "bg-red-400")} style={{ width: `${conf}%` }} />
            </span>
            {conf}%
          </div>
          <div className="text-[10.5px] text-muted-foreground">{r.source_page ? `p.${r.source_page}` : "no source"}</div>
          {editable && !editing && (
            <button onClick={(e) => { e.stopPropagation(); setEditing(true) }} className="text-[11px] text-brand opacity-0 transition-opacity group-hover:opacity-100 hover:underline">
              <Pencil className="mr-0.5 inline size-3" />Edit
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

function HighlightedPage({ text, reqs, activeId, onPick }: { text: string; reqs: Requirement[]; activeId: string | null; onPick: (id: string) => void }) {
  const spans = useMemo(() => {
    const seen = new Map<string, { start: number; end: number; ids: string[]; missing: boolean }>()
    for (const r of reqs) {
      if (r.span_start == null || r.span_end == null) continue
      const k = `${r.span_start}-${r.span_end}`
      const s = seen.get(k) ?? { start: r.span_start, end: r.span_end, ids: [], missing: false }
      s.ids.push(r.id)
      s.missing ||= r.status === "MISSING"
      seen.set(k, s)
    }
    return [...seen.values()].sort((a, b) => a.start - b.start).filter((s, i, arr) => i === 0 || s.start >= arr[i - 1].end)
  }, [reqs])
  const parts: React.ReactNode[] = []
  let pos = 0
  spans.forEach((s, i) => {
    if (s.start > pos) parts.push(text.slice(pos, s.start))
    const active = activeId != null && s.ids.includes(activeId)
    parts.push(
      <span
        key={i}
        id={`span-${s.ids[0]}`}
        data-ids={s.ids.join(" ")}
        onClick={() => onPick(s.ids[0])}
        className={cn("cursor-pointer transition-colors", s.missing ? "hl-missing" : "hl-span", active && "hl-span-active ring-1 ring-cyan-300/60")}
      >
        {text.slice(s.start, s.end)}
      </span>,
    )
    pos = s.end
  })
  parts.push(text.slice(pos))
  return <pre className="font-sans text-[12.5px] leading-[1.75] whitespace-pre-wrap text-slate-300">{parts}</pre>
}

export default function RequirementsPage() {
  const { id } = useParams<{ id: string }>()
  const { workflow } = useWorkflow(id)
  const reqs = useQuery({ queryKey: ["wf", id, "requirements"], queryFn: () => api.requirements(id) })
  const doc = useQuery({ queryKey: ["doc", workflow?.rfp_id], queryFn: () => api.document(workflow!.rfp_id), enabled: !!workflow })
  const sites = useQuery({ queryKey: ["wf", id, "sites"], queryFn: () => api.sites(id) })
  const [siteFilter, setSiteFilter] = useState<string>("all")
  const [active, setActive] = useState<string | null>(null)
  const [dialog, setDialog] = useState<null | "approve" | "re_extract">(null)
  const docRef = useRef<HTMLDivElement>(null)

  if (!workflow || reqs.isLoading) return <Loading label="Loading requirements" />
  const list = reqs.data ?? []
  if (!list.length) return <Empty icon={FileText} title="Requirements not extracted yet">The extraction agent is still running. This page updates automatically.</Empty>

  const siteNames = new Map((sites.data ?? []).map((s) => [s.id, s.name]))
  const editable = workflow.pending_checkpoint === "requirements_review"
  const filtered = list.filter((r) => siteFilter === "all" || (siteFilter === "project" ? r.site_id === null : r.site_id === siteFilter))
  const missing = list.filter((r) => r.status === "MISSING").length
  const ambiguous = list.filter((r) => r.status === "AMBIGUOUS").length
  const method = list[0]?.extraction_method

  const focus = (rid: string) => {
    setActive(rid)
    const el = document.querySelector(`[data-ids~="${rid}"]`)
    el?.scrollIntoView({ behavior: "smooth", block: "center" })
  }

  return (
    <div>
      <PageHeader
        eyebrow="Agent 1 · Requirement extraction"
        title="Requirement review"
        description={
          <>
            {list.length - missing} values extracted from <span className="text-white">{doc.data?.filename}</span> with page-level provenance
            via {method === "llm" ? "LLM extraction (quotes verified)" : "deterministic rule-based extraction (mock mode — no LLM)"}.
            Review, correct, then approve to continue.
          </>
        }
        actions={
          editable ? (
            <>
              <Button variant="outline" onClick={() => setDialog("re_extract")}><RotateCcw className="size-4" />Request Re-Extraction</Button>
              <Button onClick={() => setDialog("approve")}><CheckCheck className="size-4" />Approve Requirements</Button>
            </>
          ) : (
            <Pill tone="success" icon={CheckCheck}>Requirements approved</Pill>
          )
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {[["all", "All"], ["project", "Project-level"], ...(sites.data ?? []).map((s) => [s.id, s.name])].map(([k, l]) => (
          <button
            key={k}
            onClick={() => setSiteFilter(k)}
            className={cn("rounded-full border px-3 py-1 text-xs transition-colors", siteFilter === k ? "border-cyan-400/50 bg-cyan-400/10 text-white" : "border-border text-muted-foreground hover:text-white")}
          >
            {l}
          </button>
        ))}
        <span className="ml-auto flex gap-2">
          {missing > 0 && <Pill tone="danger" icon={AlertTriangle}>{missing} missing</Pill>}
          {ambiguous > 0 && <Pill tone="warning" icon={AlertTriangle}>{ambiguous} ambiguous</Pill>}
        </span>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Original RFP document" description="Highlighted spans are the exact source lines for extracted values. Click to link." bodyClassName="p-0">
          <div ref={docRef} className="max-h-[calc(100vh-260px)] space-y-4 overflow-y-auto p-5">
            {doc.data?.pages.map((p) => (
              <div key={p.page} className="rounded-lg border border-border bg-[#0a101e] p-5">
                <div className="mb-3 flex justify-between text-[11px] text-muted-foreground"><span>{doc.data?.filename}</span><span>Page {p.page}</span></div>
                <HighlightedPage text={p.text} reqs={list.filter((r) => r.source_page === p.page)} activeId={active} onPick={(rid) => { setActive(rid); document.getElementById(`req-${rid}`)?.scrollIntoView({ behavior: "smooth", block: "center" }) }} />
              </div>
            ))}
          </div>
        </Panel>

        <div className="max-h-[calc(100vh-200px)] space-y-4 overflow-y-auto pr-1">
          {CATEGORIES.map((cat) => {
            const items = filtered.filter((r) => r.category === cat)
            if (!items.length) return null
            return (
              <Panel key={cat} title={`${cat} requirements`} description={`${items.length} items`} bodyClassName="p-2">
                <div className="space-y-1">
                  {items.map((r) => (
                    <motion.div key={r.id} id={`req-${r.id}`} layout>
                      {siteFilter === "all" && r.site_id && <div className="px-3 pt-1 text-[10.5px] tracking-wide text-muted-foreground/80 uppercase">{siteNames.get(r.site_id)}</div>}
                      <ReqRow r={r} editable={editable} active={active === r.id} onFocus={() => focus(r.id)} wfId={id} />
                    </motion.div>
                  ))}
                </div>
              </Panel>
            )
          })}
        </div>
      </div>

      <ApprovalDialog
        open={dialog === "approve"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title="Approve extracted requirements"
        description={
          missing > 0
            ? `${missing} requirement(s) remain missing. Downstream agents will apply documented assumptions and mark affected results provisional.`
            : "All mandatory requirements have values."
        }
        payload={{ checkpoint: "requirements_review", decision: "approve" }}
      />
      <ApprovalDialog
        open={dialog === "re_extract"}
        onOpenChange={(o) => !o && setDialog(null)}
        workflowId={id}
        title="Request re-extraction"
        description="The extraction agent will run again on the original document. Manual edits will be discarded."
        payload={{ checkpoint: "requirements_review", decision: "re_extract" }}
        confirmLabel="Re-extract"
        destructive
      />
    </div>
  )
}
