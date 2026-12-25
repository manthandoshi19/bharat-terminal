import { useEffect, useMemo, useRef } from 'react'
import {
  AreaSeries,
  ColorType,
  createChart,
  type Time,
} from 'lightweight-charts'
import type { DecimalValue } from '../types/api'
import { parseDecimal } from '../utils/format'

export interface PriceChartPoint {
  date: string
  value: DecimalValue
}

interface PriceChartProps {
  data: readonly PriceChartPoint[]
  height?: number
  isPositive?: boolean
  loading?: boolean
  emptyMessage?: string
}

export function PriceChart({
  data,
  height = 300,
  isPositive = true,
  loading = false,
  emptyMessage = 'No historical data available.',
}: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)

  const seriesData = useMemo(() => {
    const valid: Array<{ time: Time; value: number }> = []
    for (const point of data) {
      const numeric = parseDecimal(point.value)
      if (numeric === null || !point.date) {
        continue
      }
      valid.push({
        time: point.date as Time,
        value: numeric,
      })
    }
    return valid
  }, [data])

  useEffect(() => {
    const container = containerRef.current
    if (!container || loading || seriesData.length === 0) {
      return
    }

    container.innerHTML = ''

    const lineColor = isPositive ? '#22c55e' : '#ef4444'
    const topColor = isPositive
      ? 'rgba(34, 197, 94, 0.24)'
      : 'rgba(239, 68, 68, 0.24)'
    const bottomColor = isPositive
      ? 'rgba(34, 197, 94, 0.0)'
      : 'rgba(239, 68, 68, 0.0)'

    const chart = createChart(container, {
      width: container.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: '#111622' },
        textColor: '#8b949e',
        fontFamily: '"JetBrains Mono", ui-monospace, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#1b2333' },
        horzLines: { color: '#1b2333' },
      },
      rightPriceScale: {
        borderColor: '#232c3d',
      },
      timeScale: {
        borderColor: '#232c3d',
        timeVisible: false,
      },
      crosshair: {
        vertLine: { color: '#38bdf8', width: 1, labelBackgroundColor: '#181f2e' },
        horzLine: { color: '#38bdf8', width: 1, labelBackgroundColor: '#181f2e' },
      },
    })

    const series = chart.addSeries(AreaSeries, {
      lineColor,
      topColor,
      bottomColor,
      lineWidth: 2,
      priceLineVisible: false,
    })

    series.setData(seriesData)
    chart.timeScale().fitContent()

    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) {
        return
      }
      const nextWidth = Math.floor(entry.contentRect.width)
      if (nextWidth > 0) {
        chart.applyOptions({ width: nextWidth })
      }
    })
    resizeObserver.observe(container)

    return () => {
      resizeObserver.disconnect()
      chart.remove()
      container.innerHTML = ''
    }
  }, [seriesData, height, isPositive, loading])

  const showPlaceholder = loading || seriesData.length === 0

  return (
    <div className="relative w-full" style={{ height }}>
      <div
        ref={containerRef}
        style={{ height }}
        className={`w-full overflow-hidden ${showPlaceholder ? 'invisible' : ''}`}
      />
      {loading ? (
        <div className="absolute inset-0 flex items-center justify-center bg-surface font-mono text-xs text-secondary">
          LOADING SERIES...
        </div>
      ) : seriesData.length === 0 ? (
        <div className="absolute inset-0 flex items-center justify-center bg-surface px-4 text-center text-xs text-secondary">
          {emptyMessage}
        </div>
      ) : null}
    </div>
  )
}
