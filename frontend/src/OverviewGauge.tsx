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

export type GaugeProps = {
  title?: string
  subtitle?: string
  value: number | null
  footer?: string
  highlight?: boolean
  height?: number
}

export default function OverviewGauge({ title, subtitle, value, footer, highlight = false, height = 280 }: GaugeProps) {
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
    const val = value ?? null
    const empty = val == null
    const color = empty ? '#94a3b8' : val < 60 ? RED : val < 80 ? '#a16207' : GREEN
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
            max: 100,
            splitNumber: 5,
            radius: '95%',
            axisLine: {
              lineStyle: {
                width: 26,
                color: [
                  [0.6, RED],
                  [0.8, YELLOW],
                  [1, GREEN],
                ],
              },
            },
            pointer: { length: '68%', width: 6, itemStyle: { color: '#1f2937' } },
            axisTick: { distance: -30, length: 6, lineStyle: { color: '#fff', width: 2 } },
            splitLine: { distance: -30, length: 14, lineStyle: { color: '#fff', width: 3 } },
            axisLabel: { distance: -44, color: '#334155', fontSize: 11 },
            anchor: { show: true, size: 18, itemStyle: { color: '#1f2937' } },
            title: { offsetCenter: [0, '44%'], fontSize: 12, color: '#475569' },
            detail: {
              valueAnimation: !empty,
              formatter: empty ? 'ไม่มีข้อมูล' : (v: number) => `${(v ?? 0).toFixed(1)}%`,
              color: empty ? '#cbd5e1' : color,
              fontSize: empty ? 20 : 30,
              fontWeight: 'bold',
              offsetCenter: [0, '18%'],
            },
            data: [{ value: empty ? 0 : val, name: footer ?? '' }],
          },
        ],
        graphic: highlight
          ? [
              {
                type: 'rect',
                shape: { x: 2, y: 2, width: ref.current?.clientWidth ?? 0 - 4, height: height - 4 },
                style: { fill: 'none', stroke: '#2563eb', lineWidth: 2, lineDash: [6, 4] },
              },
            ]
          : [],
      },
      true,
    )
  }, [title, subtitle, value, footer, highlight, height])

  return <div ref={ref} style={{ width: '100%', height }} />
}