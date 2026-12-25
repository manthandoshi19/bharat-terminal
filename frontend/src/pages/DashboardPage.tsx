import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { DataTable, type DataTableColumn } from '../components/DataTable'
import { EmptyState } from '../components/EmptyState'
import { ErrorBanner } from '../components/ErrorBanner'
import { MetricCard, type MetricTone } from '../components/MetricCard'
import { PageHeader } from '../components/PageHeader'
import { PriceChart, type PriceChartPoint } from '../components/PriceChart'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { StatusPill } from '../components/StatusPill'
import { getIndexHistory, getMarketDashboard } from '../services/marketService'
import type {
  IndexHistoryResponse,
  MarketDashboardResponse,
  MarketMover,
  SectorOverview,
} from '../types/market'
import { normalizeApiError } from '../utils/errors'
import {
  formatDecimal,
  formatINR,
  formatMarketCapCr,
  formatPercentChange,
  parseDecimal,
} from '../utils/format'

const RANGE_OPTIONS = [
  { label: '1M', days: 30 },
  { label: '3M', days: 90 },
  { label: '6M', days: 180 },
  { label: '1Y', days: 365 },
] as const

interface IndexHistoryRequest {
  symbol: string
  days: number
  reloadNonce: number
}

interface IndexHistoryError {
  request: IndexHistoryRequest
  message: string
}

function movementTone(value: string | number | null | undefined): MetricTone {
  const num = parseDecimal(value)
  if (num === null || num === 0) {
    return 'neutral'
  }
  return num > 0 ? 'positive' : 'negative'
}

function movementTextClass(value: string | number | null | undefined): string {
  const tone = movementTone(value)
  if (tone === 'positive') {
    return 'text-gain'
  }
  if (tone === 'negative') {
    return 'text-loss'
  }
  return 'text-secondary'
}

const SECTOR_COLUMNS: readonly DataTableColumn<SectorOverview>[] = [
  {
    key: 'sector',
    header: 'Sector',
    render: (row) => (
      <span className="font-medium text-primary">{row.sector}</span>
    ),
  },
  {
    key: 'company_count',
    header: 'Cos',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-secondary">
        {row.company_count}
      </span>
    ),
  },
  {
    key: 'total_market_cap_cr',
    header: 'MCap (Cr)',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-primary">
        {formatMarketCapCr(row.total_market_cap_cr, 0)}
      </span>
    ),
  },
  {
    key: 'avg_change_pct',
    header: 'Avg %',
    align: 'right',
    render: (row) => (
      <span
        className={`font-mono font-medium tabular-nums ${movementTextClass(row.avg_change_pct)}`}
      >
        {formatPercentChange(row.avg_change_pct)}
      </span>
    ),
  },
  {
    key: 'breadth',
    header: 'A / D',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums">
        <span className="text-gain">{row.advancers}</span>
        <span className="text-secondary"> / </span>
        <span className="text-loss">{row.decliners}</span>
      </span>
    ),
  },
]

const MOVER_COLUMNS: readonly DataTableColumn<MarketMover>[] = [
  {
    key: 'symbol',
    header: 'Symbol',
    render: (row) => (
      <div>
        <Link
          to={`/company/${encodeURIComponent(row.symbol)}?exchange=${row.exchange}`}
          className="font-mono font-semibold text-accent transition-colors hover:text-primary"
        >
          {row.symbol}
        </Link>
        <span className="ml-1.5 font-mono text-[10px] text-secondary">
          {row.exchange}
        </span>
      </div>
    ),
  },
  {
    key: 'name',
    header: 'Company',
    render: (row) => (
      <span className="block max-w-44 truncate text-secondary" title={row.name}>
        {row.name}
      </span>
    ),
  },
  {
    key: 'last_price',
    header: 'Price',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-primary">
        {formatINR(row.last_price)}
      </span>
    ),
  },
  {
    key: 'change_pct',
    header: 'Chg %',
    align: 'right',
    render: (row) => (
      <span
        className={`font-mono font-medium tabular-nums ${movementTextClass(row.change_pct)}`}
      >
        {formatPercentChange(row.change_pct)}
      </span>
    ),
  },
]

