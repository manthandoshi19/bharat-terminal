import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { EmptyState } from '../components/EmptyState'
import { ErrorBanner } from '../components/ErrorBanner'
import { PageHeader } from '../components/PageHeader'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { StatusPill, type StatusTone } from '../components/StatusPill'
import { useDebounce } from '../hooks/useDebounce'
import { screenCompanies } from '../services/companyService'
import { getNewsDetail, listNews } from '../services/newsService'
import type { NewsCategory, SortDirection } from '../types/api'
import type { CompanyScreenerItem } from '../types/company'
import type {
  NewsItemResponse,
  NewsListParams,
  NewsListResponse,
} from '../types/news'
import { normalizeApiError } from '../utils/errors'
import { formatDateTime } from '../utils/format'

const DEFAULT_PAGE_SIZE = 20

const CATEGORY_TABS: ReadonlyArray<{
  label: string
  value: NewsCategory | ''
}> = [
  { label: 'All', value: '' },
  { label: 'News', value: 'NEWS' },
  { label: 'Filings', value: 'FILING' },
  { label: 'Macro', value: 'MACRO' },
]

function categoryTone(category: NewsCategory): StatusTone {
  if (category === 'FILING') return 'accent'
  if (category === 'MACRO') return 'warning'
  return 'neutral'
}

