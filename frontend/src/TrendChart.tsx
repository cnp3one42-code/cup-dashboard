import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ECharts } from 'echarts/core'

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

export type TrendChartProps = {
  labels: string[]
  overall: (number | null)[]
  selection: (number | null)[]
  kpiLabel: string
  decimals: number
  height?: number
}

export default function TrendChart({ labels, overall, selection, kpiLabel, decimals, height = 280 }: TrendChartProps) {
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
    const f = (v: number | null) => (v == null ? null : Number(v.toFixed(decimals)))
    chart.current.setOption(
      {
        color: ['#0f3d6e', '#b45309'],
        tooltip: { trigger: 'axis', valueFormatter: (v: number) => (v == null ? '–' : String(v)) },
        legend: { data: ['Overall', 'กลุ่มที่เลือก'] },
        grid: { left: 48, right: 24, top: 40, bottom: 40 },
        xAxis: { type: 'category', data: labels },
        yAxis: { type: 'value', name: kpiLabel, nameTextStyle: { align: 'right' } },
        series: [
          { name: 'Overall', type: 'line', data: overall.map(f), smooth: true, symbolSize: 8 },
          { name: 'กลุ่มที่เลือก', type: 'line', data: selection.map(f), smooth: true, symbolSize: 8 },
        ],
      },
      true,
    )
  }, [labels, overall, selection, kpiLabel, decimals])

  return <div ref={ref} style={{ width: '100%', height }} />
}