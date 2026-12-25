import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { AddToWatchlistControl } from '../components/AddToWatchlistControl'
import { DataTable, type DataTableColumn } from '../components/DataTable'
import { EmptyState } from '../components/EmptyState'
import { ErrorBanner } from '../components/ErrorBanner'
import { PageHeader } from '../components/PageHeader'
import { PriceChart, type PriceChartPoint } from '../components/PriceChart'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { StatusPill } from '../components/StatusPill'
import { useDebounce } from '../hooks/useDebounce'
import { getCompanyHistory, screenCompanies } from '../services/companyService'
import type { Exchange } from '../types/api'
import type {
  CompanyHistoryBar,
  CompanyHistoryResponse,
  CompanyScreenerItem,
} from '../types/company'
import { normalizeApiError } from '../utils/errors'
import {
  formatDate,
  formatDecimal,
  formatINR,
  formatMarketCapCr,
  formatPercentChange,
  formatVolume,
  parseDecimal,
} from '../utils/format'

const RANGE_OPTIONS = [
  { label: '30D', days: 30 },
  { label: '90D', days: 90 },
  { label: '180D', days: 180 },
  { label: '365D', days: 365 },
] as const

function parseExchangeParam(raw: string | null): Exchange | undefined {
  if (!raw) return undefined
  const upper = raw.trim().toUpperCase()
  if (upper === 'NSE' || upper === 'BSE') {
    return upper
  }
  return undefined
}

function movementClass(value: string | number | null | undefined): string {
  const num = parseDecimal(value)
  if (num === null || num === 0) {
    return 'text-secondary'
  }
  return num > 0 ? 'text-gain' : 'text-loss'
}

const OHLCV_COLUMNS: readonly DataTableColumn<CompanyHistoryBar>[] = [
  {
    key: 'date',
    header: 'Date',
    render: (row) => (
      <span className="font-mono text-secondary">{formatDate(row.date)}</span>
    ),
  },
  {
    key: 'open',
    header: 'Open',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-primary">
        {formatINR(row.open)}
      </span>
    ),
  },
  {
    key: 'high',
    header: 'High',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-primary">
        {formatINR(row.high)}
      </span>
    ),
  },
  {
    key: 'low',
    header: 'Low',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-primary">
        {formatINR(row.low)}
      </span>
    ),
  },
  {
    key: 'close',
    header: 'Close',
    align: 'right',
    render: (row) => (
      <span className="font-mono font-medium tabular-nums text-primary">
        {formatINR(row.close)}
      </span>
    ),
  },
  {
    key: 'volume',
    header: 'Volume',
    align: 'right',
    render: (row) => (
      <span className="font-mono tabular-nums text-secondary">
        {formatVolume(row.volume)}
      </span>
    ),
  },
]

