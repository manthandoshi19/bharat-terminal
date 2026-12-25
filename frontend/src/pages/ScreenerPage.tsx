import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { DataTable, type DataTableColumn } from '../components/DataTable'
import { EmptyState } from '../components/EmptyState'
import { ErrorBanner } from '../components/ErrorBanner'
import { PageHeader } from '../components/PageHeader'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { StatusPill } from '../components/StatusPill'
import { useDebounce } from '../hooks/useDebounce'
import { screenCompanies } from '../services/companyService'
import { getMarketDashboard } from '../services/marketService'
import { addWatchlistItem, listWatchlists } from '../services/watchlistService'
import type { Exchange, SortDirection } from '../types/api'
import type {
  CompanyScreenerItem,
  ScreenerParams,
  ScreenerResponse,
} from '../types/company'
import type { WatchlistResponse } from '../types/watchlist'
import { normalizeApiError } from '../utils/errors'
import {
  formatDecimal,
  formatINR,
  formatMarketCapCr,
  formatPercentChange,
  parseDecimal,
} from '../utils/format'

type ScreenerSortKey =
  | 'symbol'
  | 'name'
  | 'sector'
  | 'last_price'
  | 'change_pct'
  | 'pe_ratio'
  | 'roe_pct'
  | 'market_cap_cr'
  | 'dividend_yield_pct'

const DEFAULT_SORT_BY: ScreenerSortKey = 'market_cap_cr'
const DEFAULT_SORT_DIR: SortDirection = 'desc'
const DEFAULT_PAGE_SIZE = 20

function movementClass(value: string | number | null | undefined): string {
  const num = parseDecimal(value)
  if (num === null || num === 0) {
    return 'text-secondary'
  }
  return num > 0 ? 'text-gain' : 'text-loss'
}

function parseOptionalFilterNumber(
  raw: string,
  label: string,
  { nonNegative = false }: { nonNegative?: boolean } = {},
): { value?: string; error?: string } {
  const trimmed = raw.trim()
  if (!trimmed) {
    return {}
  }
  const parsed = Number(trimmed)
  if (!Number.isFinite(parsed)) {
    return { error: `${label} must be a valid number.` }
  }
  if (nonNegative && parsed < 0) {
    return { error: `${label} cannot be negative.` }
  }
  return { value: trimmed }
}