export default function DashboardPage() {
  const [dashboard, setDashboard] = useState<MarketDashboardResponse | null>(
    null,
  )
  const [dashboardLoading, setDashboardLoading] = useState<boolean>(true)
  const [dashboardError, setDashboardError] = useState<string | null>(null)

  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null)
  const [selectedDays, setSelectedDays] = useState<number>(90)

  const [historyData, setHistoryData] = useState<IndexHistoryResponse | null>(
    null,
  )
  const [completedHistoryRequest, setCompletedHistoryRequest] =
    useState<IndexHistoryRequest | null>(null)
  const [historyErrorState, setHistoryErrorState] =
    useState<IndexHistoryError | null>(null)
  const [historyReloadNonce, setHistoryReloadNonce] = useState<number>(0)
  const historyRequestIdRef = useRef<number>(0)
  const dashboardRequestIdRef = useRef<number>(0)

  const historyRequest = useMemo<IndexHistoryRequest | null>(() => {
    if (!selectedSymbol) {
      return null
    }
    return {
      symbol: selectedSymbol,
      days: selectedDays,
      reloadNonce: historyReloadNonce,
    }
  }, [selectedSymbol, selectedDays, historyReloadNonce])
  const historyLoading =
    historyRequest !== null && completedHistoryRequest !== historyRequest
  const historyError =
    historyRequest !== null && historyErrorState?.request === historyRequest
      ? historyErrorState.message
      : null

  const applyDashboardData = useCallback((data: MarketDashboardResponse) => {
    setDashboard(data)
    setSelectedSymbol((current) => {
      if (current && data.indices.some((idx) => idx.symbol === current)) {
        return current
      }
      return data.indices[0]?.symbol ?? null
    })
  }, [])

  const loadDashboard = useCallback(async () => {
    const requestId = ++dashboardRequestIdRef.current
    setDashboardLoading(true)
    setDashboardError(null)
    try {
      const data = await getMarketDashboard()
      if (dashboardRequestIdRef.current !== requestId) {
        return
      }
      applyDashboardData(data)
    } catch (error) {
      if (dashboardRequestIdRef.current === requestId) {
        setDashboardError(normalizeApiError(error).message)
      }
    } finally {
      if (dashboardRequestIdRef.current === requestId) {
        setDashboardLoading(false)
      }
    }
  }, [applyDashboardData])

  useEffect(() => {
    const requestId = ++dashboardRequestIdRef.current
    let active = true
    getMarketDashboard()
      .then((data) => {
        if (active && dashboardRequestIdRef.current === requestId) {
          applyDashboardData(data)
        }
      })
      .catch((error: unknown) => {
        if (active && dashboardRequestIdRef.current === requestId) {
          setDashboardError(normalizeApiError(error).message)
        }
      })
      .finally(() => {
        if (active && dashboardRequestIdRef.current === requestId) {
          setDashboardLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [applyDashboardData])

  useEffect(() => {
    if (!historyRequest) {
      historyRequestIdRef.current += 1
      return
    }
    const requestId = ++historyRequestIdRef.current
    let active = true

    getIndexHistory(historyRequest.symbol, historyRequest.days)
      .then((data) => {
        if (active && historyRequestIdRef.current === requestId) {
          setHistoryData(data)
          setHistoryErrorState(null)
        }
      })
      .catch((error: unknown) => {
        if (active && historyRequestIdRef.current === requestId) {
          setHistoryErrorState({
            request: historyRequest,
            message: normalizeApiError(error).message,
          })
        }
      })
      .finally(() => {
        if (active && historyRequestIdRef.current === requestId) {
          setCompletedHistoryRequest(historyRequest)
        }
      })

    return () => {
      active = false
    }
  }, [historyRequest])

  const selectedIndex = useMemo(
    () =>
      dashboard?.indices.find((idx) => idx.symbol === selectedSymbol) ?? null,
    [dashboard, selectedSymbol],
  )

  const chartPoints = useMemo<PriceChartPoint[]>(() => {
    if (!selectedSymbol || !historyData) {
      return []
    }
    return historyData.history.map((bar) => ({
      date: bar.date,
      value: bar.close,
    }))
  }, [selectedSymbol, historyData])

  const chartPositive = useMemo(() => {
    const num = parseDecimal(selectedIndex?.change_pct)
    return num === null ? true : num >= 0
  }, [selectedIndex])

  const handleSelectSymbol = (symbol: string) => {
    if (symbol !== selectedSymbol) {
      setSelectedSymbol(symbol)
    }
  }

  const handleSelectDays = (days: number) => {
    if (days !== selectedDays) {
      setSelectedDays(days)
    }
  }

  const handleRefresh = () => {
    void loadDashboard()
    setHistoryReloadNonce((nonce) => nonce + 1)
  }

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader
        title="Market Dashboard"
        subtitle="Simulated Indian market indices, sector breadth, and equity movers."
        meta={
          dashboard?.is_simulated !== false ? (
            <SimulatedDataBadge />
          ) : undefined
        }
        actions={
          <button
            type="button"
            onClick={handleRefresh}
            disabled={dashboardLoading}
            className="border border-hairline bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {dashboardLoading ? 'Refreshing...' : 'Refresh'}
          </button>
        }
      />

      {dashboardError && (
        <ErrorBanner
          title="Market Dashboard Error"
          message={dashboardError}
          onRetry={() => void loadDashboard()}
        />
      )}

      {dashboardLoading && !dashboard && (
        <div className="border border-hairline bg-surface px-4 py-12 text-center font-mono text-xs text-secondary">
          LOADING MARKET DASHBOARD...
        </div>
      )}

      {!dashboardLoading &&
        !dashboardError &&
        dashboard &&
        dashboard.indices.length === 0 &&
        dashboard.sectors.length === 0 && (
          <EmptyState
            title="No market data available"
            description="The backend returned no simulated indices or companies. Run the Phase 2 seed script to populate simulated market data."
            badge={<StatusPill tone="warning">EMPTY</StatusPill>}
          />
        )}

      {dashboard && (
        <>
          {dashboard.indices.length > 0 && (
            <section aria-label="Market indices">
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {dashboard.indices.map((index) => (
                  <MetricCard
                    key={index.id}
                    label={index.name}
                    sublabel={`${index.symbol} · ${index.exchange}`}
                    value={formatDecimal(index.last_value, 2)}
                    delta={formatPercentChange(index.change_pct)}
                    tone={movementTone(index.change_pct)}
                    selected={index.symbol === selectedSymbol}
                    onClick={() => handleSelectSymbol(index.symbol)}
                    badge={
                      index.is_simulated ? (
                        <span className="font-mono text-[9px] uppercase tracking-wider text-warning">
                          SIM
                        </span>
                      ) : undefined
                    }
                  />
                ))}
              </div>
            </section>
          )}

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
            <section
              aria-label="Index history chart"
              className="border border-hairline bg-surface xl:col-span-8"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2">
                <div className="flex flex-wrap items-baseline gap-2.5">
                  <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                    {selectedIndex
                      ? `${selectedIndex.name} (${selectedIndex.symbol})`
                      : 'Index History'}
                  </h2>
                  {selectedIndex && (
                    <span
                      className={`font-mono text-xs tabular-nums ${movementTextClass(selectedIndex.change_pct)}`}
                    >
                      {formatDecimal(selectedIndex.last_value, 2)} (
                      {formatPercentChange(selectedIndex.change_pct)})
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1" role="group" aria-label="Chart range">
                  {RANGE_OPTIONS.map((option) => (
                    <button
                      key={option.label}
                      type="button"
                      onClick={() => handleSelectDays(option.days)}
                      aria-pressed={selectedDays === option.days}
                      className={`border px-2 py-0.5 font-mono text-[11px] transition-colors ${
                        selectedDays === option.days
                          ? 'border-accent bg-elevated text-accent'
                          : 'border-hairline bg-surface text-secondary hover:text-primary'
                      }`}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              </div>

              {historyError ? (
                <div className="p-3.5">
                  <ErrorBanner
                    title="Index History Error"
                    message={historyError}
                    onRetry={
                      selectedSymbol
                        ? () => setHistoryReloadNonce((nonce) => nonce + 1)
                        : undefined
                    }
                  />
                </div>
              ) : (
                <div className="p-2">
                  <PriceChart
                    data={chartPoints}
                    height={300}
                    isPositive={chartPositive}
                    loading={historyLoading}
                    emptyMessage="No historical index bars available for this selection."
                  />
                </div>
              )}
            </section>

            <section
              aria-label="Sector overview"
              className="border border-hairline bg-surface xl:col-span-4"
            >
              <div className="flex items-center justify-between border-b border-hairline px-3.5 py-2">
                <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                  Sector Overview
                </h2>
                <span className="font-mono text-[10px] text-secondary">
                  {dashboard.sectors.length} SECTORS
                </span>
              </div>
              <DataTable
                columns={SECTOR_COLUMNS}
                rows={dashboard.sectors}
                getRowKey={(row) => row.sector}
                emptyMessage="No sector summary data available."
              />
            </section>
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <section
              aria-label="Top movers"
              className="border border-hairline bg-surface"
            >
              <div className="flex items-center justify-between border-b border-hairline px-3.5 py-2">
                <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                  Top Movers
                </h2>
                <span className="font-mono text-[10px] text-secondary">
                  HIGHEST % CHANGE
                </span>
              </div>
              <DataTable
                columns={MOVER_COLUMNS}
                rows={dashboard.top_gainers}
                getRowKey={(row) => row.id}
                emptyMessage="No top mover records available."
              />
            </section>

            <section
              aria-label="Bottom movers"
              className="border border-hairline bg-surface"
            >
              <div className="flex items-center justify-between border-b border-hairline px-3.5 py-2">
                <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                  Bottom Movers
                </h2>
                <span className="font-mono text-[10px] text-secondary">
                  LOWEST % CHANGE
                </span>
              </div>
              <DataTable
                columns={MOVER_COLUMNS}
                rows={dashboard.top_losers}
                getRowKey={(row) => row.id}
                emptyMessage="No bottom mover records available."
              />
            </section>
          </div>
        </>
      )}
    </div>
  )
}
