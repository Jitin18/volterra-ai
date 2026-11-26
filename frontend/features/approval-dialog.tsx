"use client"

import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Loader2 } from "lucide-react"
import { toast } from "sonner"
import { api, type ResumePayload } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"

const ROLES = [
  ["sales_engineer", "Sales Engineer"],
  ["engineering_lead", "Engineering Lead"],
  ["sales_manager", "Sales Manager"],
  ["commercial_manager", "Commercial Manager"],
  ["director", "Director"],
] as const

export function useResume(workflowId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: ResumePayload) => api.resume(workflowId, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workflow", workflowId] })
      qc.invalidateQueries({ queryKey: ["wf", workflowId] })
      qc.invalidateQueries({ queryKey: ["dashboard"] })
    },
    onError: (e: Error) => toast.error("Action rejected by backend", { description: e.message }),
  })
}

export function ApprovalDialog({
  open,
  onOpenChange,
  workflowId,
  title,
  description,
  payload,
  defaultRole = "sales_engineer",
  confirmLabel = "Approve",
  children,
  onDone,
  destructive,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  workflowId: string
  title: string
  description?: React.ReactNode
  payload: ResumePayload
  defaultRole?: string
  confirmLabel?: string
  children?: React.ReactNode
  onDone?: () => void
  destructive?: boolean
}) {
  const [approver, setApprover] = useState("Demo User")
  const [role, setRole] = useState(defaultRole)
  const [comments, setComments] = useState("")
  const resume = useResume(workflowId)

  const submit = () =>
    resume.mutate(
      { ...payload, approver, approver_role: role, comments: comments || undefined },
      {
        onSuccess: () => {
          toast.success(`${title}: recorded`, { description: "Workflow resumed from its durable checkpoint." })
          onOpenChange(false)
          onDone?.()
        },
      },
    )

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        {children}
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="approver">Approver</Label>
            <Input id="approver" value={approver} onChange={(e) => setApprover(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="role">Role</Label>
            <select
              id="role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm text-white outline-none focus-visible:ring-3 focus-visible:ring-ring/50 [&>option]:bg-slate-900"
            >
              {ROLES.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="comments">Comments</Label>
          <Textarea id="comments" value={comments} onChange={(e) => setComments(e.target.value)} placeholder="Recorded in the approval audit trail" rows={3} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant={destructive ? "destructive" : "default"} onClick={submit} disabled={resume.isPending}>
            {resume.isPending && <Loader2 className="size-4 animate-spin" />}
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
