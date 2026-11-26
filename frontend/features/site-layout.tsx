"use client"

import { motion } from "framer-motion"
import type { SiteData } from "@/lib/types"

/**
 * Schematic layout generated from structured blueprint data (bay rows, panel / building position)
 * and the selected or recommended configuration. Illustrative only — not an engineering drawing.
 */
export function SiteLayout({ site }: { site: SiteData }) {
  const bp = site.blueprint
  if (!bp) return <div className="grid h-72 place-items-center text-sm text-muted-foreground">No blueprint matched — site survey required.</div>
  const W = 860
  const H = 440
  const rows = bp.layout.bay_rows
  const panelSide = bp.layout.panel_position
  const buildingSide = bp.layout.building_position
  const lot = { x: 70, y: 60, w: W - 140, h: H - 120 }
  const maxBays = Math.max(...rows)
  const bayW = Math.min(46, (lot.w - 40) / maxBays)
  const rowGap = (lot.h - 40) / rows.length
  const bayH = Math.min(58, rowGap * 0.62)
  const place = site.placement
  const cpc = place?.connectors_per_charger ?? 1
  const totalConnectors = place?.num_connectors ?? 0
  const rowOffsets = rows.map((_, i) => rows.slice(0, i).reduce((a, b) => a + b, 0))

  const sidePos = (side: string, w: number, h: number) => {
    switch (side) {
      case "north": return { x: W / 2 - w / 2, y: 8 }
      case "south": return { x: W / 2 - w / 2, y: H - h - 8 }
      case "east": return { x: W - w - 8, y: H / 2 - h / 2 }
      default: return { x: 8, y: H / 2 - h / 2 }
    }
  }
  const panel = sidePos(panelSide, 58, 40)
  const building = sidePos(buildingSide === panelSide ? (panelSide === "north" ? "south" : "north") : buildingSide, buildingSide === "north" || buildingSide === "south" ? 220 : 54, buildingSide === "north" || buildingSide === "south" ? 44 : 180)
  const panelCenter = { x: panel.x + 29, y: panel.y + 20 }

  const rowEls = rows.map((count, ri) => {
    const y = lot.y + 20 + ri * rowGap
    const x0 = lot.x + 20 + (maxBays - count) * bayW * 0.5
    const bays = Array.from({ length: count }, (_, bi) => ({ x: x0 + bi * bayW, occupied: rowOffsets[ri] + bi < totalConnectors }))
    return { y, x0, count, bays }
  })

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Schematic layout of ${site.name}`}>
      <defs>
        <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M 20 0 L 0 0 0 20" fill="none" stroke="rgba(148,163,194,0.05)" strokeWidth="1" />
        </pattern>
        <linearGradient id="bus" x1="0" x2="1">
          <stop offset="0" stopColor="#22d3ee" stopOpacity="0.9" />
          <stop offset="1" stopColor="#3b82f6" stopOpacity="0.5" />
        </linearGradient>
      </defs>
      <rect width={W} height={H} fill="url(#grid)" rx="12" />
      <rect x={lot.x} y={lot.y} width={lot.w} height={lot.h} rx="10" fill="rgba(255,255,255,0.015)" stroke="rgba(148,163,194,0.18)" strokeDasharray="4 4" />
      <rect x={building.x} y={building.y} width={buildingSide === "north" || buildingSide === "south" ? 220 : 54} height={buildingSide === "north" || buildingSide === "south" ? 44 : 180} rx="6" fill="rgba(148,163,194,0.08)" stroke="rgba(148,163,194,0.25)" />
      <text x={building.x + 8} y={building.y + 16} fill="#8b97b0" fontSize="10">Building</text>

      {/* power distribution from panel to each row */}
      {rowEls.map((r, i) => {
        const targetX = r.x0 - 8
        const targetY = r.y + bayH / 2
        const occupied = r.bays.some((b) => b.occupied)
        return (
          <motion.path
            key={i}
            d={`M ${panelCenter.x} ${panelCenter.y} C ${panelCenter.x} ${targetY}, ${targetX - 40} ${targetY}, ${targetX} ${targetY} L ${r.bays[r.bays.length - 1].x + bayW} ${targetY}`}
            fill="none"
            stroke={occupied ? "url(#bus)" : "rgba(148,163,194,0.15)"}
            strokeWidth={occupied ? 2 : 1}
            strokeDasharray={occupied ? "0" : "3 4"}
            initial={{ pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 1, delay: 0.1 * i }}
          />
        )
      })}

      {rowEls.map((r, ri) => (
        <g key={ri}>
          {r.bays.map((b, bi) => (
            <motion.rect
              key={bi}
              x={b.x + 2}
              y={r.y}
              width={bayW - 4}
              height={bayH}
              rx="3"
              fill={b.occupied ? "rgba(34,211,238,0.12)" : "rgba(255,255,255,0.02)"}
              stroke={b.occupied ? "rgba(34,211,238,0.55)" : "rgba(148,163,194,0.22)"}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.004 * (ri * 20 + bi) }}
            />
          ))}
          {r.bays.map((b, bi) =>
            b.occupied && bi % cpc === 0 ? (
              <g key={`c${bi}`}>
                <rect x={b.x + (bayW * Math.min(cpc, r.count - bi)) / 2 - 6} y={r.y - 9} width="12" height="12" rx="2.5" fill="#22d3ee" />
                <path d={`M ${b.x + (bayW * Math.min(cpc, r.count - bi)) / 2 + 1} ${r.y - 7} l -3 4.5 h 3 l -2 4.5 l 4.5 -5.5 h -3 l 2 -3.5 z`} fill="#04121a" />
              </g>
            ) : null,
          )}
        </g>
      ))}

      <g>
        <rect x={panel.x} y={panel.y} width="58" height="40" rx="6" fill="rgba(251,191,36,0.12)" stroke="rgba(251,191,36,0.6)" />
        <text x={panel.x + 29} y={panel.y + 17} textAnchor="middle" fill="#fcd34d" fontSize="10" fontWeight="600">PANEL</text>
        <text x={panel.x + 29} y={panel.y + 30} textAnchor="middle" fill="#fcd34d" fontSize="9">{bp.grid_capacity_kw ? `${bp.grid_capacity_kw} kW` : "? kW"}</text>
      </g>
      <text x={W / 2} y={bp.layout.entrance === "south" ? H - 6 : bp.layout.entrance === "north" ? 52 : H - 6} textAnchor="middle" fill="#64748b" fontSize="10">
        Entrance ({bp.layout.entrance}) · {bp.parking_bays} bays · {bp.distance_to_panel_ft} ft to panel
      </text>
    </svg>
  )
}
