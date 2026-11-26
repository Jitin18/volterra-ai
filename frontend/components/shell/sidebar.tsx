"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import {
  Activity,
  BarChart3,
  Boxes,
  Building2,
  FileCheck2,
  FileText,
  GitBranch,
  LayoutDashboard,
  MapPinned,
  ReceiptText,
  ScrollText,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  Wallet,
} from "lucide-react"
import { useCurrentWorkflow } from "@/hooks/use-current-workflow"
import { cn } from "@/lib/utils"

type Item = { label: string; icon: React.ElementType; href: string; scoped?: string }

const SECTIONS: { title: string; items: Item[] }[] = [
  {
    title: "Workspace",
    items: [
      { label: "Overview", icon: LayoutDashboard, href: "/" },
      { label: "Opportunities", icon: Building2, href: "/opportunities" },
      { label: "RFP Workspace", icon: UploadCloud, href: "/rfp" },
      { label: "Agent Workflow", icon: GitBranch, href: "/workflows", scoped: "" },
    ],
  },
  {
    title: "Solution Design",
    items: [
      { label: "Requirements", icon: ScrollText, href: "/workflows", scoped: "requirements" },
      { label: "Site Intelligence", icon: MapPinned, href: "/workflows", scoped: "sites" },
      { label: "Configurations", icon: Boxes, href: "/workflows", scoped: "configurations" },
      { label: "Compliance", icon: ShieldCheck, href: "/workflows", scoped: "compliance" },
    ],
  },
  {
    title: "Commercial",
    items: [
      { label: "Pricing", icon: Wallet, href: "/workflows", scoped: "pricing" },
      { label: "Quotes", icon: ReceiptText, href: "/workflows", scoped: "quote" },
      { label: "Proposals", icon: FileCheck2, href: "/workflows", scoped: "proposal" },
    ],
  },
  {
    title: "Operations",
    items: [
      { label: "Agent Traces", icon: Activity, href: "/traces" },
      { label: "Analytics", icon: BarChart3, href: "/analytics" },
      { label: "Product Catalog", icon: FileText, href: "/catalog" },
    ],
  },
]

export function Sidebar() {
  const pathname = usePathname()
  const { current } = useCurrentWorkflow()

  const resolve = (it: Item) => {
    if (it.scoped === undefined) return it.href
    if (!current) return "/workflows"
    return it.scoped ? `/workflows/${current}/${it.scoped}` : `/workflows/${current}`
  }
  const isActive = (it: Item, href: string) => {
    if (it.scoped === undefined) return href === "/" ? pathname === "/" : pathname.startsWith(href)
    if (it.scoped === "") return /^\/workflows(\/[^/]+)?$/.test(pathname)
    return pathname.endsWith(`/${it.scoped}`)
  }

  return (
    <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar/80 backdrop-blur lg:flex">
      <Link href="/" className="flex items-center gap-2.5 px-5 pt-5 pb-6">
        <div className="relative grid size-8 place-items-center rounded-lg bg-gradient-to-br from-cyan-400 to-blue-600 shadow-[0_0_24px_-4px_rgba(34,211,238,0.6)]">
          <Sparkles className="size-4 text-slate-950" strokeWidth={2.5} />
        </div>
        <div className="leading-tight">
          <div className="text-[15px] font-semibold tracking-tight text-white">Volterra AI</div>
          <div className="text-[11px] text-muted-foreground">RFP → Proposal</div>
        </div>
      </Link>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-6">
        {SECTIONS.map((s) => (
          <div key={s.title}>
            <div className="px-2 pb-1.5 text-[10.5px] font-medium tracking-[0.08em] text-muted-foreground/70 uppercase">{s.title}</div>
            <ul className="space-y-0.5">
              {s.items.map((it) => {
                const href = resolve(it)
                const active = isActive(it, href)
                const disabled = it.scoped !== undefined && it.scoped !== "" && !current
                return (
                  <li key={it.label}>
                    <Link
                      href={href}
                      aria-disabled={disabled}
                      title={disabled ? "Launch or open a workflow first" : undefined}
                      className={cn(
                        "group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition-colors",
                        active ? "bg-sidebar-accent text-white" : "text-sidebar-foreground/75 hover:bg-sidebar-accent/60 hover:text-white",
                        disabled && "opacity-45",
                      )}
                    >
                      {active && <span className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-brand" />}
                      <it.icon className={cn("size-4", active ? "text-brand" : "text-muted-foreground group-hover:text-sidebar-foreground")} />
                      {it.label}
                    </Link>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="m-3 rounded-lg border border-sidebar-border bg-white/[0.02] p-3 text-[11px] leading-relaxed text-muted-foreground">
        Independent portfolio demo. Products, prices, customers and rules are <span className="text-amber-300/90">synthetic</span>.
      </div>
    </aside>
  )
}
