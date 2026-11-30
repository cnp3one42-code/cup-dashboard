import type { OverviewReport } from './api'
import OverviewGauge from './OverviewGauge'

// Generic node for the drill-down gauge tree. Each node holds its own gauge value
// (mean of the selected reports underneath it) and its child nodes for the next level.
export type GaugeNode = {
  key: string
  name: string
  value: number | null // null = ไม่มีข้อมูลเลย, 0 = เลือกแล้วแต่ไม่มีค่าที่เลือก
  unit: string // '%' | 'count' | 'ratio'
  selectedCount: number
  children: GaugeNode[]
}

export function mean(values: (number | null)[]): number | null {
  const nums = values.filter((v): v is number => typeof v === 'number')
  return nums.length ? Math.round((nums.reduce((a, b) => a + b, 0) / nums.length) * 100) / 100 : null
}

// กลุ่มค่าที่จะเฉลี่ยด้วยกัน: ถ้ามีรายงานหน่วย % ให้ใช้เฉพาะ % (ไม่ปนกับจำนวนนับ)
export function pickPool(reports: OverviewReport[]): OverviewReport[] {
  const pct = reports.filter((r) => r.unit === '%')
  return pct.length > 0 ? pct : reports
}

// หน่วยของกลุ่ม = หน่วยของ pool ที่ใช้เฉลี่ยจริง
export function groupUnit(reports: OverviewReport[]): string {
  const pool = pickPool(reports)
  return pool.length === 0 ? '%' : (pool[0].unit || 'count')
}

// value = null (ไม่มีข้อมูล) เมื่อรายงานในกลุ่มไม่มีค่าอะไรเลย (เช่น ไม่ได้เลือกหน่วย)
// value = 0 (เข็มนิ่ง) เมื่อมีข้อมูลในกลุ่มแต่ยังไม่เลือกรายงานใด
export function groupValue(available: OverviewReport[], selected: Set<string>): number | null {
  if (available.length === 0) return null
  const sel = available.filter((r) => selected.has(r.reportKey))
  return sel.length === 0 ? 0 : mean(pickPool(sel).map((r) => r.value))
}

type Props = {
  nodes: GaugeNode[]
  expanded: Set<string>
  onToggle: (key: string) => void
  activeReport: OverviewReport | null
  level?: number
}

export default function GaugeDrill({ nodes, expanded, onToggle, activeReport, level = 0 }: Props) {
  return (
    <div className={`gauge-grid ${level > 0 ? 'gauge-children' : ''}`}>
      {nodes.map((node) => {
        const open = expanded.has(node.key) && node.children.length > 0
        const highlight =
          level === 0
            ? activeReport?.category === node.key
            : node.key === `${activeReport?.category}::${activeReport?.sub}`
        return (
          <div
            key={node.key}
            className={`card gauge-node ${open ? 'gauge-open' : ''}`}
            onClick={() => node.children.length && onToggle(node.key)}
          >
            <button type="button" className="gauge-toggle" aria-label="เปิด/ปิด">
              {node.children.length ? (open ? '▾' : '▸') : ''}
            </button>
            <OverviewGauge
              title={node.name}
              value={node.value}
              unit={node.unit}
              footer={`${node.selectedCount} รายงานที่เลือก`}
              highlight={highlight}
              height={level === 0 ? 210 : 170}
            />
            {open && <GaugeDrill nodes={node.children} expanded={expanded} onToggle={onToggle} activeReport={activeReport} level={level + 1} />}
          </div>
        )
      })}
    </div>
  )
}
