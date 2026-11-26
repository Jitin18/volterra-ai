"use client"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { api, eventsUrl } from "@/lib/api"
import type { WorkflowEvent } from "@/lib/types"

/** Workflow status + a live Server-Sent Events subscription that streams real backend events. */
export function useWorkflow(id: string | undefined) {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: ["workflow", id],
    queryFn: () => api.workflow(id!),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.status === "running" || q.state.data?.is_running ? 1500 : false),
  })
  const [events, setEvents] = useState<WorkflowEvent[]>([])
  const [connected, setConnected] = useState(false)
  const seen = useRef(new Set<number>())

  useEffect(() => {
    if (!id) return
    seen.current = new Set()
    const es = new EventSource(eventsUrl(id))
    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false)
    es.addEventListener("workflow", (msg) => {
      const ev = JSON.parse((msg as MessageEvent).data) as WorkflowEvent
      if (seen.current.has(ev.id)) return
      seen.current.add(ev.id)
      setEvents((prev) => [...prev, ev])
      // Any backend event can change stage-specific data: refresh the workflow-scoped queries.
      qc.invalidateQueries({ queryKey: ["workflow", id] })
      if (["agent_completed", "approval_recorded", "awaiting_approval", "quote_revised", "requirement_edited", "workflow_completed"].includes(ev.event_type)) {
        qc.invalidateQueries({ queryKey: ["wf", id] })
      }
    })
    es.addEventListener("end", () => {
      setConnected(false)
      es.close()
    })
    return () => es.close()
  }, [id, qc])

  // Events are kept per workflow id so switching workflows never shows stale events.
  return { ...query, workflow: query.data, events: events.filter((e) => e.workflow_id === id), connected }
}