export default function NewsPage() {
  const { newsId: routeNewsId } = useParams<{ newsId?: string }>()
  const navigate = useNavigate()
  const location = useLocation()

  const parsedNewsId = useMemo(() => {
    if (!routeNewsId) return null
    const num = Number(routeNewsId)
    return Number.isInteger(num) && num >= 1 ? num : -1
  }, [routeNewsId])

  const [searchInput, setSearchInput] = useState<string>('')
  const debouncedSearch = useDebounce(searchInput, 300)
  const [category, setCategory] = useState<NewsCategory | ''>('')
  const [companyId, setCompanyId] = useState<string>('')
  const [sortDir, setSortDir] = useState<SortDirection>('desc')
  const [page, setPage] = useState<number>(1)
  const [pageSize, setPageSize] = useState<number>(DEFAULT_PAGE_SIZE)

  const [companyOptions, setCompanyOptions] = useState<CompanyScreenerItem[]>(
    [],
  )
  const [feed, setFeed] = useState<NewsListResponse | null>(null)
  const [completedFeedRequest, setCompletedFeedRequest] = useState<{
    params: NewsListParams
    reloadNonce: number
  } | null>(null)
  const [feedError, setFeedError] = useState<string | null>(null)
  const [reloadNonce, setReloadNonce] = useState<number>(0)
  const feedReqRef = useRef<number>(0)

  const [detailResult, setDetailResult] = useState<{
    id: number
    locationKey: string
    nonce: number
    item: NewsItemResponse | null
    error: string | null
  } | null>(null)
  const [detailReloadNonce, setDetailReloadNonce] = useState<number>(0)
  const detailReqRef = useRef<number>(0)
  const matchingDetail = detailResult?.id === parsedNewsId &&
    detailResult.locationKey === location.key && detailResult.nonce === detailReloadNonce
    ? detailResult : null
  const detailLoading = parsedNewsId !== null && parsedNewsId > 0 && !matchingDetail
  const detailError = matchingDetail?.error ?? null

  const feedRequest = useMemo(() => {
    const trimmedQ = debouncedSearch.trim()
    const numericCompanyId = companyId ? Number(companyId) : undefined
    const params: NewsListParams = {
      q: trimmedQ || undefined,
      category: category || undefined,
      company_id:
        numericCompanyId && Number.isInteger(numericCompanyId)
          ? numericCompanyId
          : undefined,
      page,
      page_size: pageSize,
      sort_dir: sortDir,
    }
    return { params, reloadNonce }
  }, [debouncedSearch, category, companyId, page, pageSize, sortDir, reloadNonce])
  const feedLoading = completedFeedRequest !== feedRequest

  useEffect(() => {
    let active = true
    screenCompanies({ page_size: 50, sort_by: 'symbol', sort_dir: 'asc' })
      .then((res) => {
        if (active) setCompanyOptions(res.items)
      })
      .catch(() => {
        // Company filter gracefully falls back to All Companies if unavailable.
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    const reqId = ++feedReqRef.current
    let active = true

    listNews(feedRequest.params)
      .then((data) => {
        if (active && feedReqRef.current === reqId) {
          setFeed(data)
          setFeedError(null)
        }
      })
      .catch((error: unknown) => {
        if (active && feedReqRef.current === reqId) {
          setFeedError(normalizeApiError(error).message)
        }
      })
      .finally(() => {
        if (active && feedReqRef.current === reqId) {
          setCompletedFeedRequest(feedRequest)
        }
      })

    return () => {
      active = false
    }
  }, [feedRequest])

  useEffect(() => {
    if (parsedNewsId === null || parsedNewsId < 1) {
      return
    }
    const reqId = ++detailReqRef.current
    let active = true

    getNewsDetail(parsedNewsId)
      .then((item) => {
        if (active && detailReqRef.current === reqId) {
          setDetailResult({ id: parsedNewsId, locationKey: location.key, nonce: detailReloadNonce, item, error: null })
        }
      })
      .catch((error: unknown) => {
        if (active && detailReqRef.current === reqId) {
          setDetailResult({ id: parsedNewsId, locationKey: location.key, nonce: detailReloadNonce, item: null, error: normalizeApiError(error).message })
        }
      })

    return () => {
      active = false
    }
  }, [parsedNewsId, detailReloadNonce, location.key])

  const hasActiveFilters =
    searchInput.trim() !== '' ||
    category !== '' ||
    companyId !== '' ||
    sortDir !== 'desc'

  const handleClearFilters = () => {
    setSearchInput('')
    setCategory('')
    setCompanyId('')
    setSortDir('desc')
    setPage(1)
  }

  const openDetail = (newsId: number) => {
    if (parsedNewsId !== newsId) navigate(`/news/${newsId}`)
  }

  const closeDetail = () => navigate('/news')

  const total = feed?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const startRow = total === 0 ? 0 : (page - 1) * pageSize + 1
  const endRow = Math.min(page * pageSize, total)

  const activeDetail =
    matchingDetail?.item ?? null

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <PageHeader
        title="News & Filings"
        subtitle="Simulated corporate news, exchange filings, and macro updates."
        meta={
          feed?.is_simulated !== false ? <SimulatedDataBadge /> : undefined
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

      {/* Filter toolbar */}
      <section
        aria-label="News filters"
        className="border border-hairline bg-surface p-3.5"
      >
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1">
            <label
              htmlFor="news-search"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Search Headlines &amp; Content
            </label>
            <input
              id="news-search"
              type="text"
              value={searchInput}
              onChange={(event) => {
                setSearchInput(event.target.value)
                setPage(1)
              }}
              placeholder="Search filings, RBI, TCS..."
              maxLength={240}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
            />
          </div>

          <div className="w-56">
            <label
              htmlFor="news-company"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Company
            </label>
            <select
              id="news-company"
              value={companyId}
              onChange={(event) => {
                setCompanyId(event.target.value)
                setPage(1)
              }}
              className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
            >
              <option value="">All Companies</option>
              {companyOptions.map((company) => (
                <option key={company.id} value={company.id}>
                  {company.symbol} ({company.exchange}) — {company.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="news-sort"
              className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Published
            </label>
            <button
              id="news-sort"
              type="button"
              onClick={() => {
                setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'))
                setPage(1)
              }}
              className="border border-hairline bg-elevated px-3 py-1.5 font-mono text-xs text-primary transition-colors hover:border-accent/50"
            >
              {sortDir === 'desc' ? 'Newest First ▼' : 'Oldest First ▲'}
            </button>
          </div>
        </div>

        <div
          className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-hairline pt-2.5"
          role="group"
          aria-label="Category filter"
        >
          {CATEGORY_TABS.map((tab) => (
            <button
              key={tab.label}
              type="button"
              onClick={() => {
                if (category !== tab.value) {
                  setCategory(tab.value)
                  setPage(1)
                }
              }}
              aria-pressed={category === tab.value}
              className={`border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider transition-colors ${
                category === tab.value
                  ? 'border-accent bg-elevated text-accent'
                  : 'border-hairline bg-canvas text-secondary hover:text-primary'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </section>

      {/* Detail view when /news/:newsId is active */}
      {parsedNewsId !== null && (
        <section
          aria-label="News detail"
          className="border border-accent/50 bg-surface p-4"
        >
          {parsedNewsId === -1 ? (
            <ErrorBanner
              title="Invalid Record ID"
              message="The requested news or filing ID is not valid."
              onDismiss={closeDetail}
            />
          ) : detailLoading ? (
            <div className="py-6 text-center font-mono text-xs text-secondary">
              LOADING RECORD #{parsedNewsId}...
            </div>
          ) : detailError ? (
            <ErrorBanner
              title="Record Unavailable"
              message={detailError}
              onRetry={() => {
                setDetailReloadNonce((n) => n + 1)
              }}
              onDismiss={closeDetail}
            />
          ) : (
            activeDetail && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-hairline pb-3">
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusPill tone={categoryTone(activeDetail.category)}>
                        {activeDetail.category}
                      </StatusPill>
                      {activeDetail.is_simulated && <SimulatedDataBadge />}
                      <span className="font-mono text-[11px] text-secondary">
                        {formatDateTime(activeDetail.published_at)}
                      </span>
                    </div>
                    <h2 className="text-base font-semibold text-primary">
                      {activeDetail.headline}
                    </h2>
                    <p className="font-mono text-[11px] text-secondary">
                      Source: {activeDetail.source}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={closeDetail}
                    className="shrink-0 border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-secondary hover:text-primary"
                  >
                    Close Detail
                  </button>
                </div>

                <p className="text-xs leading-relaxed text-primary">
                  {activeDetail.summary}
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2.5 text-xs">
                  {activeDetail.company ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[10px] uppercase tracking-wider text-secondary">
                        Associated Company:
                      </span>
                      <Link
                        to={`/company/${encodeURIComponent(activeDetail.company.symbol)}?exchange=${activeDetail.company.exchange}`}
                        className="border border-accent/40 bg-elevated px-2.5 py-1 font-mono text-[11px] text-accent transition-colors hover:border-accent hover:text-primary"
                      >
                        {activeDetail.company.symbol} (
                        {activeDetail.company.exchange}) &mdash;{' '}
                        {activeDetail.company.name} &rarr;
                      </Link>
                    </div>
                  ) : (
                    <span className="font-mono text-[11px] text-secondary">
                      No associated company (market-wide / macro record).
                    </span>
                  )}
                </div>
              </div>
            )
          )}
        </section>
      )}

      {feedError && (
        <ErrorBanner
          title="News Feed Error"
          message={feedError}
          onRetry={() => {
            setReloadNonce((n) => n + 1)
          }}
        />
      )}

      {/* Feed list */}
      <section
        aria-label="News and filings feed"
        className="border border-hairline bg-surface"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2">
          <div className="flex items-center gap-2">
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
              Feed
            </h2>
            {feedLoading && (
              <span className="font-mono text-[10px] text-warning">
                LOADING...
              </span>
            )}
          </div>
          <span className="font-mono text-[11px] tabular-nums text-secondary">
            Showing {startRow}–{endRow} of {total}
          </span>
        </div>

        {!feedLoading && !feedError && feed && feed.items.length === 0 ? (
          <div className="p-4">
            <EmptyState
              title="No news or filings match the active filters"
              description="Try clearing your search term, category, or company filter."
              badge={<StatusPill tone="neutral">0 MATCHES</StatusPill>}
              action={
                hasActiveFilters ? (
                  <button
                    type="button"
                    onClick={handleClearFilters}
                    className="border border-accent/50 bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary"
                  >
                    Clear Filters
                  </button>
                ) : undefined
              }
            />
          </div>
        ) : (
          <ul className="divide-y divide-hairline">
            {(feed?.items ?? []).map((item) => {
              const isSelected = parsedNewsId === item.id
              return (
                <li
                  key={item.id}
                  className={`p-3.5 transition-colors ${
                    isSelected ? 'bg-elevated' : 'hover:bg-elevated/50'
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusPill tone={categoryTone(item.category)}>
                          {item.category}
                        </StatusPill>
                        {item.company ? (
                          <Link
                            to={`/company/${encodeURIComponent(item.company.symbol)}?exchange=${item.company.exchange}`}
                            className="font-mono text-[11px] font-semibold text-accent hover:text-primary"
                          >
                            {item.company.symbol} · {item.company.exchange}
                          </Link>
                        ) : (
                          <span className="font-mono text-[10px] text-secondary">
                            MARKET / MACRO
                          </span>
                        )}
                        <span className="font-mono text-[11px] text-secondary">
                          {formatDateTime(item.published_at)}
                        </span>
                      </div>

                      <button
                        type="button"
                        onClick={() => openDetail(item.id)}
                        className="block text-left text-sm font-medium text-primary transition-colors hover:text-accent"
                      >
                        {item.headline}
                      </button>

                      <p className="line-clamp-2 text-xs text-secondary">
                        {item.summary}
                      </p>

                      <p className="font-mono text-[10px] text-secondary">
                        {item.source}
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={() => openDetail(item.id)}
                      className="shrink-0 border border-hairline bg-canvas px-2.5 py-1 font-mono text-[11px] text-primary transition-colors hover:border-accent/50"
                    >
                      Read
                    </button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline px-3.5 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <label
              htmlFor="news-page-size"
              className="font-mono text-[10px] uppercase tracking-wider text-secondary"
            >
              Items
            </label>
            <select
              id="news-page-size"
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
              disabled={page <= 1 || feedLoading}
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
              disabled={page >= totalPages || feedLoading}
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
