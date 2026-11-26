"use client"

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { CurrentWorkflowProvider } from "@/hooks/use-current-workflow"

let browserQueryClient: QueryClient | undefined

function getQueryClient() {
  const make = () => new QueryClient({ defaultOptions: { queries: { staleTime: 5_000, refetchOnWindowFocus: false, retry: 1 } } })
  if (typeof window === "undefined") return make()
  browserQueryClient ??= make()
  return browserQueryClient
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={getQueryClient()}>
      <TooltipProvider>
        <CurrentWorkflowProvider>
          {children}
          <Toaster theme="dark" position="bottom-right" richColors />
        </CurrentWorkflowProvider>
      </TooltipProvider>
    </QueryClientProvider>
  )
}