export default function ScreenerPage() {
  const [searchInput, setSearchInput] = useState<string>('')
  const debouncedSearch = useDebounce(searchInput, 300)

  const [exchange, setExchange] = useState<Exchange | ''>('')
  const [sector, setSector] = useState<string>('')
  const [minPe, setMinPe] = useState<string>('')
  const [maxPe, setMaxPe] = useState<string>('')
  const [minRoe, setMinRoe] = useState<string>('')
  const [minMarketCap, setMinMarketCap] = useState<string>('')
  const [minDivYield, setMinDivYield] = useState<string>('')

  const [sortBy, setSortBy] = useState<ScreenerSortKey>(DEFAULT_SORT_BY)
  const [sortDir, setSortDir] = useState<SortDirection>(DEFAULT_SORT_DIR)
  const [page, setPage] = useState<number>(1)
  const [pageSize, setPageSize] = useState<number>(DEFAULT_PAGE_SIZE)

  const [sectorOptions, setSectorOptions] = useState<string[]>([])
  const [watchlists, setWatchlists] = useState<WatchlistResponse[]>([])
  const [targetWatchlistId, setTargetWatchlistId] = useState<string>('')
  const [addingCompanyId, setAddingCompanyId] = useState<number | null>(null)
  const [watchlistNotice, setWatchlistNotice] = useState<string | null>(null)
  const [result, setResult] = useState<ScreenerResponse | null>(null)
  const [completedRequest, setCompletedRequest] = useState<{
    params: ScreenerParams
    reloadNonce: number
  } | null>(null)
  const [apiError, setApiError] = useState<string | null>(null)
  const [reloadNonce, setReloadNonce] = useState<number>(0)

  const requestIdRef = useRef<number>(0)

  useEffect(() => {
    let active = true
    getMarketDashboard()
      .then((data) => {
        if (!active) return
        setSectorOptions(data.sectors.map((item) => item.sector))
      })
      .catch(() => {
        // Sector dropdown gracefully falls back to All Sectors if dashboard fails.
      })
    listWatchlists()
      .then((lists) => {
        if (!active) return
        setWatchlists(lists)
        if (lists.length > 0) {
          setTargetWatchlistId(String(lists[0].id))
        }
      })
      .catch(() => {
        if (active) setWatchlists([])
      })
    return () => {
      active = false
    }
  }, [])

  const queryValidation = useMemo(() => {
    const peMin = parseOptionalFilterNumber(minPe, 'Min P/E')
    if (peMin.error) return { error: peMin.error }

    const peMax = parseOptionalFilterNumber(maxPe, 'Max P/E')
    if (peMax.error) return { error: peMax.error }

    if (
      peMin.value !== undefined &&
      peMax.value !== undefined &&
      Number(peMin.value) > Number(peMax.value)
    ) {
      return { error: 'Min P/E cannot be greater than Max P/E.' }
    }

    const roeMin = parseOptionalFilterNumber(minRoe, 'Min ROE %')
    if (roeMin.error) return { error: roeMin.error }

    const capMin = parseOptionalFilterNumber(minMarketCap, 'Min MCap (Cr)', {
      nonNegative: true,
    })
    if (capMin.error) return { error: capMin.error }

    const divMin = parseOptionalFilterNumber(
      minDivYield,
      'Min Div Yield %',
      { nonNegative: true },
    )
    if (divMin.error) return { error: divMin.error }

    const params: ScreenerParams = {
      sort_by: sortBy,
      sort_dir: sortDir,
      page,
      page_size: pageSize,
    }
    const trimmedSearch = debouncedSearch.trim()
    if (trimmedSearch) params.q = trimmedSearch
    if (exchange) params.exchange = exchange
    if (sector) params.sector = sector
    if (peMin.value !== undefined) params.min_pe = peMin.value
    if (peMax.value !== undefined) params.max_pe = peMax.value
    if (roeMin.value !== undefined) params.min_roe = roeMin.value
    if (capMin.value !== undefined) params.min_market_cap = capMin.value
    if (divMin.value !== undefined) params.min_div_yield = divMin.value

    return { params }
  }, [
    debouncedSearch,
    exchange,
    sector,
    minPe,
    maxPe,
    minRoe,
    minMarketCap,
    minDivYield,
    sortBy,
    sortDir,
    page,
    pageSize,
  ])

  const queryParams = queryValidation.params
  const loading =
    queryParams !== undefined &&
    (completedRequest === null ||
      completedRequest.params !== queryParams ||
      completedRequest.reloadNonce !== reloadNonce)

  useEffect(() => {
    if (!queryParams) {
      requestIdRef.current += 1
      return
    }
    const params = queryParams
    const requestId = ++requestIdRef.current
    let active = true

    screenCompanies(params)
      .then((data) => {
        if (active && requestIdRef.current === requestId) {
          setResult(data)
          setApiError(null)
        }
      })
      .catch((error: unknown) => {
        if (active && requestIdRef.current === requestId) {
          setApiError(normalizeApiError(error).message)
        }
      })
      .finally(() => {
        if (active && requestIdRef.current === requestId) {
          setCompletedRequest({ params, reloadNonce })
        }
      })

    return () => {
      active = false
    }
  }, [queryParams, reloadNonce])

  const hasActiveFilters =
    searchInput.trim() !== '' ||
    exchange !== '' ||
    sector !== '' ||
    minPe.trim() !== '' ||
    maxPe.trim() !== '' ||
    minRoe.trim() !== '' ||
    minMarketCap.trim() !== '' ||
    minDivYield.trim() !== '' ||
    sortBy !== DEFAULT_SORT_BY ||
    sortDir !== DEFAULT_SORT_DIR

  const handleClearFilters = () => {
    setSearchInput('')
    setExchange('')
    setSector('')
    setMinPe('')
    setMaxPe('')
    setMinRoe('')
    setMinMarketCap('')
    setMinDivYield('')
    setSortBy(DEFAULT_SORT_BY)
    setSortDir(DEFAULT_SORT_DIR)
    setPage(1)
  }

  const handleSort = useCallback(
    (key: ScreenerSortKey) => {
      setPage(1)
      if (sortBy === key) {
        setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
      } else {
        setSortBy(key)
        setSortDir(key === 'symbol' || key === 'name' || key === 'sector' ? 'asc' : 'desc')
      }
    },
    [sortBy],
  )

  const handleFilterChange = (setter: (value: string) => void, value: string) => {
    setter(value)
    setPage(1)
  }

  const handleQuickAdd = useCallback(
    async (company: CompanyScreenerItem) => {
      const watchlistId = Number(targetWatchlistId)
      if (!Number.isInteger(watchlistId) || watchlistId <= 0) {
        return
      }
      setAddingCompanyId(company.id)
      setWatchlistNotice(null)
      try {
        await addWatchlistItem(watchlistId, { company_id: company.id })
        const listName =
          watchlists.find((w) => w.id === watchlistId)?.name ?? 'watchlist'
        setWatchlistNotice(`Added ${company.symbol} to ${listName}.`)
      } catch (error) {
        setWatchlistNotice(normalizeApiError(error).message)
      } finally {
        setAddingCompanyId(null)
      }
    },
    [targetWatchlistId, watchlists],
  )

  const sortIndicator = useCallback(
    (key: ScreenerSortKey): string => {
      if (sortBy !== key) return ''
      return sortDir === 'asc' ? ' ▲' : ' ▼'
    },
    [sortBy, sortDir],
  )

  const columns = useMemo<readonly DataTableColumn<CompanyScreenerItem>[]>(
    () => [
      {
        key: 'symbol',
        header: `Symbol${sortIndicator('symbol')}`,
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
        header: `Company${sortIndicator('name')}`,
        render: (row) => (
          <span
            className="block max-w-52 truncate text-primary"
            title={row.name}
          >
            {row.name}
          </span>
        ),
      },
      {
        key: 'sector',
        header: `Sector${sortIndicator('sector')}`,
        render: (row) => (
          <span className="text-secondary">{row.sector}</span>
        ),
      },
      {
        key: 'last_price',
        header: `Price${sortIndicator('last_price')}`,
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-primary">
            {formatINR(row.last_price)}
          </span>
        ),
      },
      {
        key: 'change_pct',
        header: `Chg %${sortIndicator('change_pct')}`,
        align: 'right',
        render: (row) => (
          <span
            className={`font-mono font-medium tabular-nums ${movementClass(row.change_pct)}`}
          >
            {formatPercentChange(row.change_pct)}
          </span>
        ),
      },
      {
        key: 'pe_ratio',
        header: `P/E${sortIndicator('pe_ratio')}`,
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-primary">
            {formatDecimal(row.pe_ratio, 2)}
          </span>
        ),
      },
      {
        key: 'roe_pct',
        header: `ROE %${sortIndicator('roe_pct')}`,
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-primary">
            {row.roe_pct !== null ? `${formatDecimal(row.roe_pct, 2)}%` : '—'}
          </span>
        ),
      },
      {
        key: 'market_cap_cr',
        header: `MCap (Cr)${sortIndicator('market_cap_cr')}`,
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-primary">
            {formatMarketCapCr(row.market_cap_cr, 0)}
          </span>
        ),
      },
      {
        key: 'dividend_yield_pct',
        header: `Div %${sortIndicator('dividend_yield_pct')}`,
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-secondary">
            {row.dividend_yield_pct !== null
              ? `${formatDecimal(row.dividend_yield_pct, 2)}%`
              : '—'}
          </span>
        ),
      },
      ...(watchlists.length > 0
        ? [
            {
              key: 'watchlist_add',
              header: 'List',
              align: 'right' as const,
              render: (row: CompanyScreenerItem) => (
                <button
                  type="button"
                  disabled={addingCompanyId === row.id || !targetWatchlistId}
                  onClick={() => void handleQuickAdd(row)}
                  className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-accent transition-colors hover:border-accent/50 disabled:opacity-50"
                >
                  {addingCompanyId === row.id ? '...' : '+ Add'}
                </button>
              ),
            },
          ]
        : []),
    ],
    [sortIndicator, watchlists.length, addingCompanyId, targetWatchlistId, handleQuickAdd],
  )

  const total = result?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const startRow = total === 0 ? 0 : (page - 1) * pageSize + 1
  const endRow = Math.min(page * pageSize, total)
  const displayError = queryValidation.error ?? apiError

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader
        title="Market Screener"
        subtitle="Filter and sort simulated NSE / BSE equities by valuation, return, and yield metrics."
        meta={
          result?.is_simulated !== false ? <SimulatedDataBadge /> : undefined
        }
        actions={
          <button
            type="button"
            onClick={handleClearFilters}
            disabled={!hasActiveFilters}
            className="border border-hairline bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Clear Filters
          </button>
        }
      />

      <section
        aria-label="Screener filters"
        className="border border-hairline bg-surface p-3.5"
      >
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8">
          <div className="xl:col-span-2">
            <label
              htmlFor="screener-search"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Search (Symbol / Name)
            </label>
            <input
              id="screener-search"
              type="text"
              value={searchInput}
              onChange={(event) => {
                setSearchInput(event.target.value)
                setPage(1)
              }}
              placeholder="TCS, Infosys..."
              maxLength={160}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="screener-exchange"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Exchange
            </label>
            <select
              id="screener-exchange"
              value={exchange}
              onChange={(event) => {
                setExchange(event.target.value as Exchange | '')
                setPage(1)
              }}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
            >
              <option value="">All</option>
              <option value="NSE">NSE</option>
              <option value="BSE">BSE</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="screener-sector"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Sector
            </label>
            <select
              id="screener-sector"
              value={sector}
              onChange={(event) => handleFilterChange(setSector, event.target.value)}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
            >
              <option value="">All Sectors</option>
              {sectorOptions.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="screener-min-pe"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Min P/E
            </label>
            <input
              id="screener-min-pe"
              type="text"
              inputMode="decimal"
              value={minPe}
              onChange={(event) => handleFilterChange(setMinPe, event.target.value)}
              placeholder="e.g. 10"
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="screener-max-pe"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Max P/E
            </label>
            <input
              id="screener-max-pe"
              type="text"
              inputMode="decimal"
              value={maxPe}
              onChange={(event) => handleFilterChange(setMaxPe, event.target.value)}
              placeholder="e.g. 35"
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="screener-min-roe"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Min ROE %
            </label>
            <input
              id="screener-min-roe"
              type="text"
              inputMode="decimal"
              value={minRoe}
              onChange={(event) => handleFilterChange(setMinRoe, event.target.value)}
              placeholder="e.g. 15"
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="screener-min-mcap"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Min MCap (Cr)
            </label>
            <input
              id="screener-min-mcap"
              type="text"
              inputMode="decimal"
              value={minMarketCap}
              onChange={(event) =>
                handleFilterChange(setMinMarketCap, event.target.value)
              }
              placeholder="e.g. 100000"
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap items-end justify-between gap-3 border-t border-hairline pt-2.5">
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-36">
              <label
                htmlFor="screener-min-div"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Min Div Yield %
              </label>
              <input
                id="screener-min-div"
                type="text"
                inputMode="decimal"
                value={minDivYield}
                onChange={(event) =>
                  handleFilterChange(setMinDivYield, event.target.value)
                }
                placeholder="e.g. 1.5"
                className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="screener-sort-by"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Sort Field
              </label>
              <select
                id="screener-sort-by"
                value={sortBy}
                onChange={(event) => {
                  setSortBy(event.target.value as ScreenerSortKey)
                  setPage(1)
                }}
                className="border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
              >
                <option value="market_cap_cr">Market Cap (Cr)</option>
                <option value="symbol">Symbol</option>
                <option value="name">Company Name</option>
                <option value="sector">Sector</option>
                <option value="last_price">Last Price</option>
                <option value="change_pct">Change %</option>
                <option value="pe_ratio">P/E Ratio</option>
                <option value="roe_pct">ROE %</option>
                <option value="dividend_yield_pct">Dividend Yield %</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="screener-sort-dir"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Order
              </label>
              <button
                id="screener-sort-dir"
                type="button"
                onClick={() => {
                  setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
                  setPage(1)
                }}
                className="border border-hairline bg-elevated px-3 py-1.5 font-mono text-xs text-primary transition-colors hover:border-accent/50"
              >
                {sortDir === 'asc' ? 'ASC ▲' : 'DESC ▼'}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[10px] uppercase tracking-wider text-secondary">
              Quick Sort:
            </span>
            {(
              [
                ['market_cap_cr', 'MCap'],
                ['pe_ratio', 'P/E'],
                ['roe_pct', 'ROE'],
                ['change_pct', 'Chg %'],
                ['dividend_yield_pct', 'Div %'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => handleSort(key)}
                className={`border px-2 py-1 font-mono text-[10px] transition-colors ${
                  sortBy === key
                    ? 'border-accent bg-elevated text-accent'
                    : 'border-hairline bg-canvas text-secondary hover:text-primary'
                }`}
              >
                {label}
                {sortIndicator(key)}
              </button>
            ))}
          </div>
        </div>
      </section>

      {displayError && (
        <ErrorBanner
          title={queryValidation.error ? 'Invalid Filter' : 'Screener Error'}
          message={displayError}
          onRetry={
            queryValidation.error
              ? undefined
              : () => {
                  setReloadNonce((n) => n + 1)
                }
          }
        />
      )}

      <section
        aria-label="Screener results"
        className="border border-hairline bg-surface"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2">
          <div className="flex items-center gap-2">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
              Equities
            </h2>
            {loading && (
              <span className="font-mono text-[10px] text-warning">
                LOADING...
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {watchlists.length > 0 && (
              <div className="flex items-center gap-1.5">
                <label
                  htmlFor="screener-target-watchlist"
                  className="font-mono text-[10px] uppercase tracking-wider text-secondary"
                >
                  Target List
                </label>
                <select
                  id="screener-target-watchlist"
                  value={targetWatchlistId}
                  onChange={(event) => {
                    setTargetWatchlistId(event.target.value)
                    setWatchlistNotice(null)
                  }}
                  className="border border-hairline bg-canvas px-2 py-0.5 text-[11px] text-primary focus:border-accent focus:outline-none"
                >
                  {watchlists.map((wl) => (
                    <option key={wl.id} value={wl.id}>
                      {wl.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {watchlistNotice && (
              <span className="font-mono text-[10px] text-accent">
                {watchlistNotice}
              </span>
            )}
            <span className="font-mono text-[11px] tabular-nums text-secondary">
              Showing {startRow}–{endRow} of {total}
            </span>
          </div>
        </div>

        {!loading && !displayError && result && result.items.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No companies match the active filters"
              description="Try broadening your P/E, ROE, market cap, or search criteria."
              badge={<StatusPill tone="neutral">0 MATCHES</StatusPill>}
              action={
                hasActiveFilters ? (
                  <button
                    type="button"
                    onClick={handleClearFilters}
                    className="border border-accent/50 bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:bg-surface"
                  >
                    Clear Filters
                  </button>
                ) : undefined
              }
            />
          </div>
        ) : (
          <DataTable
            columns={columns}
            rows={result?.items ?? []}
            getRowKey={(row) => row.id}
            emptyMessage={
              loading ? 'Loading simulated equities...' : 'No records found.'
            }
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline px-3.5 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <label
              htmlFor="screener-page-size"
              className="font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Rows
            </label>
            <select
              id="screener-page-size"
              value={pageSize}
              onChange={(event) => {
                setPageSize(Number(event.target.value))
                setPage(1)
              }}
              className="border border-hairline bg-canvas px-2 py-1 font-mono text-[11px] text-primary focus:border-accent focus:outline-none"
            >
              <option value={10}>10</option>
              <option value={20}>20</option>
              <option value={50}>50</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setPage((p) => Math.max(1, p - 1))
              }}
              disabled={page <= 1 || loading}
              className="border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-primary transition-colors hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Prev
            </button>
            <span className="font-mono text-[11px] tabular-nums text-secondary">
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => {
                setPage((p) => Math.min(totalPages, p + 1))
              }}
              disabled={page >= totalPages || loading}
              className="border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-primary transition-colors hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Next
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
