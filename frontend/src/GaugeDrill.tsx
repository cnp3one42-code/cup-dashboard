import type { OverviewReport } from './api'
import OverviewGauge from './OverviewGauge'

// ค่าที่รวมได้ของกลุ่มรายงาน — รวมได้เฉพาะหน่วยที่เป็นอัตรา (%/ratio)
// จำนวนนับ (count) เป็นปริมาณของแต่ละตัวชี้วัด บวกข้ามรายงานไม่มีความหมาย
export type Bucket = {
  unit: string // '%' | 'ratio'
  value: number | null
  count: number
}

export type Aggregate = {
  buckets: Bucket[] // เฉพาะ % และ ratio
  countReports: number // จำนวนรายงานหน่วยนับ (แสดงเป็นจำนวน ไม่รวมยอด)
  valueCount: number // รายงานที่มีค่าจริง
  selectedCount: number
}

export type GaugeNode = {
  key: string
  name: string
  agg: Aggregate
  children: GaugeNode[]
}

export const UNIT_LABEL: Record<string, string> = {
  '%': 'ร้อยละ',
  ratio: 'อัตราส่วน',
}

export function mean(values: (number | null)[]): number | null {
  const nums = values.filter((v): v is number => typeof v === 'number')
  return nums.length ? Math.round((nums.reduce((a, b) => a + b, 0) / nums.length) * 100) / 100 : null
}

// รวมค่าแบบ "เฉลี่ย" เฉพาะตัวชี้วัดที่เป็นอัตรา — count ถูกนับเป็นจำนวนรายงานแทน
export function aggregateReports(reports: OverviewReport[], selectedCount = reports.length): Aggregate {
  const withValue = reports.filter((r) => typeof r.value === 'number')
  const order: Record<string, number> = { '%': 0, ratio: 1 }
  const buckets: Bucket[] = Object.keys(order)
    .filter((unit) => withValue.some((r) => (r.unit || 'count') === unit))
    .map((unit) => {
      const list = withValue.filter((r) => (r.unit || 'count') === unit)
      return { unit, value: mean(list.map((r) => r.value)), count: list.length }
    })
  return {
    buckets,
    countReports: withValue.filter((r) => (r.unit || 'count') === 'count').length,
    valueCount: withValue.length,
    selectedCount,
  }
}

export function nodeAggregate(available: OverviewReport[], selected: Set<string>, selectedCount?: number): Aggregate {
  const sel = available.filter((r) => selected.has(r.reportKey))
  return aggregateReports(sel, selectedCount ?? sel.length)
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
        const buckets: Bucket[] = node.agg.buckets
        return (
          <div
            key={node.key}
            className={`card gauge-node ${open ? 'gauge-open' : ''}`}
            onClick={() => node.children.length && onToggle(node.key)}
          >
            <button type="button" className="gauge-toggle" aria-label="เปิด/ปิด">
              {node.children.length ? (open ? '▾' : '▸') : ''}
            </button>
            {buckets.length > 0 ? (
              <div className={`gauge-node-body ${buckets.length > 1 ? 'multi' : ''}`}>
                {buckets.map((b) => (
                  <OverviewGauge
                    key={b.unit}
                    title={buckets.length > 1 ? `${node.name} · ${UNIT_LABEL[b.unit] ?? b.unit}` : node.name}
                    subtitle={b.count > 0 ? `เฉลี่ย ${b.count} ตัวชี้วัด` : undefined}
                    value={b.value}
                    unit={b.unit}
                    footer=""
                    highlight={highlight}
                    height={level === 0 ? 200 : 165}
                  />
                ))}
              </div>
            ) : (
              <div className="gauge-empty">
                <strong>{node.name}</strong>
                <span>
                  {node.agg.selectedCount === 0
                    ? 'ยังไม่ได้เลือกรายงานในหมวดนี้'
                    : node.agg.selectedCount === node.agg.countReports
                      ? 'รายงานในหมวดนี้เป็นหน่วยนับ ไม่มีค่าอัตราให้แสดงเป็นเกจ์'
                      : 'เลือกแล้วแต่ยังไม่มีข้อมูลในปีนี้'}
                </span>
              </div>
            )}
            <p className="gauge-meta">
              เลือก {node.agg.selectedCount} รายงาน
              {node.agg.countReports > 0 ? ` · จำนวนนับ ${node.agg.countReports} รายงาน (ไม่รวมยอด)` : ''}
              {node.agg.selectedCount > node.agg.valueCount
                ? ` · ไม่มีข้อมูล ${node.agg.selectedCount - node.agg.valueCount}`
                : ''}
            </p>
            {open && <GaugeDrill nodes={node.children} expanded={expanded} onToggle={onToggle} activeReport={activeReport} level={level + 1} />}
          </div>
        )
      })}
    </div>
  )
}