export default function CompanyPage() {
  const { symbol: routeSymbol } = useParams<{ symbol?: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()

  const activeSymbol = routeSymbol ? routeSymbol.trim().toUpperCase() : ''
  const activeExchange = parseExchangeParam(searchParams.get('exchange'))

  const [syncedSymbol, setSyncedSymbol] = useState<string>(activeSymbol)
  const [searchText, setSearchText] = useState<string>(activeSymbol)
  const debouncedSearch = useDebounce(searchText, 250)
  const [suggestions, setSuggestions] = useState<CompanyScreenerItem[]>([])
  const [suggestionsOpen, setSuggestionsOpen] = useState<boolean>(false)

  if (activeSymbol !== syncedSymbol) {
    setSyncedSymbol(activeSymbol)
    setSearchText(activeSymbol)
    setSuggestionsOpen(false)
  }

  const [days, setDays] = useState<number>(90)
  const [data, setData] = useState<CompanyHistoryResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(Boolean(activeSymbol))
  const [errorCode, setErrorCode] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [reloadNonce, setReloadNonce] = useState<number>(0)

  const requestIdRef = useRef<number>(0)
  const searchRequestIdRef = useRef<number>(0)

  useEffect(() => {
    const trimmed = debouncedSearch.trim()
    if (!trimmed) {
      return
    }
    const reqId = ++searchRequestIdRef.current
    let active = true

    screenCompanies({ q: trimmed, page_size: 8, sort_by: 'market_cap_cr', sort_dir: 'desc' })
      .then((res) => {
        if (active && searchRequestIdRef.current === reqId) {
          setSuggestions(res.items)
        }
      })
      .catch(() => {
        if (active && searchRequestIdRef.current === reqId) {
          setSuggestions([])
        }
      })

    return () => {
      active = false
    }
  }, [debouncedSearch])

  useEffect(() => {
    if (!activeSymbol) {
      return
    }
    const reqId = ++requestIdRef.current
    let active = true

    getCompanyHistory(activeSymbol, days, activeExchange)
      .then((res) => {
        if (active && requestIdRef.current === reqId) {
          setData(res)
          setErrorCode(null)
          setErrorMessage(null)
        }
      })
      .catch((err: unknown) => {
        if (active && requestIdRef.current === reqId) {
          const normalized = normalizeApiError(err)
          setData(null)
          setErrorCode(normalized.code)
          setErrorMessage(normalized.message)
        }
      })
      .finally(() => {
        if (active && requestIdRef.current === reqId) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [activeSymbol, activeExchange, days, reloadNonce])

  const navigateToCompany = useCallback(
    (symbol: string, exchange?: Exchange) => {
      const clean = symbol.trim().toUpperCase()
      if (!clean) return
      setLoading(true)
      setErrorCode(null)
      setErrorMessage(null)
      setSuggestionsOpen(false)
      if (clean === activeSymbol && exchange === activeExchange) {
        setReloadNonce((nonce) => nonce + 1)
        return
      }
      const query = exchange ? `?exchange=${exchange}` : ''
      navigate(`/company/${encodeURIComponent(clean)}${query}`)
    },
    [activeExchange, activeSymbol, navigate],
  )

  const handleSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = searchText.trim()
    if (!trimmed) return
    if (visibleSuggestions.length === 1) {
      navigateToCompany(visibleSuggestions[0].symbol, visibleSuggestions[0].exchange)
      return
    }
    navigateToCompany(trimmed, activeExchange)
  }

  const handleExchangeSelect = (exchangeValue: string) => {
    if (!activeSymbol) return
    const nextExchange: Exchange | undefined =
      exchangeValue === 'NSE' || exchangeValue === 'BSE'
        ? exchangeValue
        : undefined
    if (nextExchange === activeExchange) return
    setLoading(true)
    setErrorCode(null)
    setErrorMessage(null)
    if (nextExchange) {
      setSearchParams({ exchange: nextExchange })
    } else {
      setSearchParams({})
    }
  }

  const visibleSuggestions = debouncedSearch.trim() ? suggestions : []
  const company = activeSymbol ? data?.company ?? null : null

  const chartPoints = useMemo<PriceChartPoint[]>(() => {
    if (!activeSymbol || !data) return []
    return data.history.map((bar) => ({
      date: bar.date,
      value: bar.close,
    }))
  }, [activeSymbol, data])

  const recentOhlcv = useMemo<CompanyHistoryBar[]>(() => {
    if (!activeSymbol || !data) return []
    return [...data.history].reverse().slice(0, 15)
  }, [activeSymbol, data])

  const chartPositive = useMemo(() => {
    const num = parseDecimal(company?.change_pct)
    return num === null ? true : num >= 0
  }, [company])

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader
        title="Company Research"
        subtitle="Simulated equity profile, valuation ratios, and historical OHLCV series."
        meta={<SimulatedDataBadge />}
      />

      <section
        aria-label="Company selection"
        className="border border-hairline bg-surface p-3.5"
      >
        <form
          onSubmit={handleSearchSubmit}
          className="flex flex-wrap items-end gap-2.5"
        >
          <div className="relative min-w-60 flex-1">
            <label
              htmlFor="company-search"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Search Symbol or Company Name
            </label>
            <input
              id="company-search"
              type="text"
              value={searchText}
              onFocus={() => setSuggestionsOpen(true)}
              onChange={(event) => {
                setSearchText(event.target.value)
                setSuggestionsOpen(true)
              }}
              placeholder="e.g. TCS, INFY, Reliance..."
              maxLength={64}
              className="w-full border border-hairline bg-canvas px-3 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
            {suggestionsOpen && visibleSuggestions.length > 0 && (
              <ul
                aria-label="Matching companies"
                className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto border border-hairline bg-elevated shadow-lg"
              >
                {visibleSuggestions.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => navigateToCompany(item.symbol, item.exchange)}
                      className="flex w-full items-center justify-between gap-3 border-b border-hairline/60 px-3 py-2 text-left text-xs transition-colors last:border-b-0 hover:bg-surface"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-primary">
                          {item.symbol}
                        </span>
                        <span className="ml-1.5 font-mono text-[10px] text-secondary">
                          {item.exchange}
                        </span>
                        <span className="ml-2 truncate text-secondary">
                          {item.name}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono tabular-nums text-primary">
                        {formatINR(item.last_price)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="w-32">
            <label
              htmlFor="company-exchange"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Exchange
            </label>
            <select
              id="company-exchange"
              value={activeExchange ?? ''}
              onChange={(event) => handleExchangeSelect(event.target.value)}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
            >
              <option value="">Auto</option>
              <option value="NSE">NSE</option>
              <option value="BSE">BSE</option>
            </select>
          </div>

          <button
            type="submit"
            className="border border-accent/60 bg-elevated px-4 py-1.5 font-mono text-xs uppercase tracking-wider text-primary transition-colors hover:border-accent hover:bg-accent/15"
          >
            Load
          </button>
        </form>
      </section>

      {!activeSymbol && (
        <EmptyState
          title="Select a company to inspect"
          description="Search by trading symbol (such as TCS, INFY, HDFCBANK) or company name above to view its simulated fundamentals and historical price series."
          badge={<StatusPill tone="accent">READY</StatusPill>}
        />
      )}

      {activeSymbol && loading && (
        <div className="border border-hairline bg-surface px-4 py-12 text-center font-mono text-xs text-secondary">
          LOADING COMPANY RESEARCH FOR {activeSymbol}...
        </div>
      )}

      {activeSymbol && !loading && errorCode === 'CONFLICT' && (
        <div className="space-y-3 border border-warning/40 bg-warning/10 p-4">
          <div className="space-y-1">
            <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-warning">
              Exchange Selection Required (409)
            </p>
            <p className="text-xs text-primary">
              Multiple listings exist for{' '}
              <span className="font-mono font-semibold">{activeSymbol}</span>.
              Select an exchange to continue:
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => handleExchangeSelect('NSE')}
              className="border border-accent/60 bg-surface px-3 py-1.5 font-mono text-xs text-primary hover:bg-elevated"
            >
              Load {activeSymbol} (NSE)
            </button>
            <button
              type="button"
              onClick={() => handleExchangeSelect('BSE')}
              className="border border-accent/60 bg-surface px-3 py-1.5 font-mono text-xs text-primary hover:bg-elevated"
            >
              Load {activeSymbol} (BSE)
            </button>
          </div>
        </div>
      )}

      {activeSymbol && !loading && errorMessage && errorCode !== 'CONFLICT' && (
        <ErrorBanner
          title={errorCode === 'NOT_FOUND' ? 'Company Not Found' : 'Research Error'}
          message={errorMessage}
          onRetry={
            errorCode === 'NOT_FOUND'
              ? undefined
              : () => {
                  setLoading(true)
                  setReloadNonce((n) => n + 1)
                }
          }
        />
      )}

      {company && (
        <>
          <section
            aria-label="Company profile summary"
            className="border border-hairline bg-surface p-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-hairline pb-3.5">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold text-primary">
                    {company.name}
                  </h2>
                  <StatusPill tone="accent">{company.symbol}</StatusPill>
                  <StatusPill tone="neutral">{company.exchange}</StatusPill>
                </div>
                <p className="text-xs text-secondary">
                  {company.sector} &middot; {company.industry}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-4">
                <div className="text-right">
                  <div className="font-mono text-xl font-semibold tabular-nums text-primary">
                    {formatINR(company.last_price)}
                  </div>
                  <div
                    className={`font-mono text-xs font-medium tabular-nums ${movementClass(company.change_pct)}`}
                  >
                    {formatPercentChange(company.change_pct)}
                  </div>
                </div>
                <AddToWatchlistControl
                  companyId={company.id}
                  symbol={company.symbol}
                />
              </div>
            </div>

            <dl className="mt-3.5 grid grid-cols-2 gap-px border border-hairline bg-hairline sm:grid-cols-4 lg:grid-cols-7">
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  MCap (Cr)
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {formatMarketCapCr(company.market_cap_cr, 0)}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  P/E Ratio
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {formatDecimal(company.pe_ratio, 2)}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  P/B Ratio
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {formatDecimal(company.pb_ratio, 2)}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  ROE %
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {company.roe_pct !== null
                    ? `${formatDecimal(company.roe_pct, 2)}%`
                    : '—'}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  Div Yield
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {company.dividend_yield_pct !== null
                    ? `${formatDecimal(company.dividend_yield_pct, 2)}%`
                    : '—'}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  52W High
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {formatINR(company.week_52_high)}
                </dd>
              </div>
              <div className="bg-surface px-3 py-2">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                  52W Low
                </dt>
                <dd className="mt-1 font-mono text-xs font-semibold tabular-nums text-primary">
                  {formatINR(company.week_52_low)}
                </dd>
              </div>
            </dl>

            {(company.description || company.website) && (
              <div className="mt-3 space-y-1 border-t border-hairline pt-3 text-xs text-secondary">
                {company.description && <p>{company.description}</p>}
                {company.website && (
                  <p className="font-mono text-[11px] text-accent">
                    {company.website}
                  </p>
                )}
              </div>
            )}
          </section>

          <section
            aria-label="Historical price chart"
            className="border border-hairline bg-surface"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                Price History ({company.symbol} · {company.exchange})
              </h2>

              <div
                className="flex items-center gap-1"
                role="group"
                aria-label="Historical range"
              >
                {RANGE_OPTIONS.map((option) => (
                  <button
                    key={option.days}
                    type="button"
                    onClick={() => {
                      if (days !== option.days) {
                        setLoading(true)
                        setDays(option.days)
                      }
                    }}
                    aria-pressed={days === option.days}
                    className={`border px-2 py-0.5 font-mono text-[11px] transition-colors ${
                      days === option.days
                        ? 'border-accent bg-elevated text-accent'
                        : 'border-hairline bg-surface text-secondary hover:text-primary'
                    }`}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
            </div>

            {!loading &&
              data &&
              data.history.length > 0 &&
              data.history.length < days && (
                <div
                  role="status"
                  className="border-b border-hairline bg-warning/10 px-3.5 py-2 font-mono text-[11px] text-warning"
                >
                  Limited history: the simulated dataset contains only{' '}
                  {data.history.length} trading sessions (
                  {formatDate(data.history[0].date)} &ndash;{' '}
                  {formatDate(data.history[data.history.length - 1].date)}) for
                  this selection, not the full {days}D range. Showing all
                  available sessions.
                </div>
              )}

            <div className="p-2">
              <PriceChart
                data={chartPoints}
                height={320}
                isPositive={chartPositive}
                loading={loading}
                emptyMessage="No historical price bars available for this company."
              />
            </div>
          </section>

          <section
            aria-label="Recent OHLCV history"
            className="border border-hairline bg-surface"
          >
            <div className="flex items-center justify-between border-b border-hairline px-3.5 py-2">
              <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                Recent OHLCV Bars
              </h2>
              <span className="font-mono text-[10px] text-secondary">
                LATEST {recentOhlcv.length} SESSIONS
              </span>
            </div>
            <DataTable
              columns={OHLCV_COLUMNS}
              rows={recentOhlcv}
              getRowKey={(row) => row.date}
              emptyMessage="No OHLCV sessions returned."
            />
          </section>
        </>
      )}
    </div>
  )
}
