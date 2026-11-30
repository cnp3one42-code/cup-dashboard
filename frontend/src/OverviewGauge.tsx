import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { GaugeChart } from 'echarts/charts'
import { TitleComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ECharts } from 'echarts/core'

echarts.use([GaugeChart, TitleComponent, CanvasRenderer])

// เกณฑ์ (ทดสอบ): แดง 0–60%, เหลือง 60–80%, เขียว 80–100%
const RED = '#dc2626'
const YELLOW = '#eab308'
const GREEN = '#16a34a'
const BLUE = '#2563eb'

export type GaugeProps = {
  title?: string
  subtitle?: string
  value: number | null
  footer?: string
  highlight?: boolean
  height?: number
  /** '%' = percent gauge with red/yellow/green bands; anything else = plain scale */
  unit?: string
}

// ขอบเขตสูงสุดแบบอ่านง่าย: 10, 20, 25, 50, 100, 200, ...
function niceMax(value: number): number {
  if (!isFinite(value) || value <= 0) return 10
  const target = value * 1.15
  const exp = Math.pow(10, Math.floor(Math.log10(target)))
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * exp >= target) return m * exp
  }
  return 10 * exp
}

function formatNumber(v: number, decimals: number): string {
  return v.toLocaleString('th-TH', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
}

export default function OverviewGauge({ title, subtitle, value, footer, highlight = false, height = 280, unit = '%' }: GaugeProps) {
  const ref = useRef<HTMLDivElement>(null)
  const chart = useRef<ECharts | null>(null)

  useEffect(() => {
    if (!ref.current) return
    chart.current = echarts.init(ref.current)
    const onResize = () => chart.current?.resize()
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      chart.current?.dispose()
      chart.current = null
    }
  }, [])

  useEffect(() => {
    if (!chart.current) return
    const empty = value == null
    const v = value ?? 0
    const isPercent = unit === '%'

    const max = isPercent ? 100 : niceMax(v)
    const shown = isPercent ? Math.min(v, 100) : Math.min(v, max) // เข็มไม่ทะลุขอบ
    const color = empty ? '#94a3b8' : isPercent ? (v < 60 ? RED : v < 80 ? '#a16207' : GREEN) : BLUE
    const bandColor: [number, string][] = isPercent
      ? [
          [0.6, RED],
          [0.8, YELLOW],
          [1, GREEN],
        ]
      : [[1, '#93c5fd']]

    const text = empty
      ? 'ไม่มีข้อมูล'
      : isPercent
        ? `${formatNumber(v, 1)}%`
        : unit === 'ratio'
          ? formatNumber(v, 2)
          : formatNumber(v, 0)

    chart.current.setOption(
      {
        title: {
          text: title ?? '',
          subtext: subtitle ?? '',
          left: 'center',
          top: 2,
          textStyle: { fontSize: 15, color: '#334155', fontWeight: 'bold' },
          subtextStyle: { fontSize: 11, color: '#64748b' },
        },
        series: [
          {
            type: 'gauge',
            center: ['50%', '60%'],
            startAngle: 210,
            endAngle: -30,
            min: 0,
            max,
            splitNumber: 5,
            radius: '95%',
            axisLine: { lineStyle: { width: 26, color: bandColor } },
            pointer: { length: '68%', width: 6, itemStyle: { color: '#1f2937' } },
            axisTick: { distance: -30, length: 6, lineStyle: { color: '#fff', width: 2 } },
            splitLine: { distance: -30, length: 14, lineStyle: { color: '#fff', width: 3 } },
            axisLabel: { distance: -44, color: '#334155', fontSize: 11 },
            anchor: { show: true, size: 18, itemStyle: { color: '#1f2937' } },
            title: { offsetCenter: [0, '44%'], fontSize: 12, color: '#475569' },
            detail: {
              valueAnimation: !empty,
              formatter: () => text,
              color: empty ? '#cbd5e1' : color,
              fontSize: empty ? 20 : 30,
              fontWeight: 'bold',
              offsetCenter: [0, '18%'],
            },
            data: [{ value: empty ? 0 : shown, name: footer ?? '' }],
          },
        ],
        graphic: highlight
          ? [
              {
                type: 'rect',
                shape: { x: 2, y: 2, width: (ref.current?.clientWidth ?? 0) - 4, height: height - 4 },
                style: { fill: 'none', stroke: '#2563eb', lineWidth: 2, lineDash: [6, 4] },
              },
            ]
          : [],
      },
      true,
    )
  }, [title, subtitle, value, footer, highlight, height, unit])

  return <div ref={ref} style={{ width: '100%', height }} />
}
