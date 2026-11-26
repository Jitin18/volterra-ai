"use client"

import Link from "next/link"
import { useParams, usePathname } from "next/navigation"
import { useEffect } from "react"
import { AnimatePresence, motion } from "framer-motion"
import { ArrowRight, PauseCircle, RotateCcw, XCircle } from "lucide-react"
import { toast } from "sonner"
import { api } from "@/lib/api"
import { CHECKPOINT_LABEL, CHECKPOINT_ROUTE } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useCurrentWorkflow } from "@/hooks/use-current-workflow"
import { useWorkflow } from "@/hooks/use-workflow"
import { Button } from "@/components/ui/button"
import { StageIcon } from "@/components/common/status"
import { LinkButton } from "@/components/common/link-button"

const TABS = [
  ["", "Live Workflow"],
  ["requirements", "Requirements"],
  ["sites", "Site Intelligence"],
  ["configurations", "Configurations"],
  ["compliance", "Compliance"],
  ["pricing", "Pricing"],
  ["quote", "Quote"],
  ["proposal", "Proposal"],
] as const

export default function WorkflowLayout({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>()
  const pathname = usePathname()
  const { setCurrent } = useCurrentWorkflow()
  const { workflow } = useWorkflow(id)

  useEffect(() => {
    if (id) setCurrent(id)
  }, [id, setCurrent])

  const tab = pathname.split("/")[3] ?? ""
  const cp = workflow?.pending_checkpoint
  const cpRoute = cp ? CHECKPOINT_ROUTE[cp] : null
  const stageFor: Record<string, string[]> = {
    requirements: ["requirement_extraction", "requirements_review"],
    sites: ["blueprint_matching"],
    configurations: ["candidate_configuration", "configuration_selection"],
    compliance: ["compliance_validation", "compliance_review"],
    pricing: ["pricing"],
    quote: ["quote_generation", "commercial_approval"],
    proposal: ["proposal_generation", "proposal_release"],
  }
  const tabStatus = (t: string) => {
    if (!workflow || !t) return null
    const st = workflow.stages.filter((s) => stageFor[t]?.includes(s.key))
    if (st.some((s) => s.status === "needs_review")) return "needs_review"
    if (st.some((s) => s.status === "running")) return "running"
    if (st.some((s) => s.status === "failed")) return "failed"
    if (st.length && st.every((s) => s.status === "completed" || s.status === "skipped")) return "completed"
    return null
  }

  return (
    <div>
      <div className="-mt-2 mb-6 overflow-x-auto border-b border-border">
        <nav className="flex min-w-max gap-1">
          {TABS.map(([t, label]) => {
            const href = `/workflows/${id}${t ? `/${t}` : ""}`
            const active = tab === t
            const st = tabStatus(t)
            return (
              <Link
                key={t}
                href={href}
                className={cn(
                  "relative flex items-center gap-1.5 px-3 py-2.5 text-[13px] transition-colors",
                  active ? "text-white" : "text-muted-foreground hover:text-white",
                )}
              >
                {st && <StageIcon status={st as any} className="size-3.5" />}
                {label}
                {active && <motion.span layoutId="wf-tab" className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-brand" />}
              </Link>
            )
          })}
        </nav>
      </div>

      <AnimatePresence>
        {workflow?.status === "awaiting_approval" && cp && tab !== cpRoute && (
          <motion.div
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-amber-400/25 bg-amber-400/[0.07] px-4 py-3"
          >
            <div className="flex items-center gap-2.5 text-sm">
              <PauseCircle className="size-4 text-amber-300" />
              <span className="text-amber-100">
                Workflow paused for human approval: <span className="font-semibold">{CHECKPOINT_LABEL[cp]}</span>
              </span>
            </div>
            <LinkButton size="sm" href={`/workflows/${id}/${cpRoute}`}>
              Review now <ArrowRight className="size-3.5" />
            </LinkButton>
          </motion.div>
        )}
        {workflow?.status === "failed" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-red-400/25 bg-red-400/[0.07] px-4 py-3">
            <div className="flex min-w-0 items-center gap-2.5 text-sm">
              <XCircle className="size-4 shrink-0 text-red-300" />
              <span className="truncate text-red-100">Agent failed: {workflow.error}</span>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={() => api.retry(id).then(() => toast.success("Retrying from last checkpoint")).catch((e) => toast.error(e.message))}
            >
              <RotateCcw className="size-3.5" /> Retry from checkpoint
            </Button>
          </motion.div>
        )}
      </AnimatePresence>
      {children}
    </div>
  )
}
