"use client"

import { useRouter } from "next/navigation"
import { useCallback, useRef, useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { motion } from "framer-motion"
import { Building2, Bus, CheckCircle2, FileText, Loader2, MapPin, Rocket, Truck, UploadCloud, Zap } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import type { RFP, RFPDocument, Sample } from "@/lib/types"
import { cn } from "@/lib/utils"
import { PageHeader, Panel } from "@/components/common/layout"
import { Pill } from "@/components/common/status"
import { Button } from "@/components/ui/button"

const SAMPLE_ICON: Record<string, React.ElementType> = { northstar: Truck, metrotransit: Bus, urbancharge: Building2 }
const SAMPLE_GRADIENT: Record<string, string> = {
  northstar: "from-cyan-400/20 via-cyan-400/5",
  metrotransit: "from-blue-500/20 via-blue-500/5",
  urbancharge: "from-violet-500/20 via-violet-500/5",
}

function SampleCard({ s, selected, onSelect }: { s: Sample; selected: boolean; onSelect: () => void }) {
  const Icon = SAMPLE_ICON[s.key] ?? FileText
  return (
    <motion.button
      whileHover={{ y: -2 }}
      onClick={onSelect}
      className={cn(
        "group relative overflow-hidden rounded-xl border bg-card/70 p-5 text-left transition-colors",
        selected ? "border-cyan-400/60 glow-brand" : "border-border hover:border-white/20",
      )}
    >
      <div className={cn("pointer-events-none absolute inset-0 bg-gradient-to-br to-transparent opacity-80", SAMPLE_GRADIENT[s.key])} />
      <div className="relative">
        <div className="flex items-start justify-between">
          <div className="grid size-10 place-items-center rounded-lg border border-white/10 bg-white/[0.06]"><Icon className="size-5 text-white" /></div>
          {selected ? <CheckCircle2 className="size-5 text-brand" /> : <Pill tone={s.complexity === "High" ? "warning" : "info"}>{s.complexity} complexity</Pill>}
        </div>
        <div className="mt-4 text-[15px] font-semibold text-white">{s.customer}</div>
        <div className="text-xs text-muted-foreground">{s.industry}</div>
        <div className="mt-3 text-sm text-slate-200">{s.project_type}</div>
        <div className="mt-3 flex flex-wrap gap-1.5">
          <Pill icon={MapPin}>{s.site_count} site{s.site_count > 1 ? "s" : ""}</Pill>
          {s.fleet_size && <Pill icon={Truck}>{s.fleet_size} vehicles</Pill>}
          <Pill icon={Zap}>{s.complexity}</Pill>
        </div>
        <ul className="mt-3 space-y-1">
          {s.highlights.map((h) => (
            <li key={h} className="text-xs text-muted-foreground">• {h}</li>
          ))}
        </ul>
      </div>
    </motion.button>
  )
}

function DocPreview({ doc }: { doc: RFPDocument }) {
  return (
    <div className="max-h-[520px] space-y-4 overflow-y-auto pr-2">
      {doc.pages.map((p) => (
        <div key={p.page} className="rounded-lg border border-border bg-[#0a101e] p-5">
          <div className="mb-3 flex items-center justify-between text-[11px] text-muted-foreground">
            <span className="font-medium">{doc.filename}</span>
            <span>Page {p.page} / {doc.page_count}</span>
          </div>
          <pre className="font-sans text-[12.5px] leading-relaxed whitespace-pre-wrap text-slate-300">{p.text}</pre>
        </div>
      ))}
    </div>
  )
}

export default function RfpWorkspace() {
  const router = useRouter()
  const samples = useQuery({ queryKey: ["samples"], queryFn: api.samples })
  const [selected, setSelected] = useState<string | null>("northstar")
  const [uploaded, setUploaded] = useState<RFP | null>(null)
  const [uploadDoc, setUploadDoc] = useState<RFPDocument | null>(null)
  const [drag, setDrag] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const preview = useQuery({ queryKey: ["sample-preview", selected], queryFn: () => api.samplePreview(selected!), enabled: !!selected && !uploaded })

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append("file", file)
      const rfp = await api.upload(form)
      const doc = await api.parseRfp(rfp.id)
      return { rfp, doc }
    },
    onSuccess: ({ rfp, doc }) => {
      setUploaded(rfp)
      setUploadDoc(doc)
      setSelected(null)
      toast.success(`Uploaded ${rfp.filename}`, { description: `${doc.page_count} page(s) parsed` })
    },
    onError: (e: Error) => toast.error("Upload failed", { description: e.message }),
  })

  const launch = useMutation({
    mutationFn: async () => {
      const rfp = uploaded ?? (await api.loadSample(selected!))
      return api.startWorkflow(rfp.id, crypto.randomUUID())
    },
    onSuccess: (wf) => {
      toast.success("Agentic workflow launched", { description: wf.id })
      router.push(`/workflows/${wf.id}`)
    },
    onError: (e: Error) => toast.error("Could not start workflow", { description: e.message }),
  })

  const onDrop = useCallback(
    (files: FileList | null) => {
      const f = files?.[0]
      if (f) upload.mutate(f)
    },
    [upload],
  )

  const doc = uploaded ? uploadDoc : preview.data
  return (
    <div>
      <PageHeader
        eyebrow="RFP Workspace"
        title="Process a new RFP"
        description="Choose a synthetic sample RFP or upload your own PDF, DOCX or TXT. The backend parses the document and a LangGraph workflow takes it from requirement extraction to a reviewed proposal."
        actions={
          <Button size="lg" className="h-10 px-4 text-[14px]" disabled={(!selected && !uploaded) || launch.isPending} onClick={() => launch.mutate()}>
            {launch.isPending ? <Loader2 className="size-4 animate-spin" /> : <Rocket className="size-4" />}
            Launch Agentic Workflow
          </Button>
        }
      />

      <div className="grid gap-4 md:grid-cols-3">
        {samples.data?.map((s) => (
          <SampleCard key={s.key} s={s} selected={selected === s.key && !uploaded} onSelect={() => { setSelected(s.key); setUploaded(null); setUploadDoc(null) }} />
        ))}
        {samples.isLoading && [0, 1, 2].map((i) => <div key={i} className="h-64 animate-pulse rounded-xl border border-border bg-card/50" />)}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[380px_minmax(0,1fr)]">
        <Panel title="Upload a custom RFP" description="PDF, DOCX or TXT up to 15 MB">
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); onDrop(e.dataTransfer.files) }}
            onClick={() => fileRef.current?.click()}
            className={cn(
              "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition-colors",
              drag ? "border-cyan-400/70 bg-cyan-400/[0.06]" : "border-white/10 hover:border-white/25 hover:bg-white/[0.02]",
            )}
          >
            {upload.isPending ? <Loader2 className="size-8 animate-spin text-brand" /> : <UploadCloud className="size-8 text-muted-foreground" />}
            <div className="mt-3 text-sm font-medium text-white">{upload.isPending ? "Uploading & parsing…" : "Drop an RFP here or click to browse"}</div>
            <div className="mt-1 text-xs text-muted-foreground">Text-based documents (scanned PDFs are not supported in the POC)</div>
            <input ref={fileRef} type="file" accept=".pdf,.docx,.txt" className="hidden" onChange={(e) => onDrop(e.target.files)} />
          </div>
          {uploaded && (
            <div className="mt-4 flex items-center gap-3 rounded-lg border border-emerald-400/25 bg-emerald-400/[0.06] p-3">
              <FileText className="size-5 text-emerald-300" />
              <div className="min-w-0 text-sm">
                <div className="truncate font-medium text-white">{uploaded.filename}</div>
                <div className="text-xs text-muted-foreground">{uploaded.page_count ?? uploadDoc?.page_count} pages · new opportunity created</div>
              </div>
            </div>
          )}
          <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
            In mock mode, extraction uses a deterministic label/value parser that reads the actual document and records page-level provenance.
            Fields it cannot find are marked <span className="text-red-300">Missing</span> — never invented. With <code className="text-slate-300">LLM_MODE=live</code>, an
            OpenAI-compatible model extracts values and each source quote is verified against the document.
          </p>
        </Panel>

        <Panel title="Document preview" description={doc ? `${doc.filename} · ${doc.page_count} pages (text extracted by the backend parser)` : "Select a sample or upload a document"}>
          {doc ? <DocPreview doc={doc} /> : <div className="py-20 text-center text-sm text-muted-foreground">{preview.isLoading ? "Parsing…" : "No document selected"}</div>}
        </Panel>
      </div>
    </div>
  )
}
