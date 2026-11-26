"use client"

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react"

const KEY = "volterra.currentWorkflow"

const Ctx = createContext<{ current: string | null; setCurrent: (id: string | null) => void }>({ current: null, setCurrent: () => {} })

export function CurrentWorkflowProvider({ children }: { children: ReactNode }) {
  const [current, setState] = useState<string | null>(null)
  useEffect(() => {
    try {
      // Read persisted selection after hydration (localStorage is unavailable during SSR).
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setState(localStorage.getItem(KEY))
    } catch {}
  }, [])
  const setCurrent = useCallback((id: string | null) => {
    setState(id)
    try {
      if (id) localStorage.setItem(KEY, id)
      else localStorage.removeItem(KEY)
    } catch {}
  }, [])
  return <Ctx.Provider value={{ current, setCurrent }}>{children}</Ctx.Provider>
}

export const useCurrentWorkflow = () => useContext(Ctx)
