import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ECharts } from 'echarts/core'

echarts.use([BarChart, GridComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

export type OverviewChartProps = {
  unitNames: string[]
  unitValues: (number | null)[]
  overallValue: number | null
  selectionValue: number | null
  kpiLabel: string
  decimals: number
  height?: number
}

export default function OverviewChart({ unitNames, unitValues, overallValue, selectionValue, kpiLabel, decimals, height = 340 }: OverviewChartProps) {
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
    const labels = unitNames
    const values = unitValues.map((v) => (v == null ? null : Number(v.toFixed(decimals))))
    const lines: unknown[] = []
    if (overallValue != null) {
      lines.push({ yAxis: Number(overallValue.toFixed(decimals)), label: { formatter: `Overall ${overallValue.toFixed(decimals)}`, position: 'insideEndTop' }, lineStyle: { color: '#0f3d6e', type: 'dashed' } })
    }
    if (selectionValue != null) {
      lines.push({ yAxis: Number(selectionValue.toFixed(decimals)), label: { formatter: `เลือก ${selectionValue.toFixed(decimals)}`, position: 'insideEndTop' }, lineStyle: { color: '#b45309', type: 'dotted' } })
    }
    chart.current.setOption(
      {
        color: ['#2e7dae'],
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: number) => (v == null ? '–' : String(v)) },
        grid: { left: 48, right: 24, top: 40, bottom: 80 },
        xAxis: {
          type: 'category',
          data: labels,
          axisLabel: { rotate: 35, interval: 0, fontSize: 10 },
        },
        yAxis: { type: 'value', name: kpiLabel, nameTextStyle: { align: 'right' } },
        series: [
          {
            name: kpiLabel,
            type: 'bar',
            data: values,
            itemStyle: { color: '#2e7dae', borderRadius: [3, 3, 0, 0] },
            markLine: { symbol: 'none', data: lines, label: { fontSize: 10 } },
          },
        ],
      },
      true,
    )
  }, [unitNames, unitValues, overallValue, selectionValue, kpiLabel, decimals])

  return <div ref={ref} style={{ width: '100%', height }} />
}