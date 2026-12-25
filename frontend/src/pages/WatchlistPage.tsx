import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { DataTable, type DataTableColumn } from '../components/DataTable'
import { EmptyState } from '../components/EmptyState'
import { ErrorBanner } from '../components/ErrorBanner'
import { PageHeader } from '../components/PageHeader'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { StatusPill } from '../components/StatusPill'
import { useDebounce } from '../hooks/useDebounce'
import { screenCompanies } from '../services/companyService'
import {
  addWatchlistItem,
  createAlert,
  createWatchlist,
  deleteAlert,
  deleteWatchlist,
  listAlerts,
  listWatchlistItems,
  listWatchlists,
  removeWatchlistItem,
  renameWatchlist,
  updateAlert,
} from '../services/watchlistService'
import type { AlertCondition, Exchange } from '../types/api'
import type { CompanyScreenerItem } from '../types/company'
import type {
  PriceAlertResponse,
  WatchlistItemResponse,
  WatchlistResponse,
} from '../types/watchlist'
import { normalizeApiError } from '../utils/errors'
import {
  formatDate,
  formatDateTime,
  formatINR,
  formatPercentChange,
  parseDecimal,
} from '../utils/format'

const MAX_WATCHLIST_NAME = 80
const MAX_TARGET_PRICE = 9_999_999_999.99

function movementClass(value: string | number | null | undefined): string {
  const num = parseDecimal(value)
  if (num === null || num === 0) return 'text-secondary'
  return num > 0 ? 'text-gain' : 'text-loss'
}

function validateTargetPriceInput(raw: string): {
  value?: string
  error?: string
} {
  const trimmed = raw.trim()
  if (!trimmed) {
    return { error: 'Target price is required.' }
  }
  const num = Number(trimmed)
  if (!Number.isFinite(num)) {
    return { error: 'Target price must be a finite number.' }
  }
  if (num <= 0) {
    return { error: 'Target price must be greater than 0.' }
  }
  if (num > MAX_TARGET_PRICE) {
    return { error: 'Target price exceeds maximum supported precision.' }
  }
  const rounded = Math.round(num * 100) / 100
  if (rounded < 0.01) {
    return { error: 'Target price must be at least ₹0.01.' }
  }
  return { value: rounded.toFixed(2) }
}

export default function WatchlistPage() {
  // Watchlist state
  const [watchlists, setWatchlists] = useState<WatchlistResponse[]>([])
  const [watchlistsLoading, setWatchlistsLoading] = useState<boolean>(true)
  const [watchlistsError, setWatchlistsError] = useState<string | null>(null)
  const [selectedWatchlistId, setSelectedWatchlistId] = useState<number | null>(
    null,
  )

  const [newListName, setNewListName] = useState<string>('')
  const [createListSubmitting, setCreateListSubmitting] =
    useState<boolean>(false)
  const [renamingId, setRenamingId] = useState<number | null>(null)
  const [renameValue, setRenameValue] = useState<string>('')
  const [confirmDeleteListId, setConfirmDeleteListId] = useState<number | null>(
    null,
  )
  const [watchlistActionError, setWatchlistActionError] = useState<
    string | null
  >(null)

  // Watchlist items state
  const [items, setItems] = useState<WatchlistItemResponse[]>([])
  const [itemsLoading, setItemsLoading] = useState<boolean>(false)
  const [itemsError, setItemsError] = useState<string | null>(null)
  const itemsReqRef = useRef<number>(0)

  const [itemSearch, setItemSearch] = useState<string>('')
  const debouncedItemSearch = useDebounce(itemSearch, 250)
  const [itemExchangeFilter, setItemExchangeFilter] = useState<Exchange | ''>(
    '',
  )
  const [itemMatches, setItemMatches] = useState<CompanyScreenerItem[]>([])
  const [addingItemId, setAddingItemId] = useState<number | null>(null)

  // Alerts state
  const [alerts, setAlerts] = useState<PriceAlertResponse[]>([])
  const [alertsLoading, setAlertsLoading] = useState<boolean>(true)
  const [alertsError, setAlertsError] = useState<string | null>(null)
  const [alertActionError, setAlertActionError] = useState<string | null>(null)

  const [alertSearch, setAlertSearch] = useState<string>('')
  const debouncedAlertSearch = useDebounce(alertSearch, 250)
  const [alertMatches, setAlertMatches] = useState<CompanyScreenerItem[]>([])
  const [selectedAlertCompany, setSelectedAlertCompany] =
    useState<CompanyScreenerItem | null>(null)
  const [alertCondition, setAlertCondition] = useState<AlertCondition>('ABOVE')
  const [alertTargetPrice, setAlertTargetPrice] = useState<string>('')
  const [creatingAlert, setCreatingAlert] = useState<boolean>(false)

  const [editingAlertId, setEditingAlertId] = useState<number | null>(null)
  const [editCondition, setEditCondition] = useState<AlertCondition>('ABOVE')
  const [editTargetPrice, setEditTargetPrice] = useState<string>('')
  const [editIsActive, setEditIsActive] = useState<boolean>(true)
  const [savingAlert, setSavingAlert] = useState<boolean>(false)
  const [confirmDeleteAlertId, setConfirmDeleteAlertId] = useState<
    number | null
  >(null)

  const loadWatchlists = useCallback(async () => {
    setWatchlistsLoading(true)
    setWatchlistsError(null)
    try {
      const lists = await listWatchlists()
      setWatchlists(lists)
      setSelectedWatchlistId((current) => {
        if (current !== null && lists.some((w) => w.id === current)) {
          return current
        }
        return lists[0]?.id ?? null
      })
    } catch (error) {
      setWatchlistsError(normalizeApiError(error).message)
    } finally {
      setWatchlistsLoading(false)
    }
  }, [])

  const loadItems = useCallback(async (watchlistId: number) => {
    const reqId = ++itemsReqRef.current
    setItemsLoading(true)
    setItemsError(null)
    try {
      const data = await listWatchlistItems(watchlistId)
      if (itemsReqRef.current === reqId) {
        setItems(data)
      }
    } catch (error) {
      if (itemsReqRef.current === reqId) {
        setItemsError(normalizeApiError(error).message)
      }
    } finally {
      if (itemsReqRef.current === reqId) {
        setItemsLoading(false)
      }
    }
  }, [])

  const loadAlerts = useCallback(async () => {
    setAlertsLoading(true)
    setAlertsError(null)
    try {
      const data = await listAlerts()
      setAlerts(data)
    } catch (error) {
      setAlertsError(normalizeApiError(error).message)
    } finally {
      setAlertsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    listWatchlists()
      .then((lists) => {
        if (!active) return
        setWatchlists(lists)
        setWatchlistsError(null)
        setSelectedWatchlistId(lists[0]?.id ?? null)
      })
      .catch((error: unknown) => {
        if (active) setWatchlistsError(normalizeApiError(error).message)
      })
      .finally(() => {
        if (active) setWatchlistsLoading(false)
      })

    listAlerts()
      .then((data) => {
        if (!active) return
        setAlerts(data)
        setAlertsError(null)
      })
      .catch((error: unknown) => {
        if (active) setAlertsError(normalizeApiError(error).message)
      })
      .finally(() => {
        if (active) setAlertsLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (selectedWatchlistId === null) {
      return
    }
    const reqId = ++itemsReqRef.current
    let active = true
    listWatchlistItems(selectedWatchlistId)
      .then((data) => {
        if (active && itemsReqRef.current === reqId) {
          setItems(data)
          setItemsError(null)
        }
      })
      .catch((error: unknown) => {
        if (active && itemsReqRef.current === reqId) {
          setItemsError(normalizeApiError(error).message)
        }
      })
      .finally(() => {
        if (active && itemsReqRef.current === reqId) {
          setItemsLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [selectedWatchlistId])

  // Search companies for adding to watchlist
  useEffect(() => {
    const q = debouncedItemSearch.trim()
    if (!q) return
    let active = true
    screenCompanies({
      q,
      exchange: itemExchangeFilter || undefined,
      page_size: 8,
      sort_by: 'market_cap_cr',
      sort_dir: 'desc',
    })
      .then((res) => {
        if (active) setItemMatches(res.items)
      })
      .catch(() => {
        if (active) setItemMatches([])
      })
    return () => {
      active = false
    }
  }, [debouncedItemSearch, itemExchangeFilter])

  // Search companies for creating price alert
  useEffect(() => {
    const q = debouncedAlertSearch.trim()
    if (!q) return
    let active = true
    screenCompanies({
      q,
      page_size: 8,
      sort_by: 'market_cap_cr',
      sort_dir: 'desc',
    })
      .then((res) => {
        if (active) setAlertMatches(res.items)
      })
      .catch(() => {
        if (active) setAlertMatches([])
      })
    return () => {
      active = false
    }
  }, [debouncedAlertSearch])

  const visibleItemMatches = debouncedItemSearch.trim() ? itemMatches : []
  const visibleAlertMatches = debouncedAlertSearch.trim() ? alertMatches : []
  const selectedWatchlist = useMemo(
    () => watchlists.find((w) => w.id === selectedWatchlistId) ?? null,
    [watchlists, selectedWatchlistId],
  )

  const handleCreateWatchlist = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = newListName.trim()
    if (!trimmed) {
      setWatchlistActionError('Watchlist name is required.')
      return
    }
    if (trimmed.length > MAX_WATCHLIST_NAME) {
      setWatchlistActionError(
        `Watchlist name must be at most ${MAX_WATCHLIST_NAME} characters.`,
      )
      return
    }

    setCreateListSubmitting(true)
    setWatchlistActionError(null)
    try {
      const created = await createWatchlist({ name: trimmed })
      setWatchlists((prev) => [...prev, created])
      setSelectedWatchlistId(created.id)
      setItems([])
      setNewListName('')
    } catch (error) {
      setWatchlistActionError(normalizeApiError(error).message)
    } finally {
      setCreateListSubmitting(false)
    }
  }

  const handleRenameSubmit = async (watchlistId: number) => {
    const trimmed = renameValue.trim()
    if (!trimmed) {
      setWatchlistActionError('Watchlist name cannot be blank.')
      return
    }
    if (trimmed.length > MAX_WATCHLIST_NAME) {
      setWatchlistActionError(
        `Watchlist name must be at most ${MAX_WATCHLIST_NAME} characters.`,
      )
      return
    }

    setWatchlistActionError(null)
    try {
      const updated = await renameWatchlist(watchlistId, { name: trimmed })
      setWatchlists((prev) =>
        prev.map((w) => (w.id === watchlistId ? updated : w)),
      )
      setRenamingId(null)
      setRenameValue('')
    } catch (error) {
      setWatchlistActionError(normalizeApiError(error).message)
    }
  }

  const handleDeleteWatchlist = async (watchlistId: number) => {
    setWatchlistActionError(null)
    try {
      await deleteWatchlist(watchlistId)
      const remaining = watchlists.filter((w) => w.id !== watchlistId)
      setWatchlists(remaining)
      setConfirmDeleteListId(null)
      if (selectedWatchlistId === watchlistId) {
        const nextId = remaining[0]?.id ?? null
        setSelectedWatchlistId(nextId)
        if (nextId === null) {
          setItems([])
        } else {
          setItemsLoading(true)
        }
      }
    } catch (error) {
      setWatchlistActionError(normalizeApiError(error).message)
    }
  }

  const handleAddCompany = async (company: CompanyScreenerItem) => {
    if (selectedWatchlistId === null) return
    setAddingItemId(company.id)
    setWatchlistActionError(null)
    try {
      const added = await addWatchlistItem(selectedWatchlistId, {
        company_id: company.id,
      })
      setItems((prev) => [...prev, added])
      setWatchlists((prev) =>
        prev.map((w) =>
          w.id === selectedWatchlistId
            ? { ...w, company_count: w.company_count + 1 }
            : w,
        ),
      )
      setItemSearch('')
    } catch (error) {
      setWatchlistActionError(normalizeApiError(error).message)
    } finally {
      setAddingItemId(null)
    }
  }

  const handleRemoveItem = useCallback(
    async (itemId: number) => {
      if (selectedWatchlistId === null) return
      setWatchlistActionError(null)
      try {
        await removeWatchlistItem(selectedWatchlistId, itemId)
        setItems((prev) => prev.filter((item) => item.id !== itemId))
        setWatchlists((prev) =>
          prev.map((w) =>
            w.id === selectedWatchlistId
              ? { ...w, company_count: Math.max(0, w.company_count - 1) }
              : w,
          ),
        )
      } catch (error) {
        setWatchlistActionError(normalizeApiError(error).message)
      }
    },
    [selectedWatchlistId],
  )

  const handleCreateAlert = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedAlertCompany) {
      setAlertActionError('Select a company from search before creating an alert.')
      return
    }
    const priceCheck = validateTargetPriceInput(alertTargetPrice)
    if (!priceCheck.value) {
      setAlertActionError(priceCheck.error ?? 'Invalid target price.')
      return
    }

    setCreatingAlert(true)
    setAlertActionError(null)
    try {
      const created = await createAlert({
        company_id: selectedAlertCompany.id,
        condition: alertCondition,
        target_price: priceCheck.value,
        is_active: true,
      })
      setAlerts((prev) => [...prev, created])
      setSelectedAlertCompany(null)
      setAlertSearch('')
      setAlertTargetPrice('')
    } catch (error) {
      setAlertActionError(normalizeApiError(error).message)
    } finally {
      setCreatingAlert(false)
    }
  }

  const startEditAlert = useCallback((alert: PriceAlertResponse) => {
    setEditingAlertId(alert.id)
    setEditCondition(alert.condition)
    const parsed = parseDecimal(alert.target_price)
    setEditTargetPrice(parsed !== null ? parsed.toFixed(2) : '')
    setEditIsActive(alert.is_active)
    setAlertActionError(null)
  }, [])

  const handleSaveAlert = async (alertId: number) => {
    const priceCheck = validateTargetPriceInput(editTargetPrice)
    if (!priceCheck.value) {
      setAlertActionError(priceCheck.error ?? 'Invalid target price.')
      return
    }
    setSavingAlert(true)
    setAlertActionError(null)
    try {
      const updated = await updateAlert(alertId, {
        condition: editCondition,
        target_price: priceCheck.value,
        is_active: editIsActive,
      })
      setAlerts((prev) => prev.map((a) => (a.id === alertId ? updated : a)))
      setEditingAlertId(null)
    } catch (error) {
      setAlertActionError(normalizeApiError(error).message)
    } finally {
      setSavingAlert(false)
    }
  }

  const handleDeleteAlert = useCallback(async (alertId: number) => {
    setAlertActionError(null)
    try {
      await deleteAlert(alertId)
      setAlerts((prev) => prev.filter((a) => a.id !== alertId))
      setConfirmDeleteAlertId(null)
    } catch (error) {
      setAlertActionError(normalizeApiError(error).message)
    }
  }, [])

  const itemColumns = useMemo<readonly DataTableColumn<WatchlistItemResponse>[]>(
    () => [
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
          <span className="block max-w-52 truncate text-primary" title={row.name}>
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
            className={`font-mono font-medium tabular-nums ${movementClass(row.change_pct)}`}
          >
            {formatPercentChange(row.change_pct)}
          </span>
        ),
      },
      {
        key: 'added_at',
        header: 'Added',
        align: 'right',
        render: (row) => (
          <span className="font-mono text-secondary">
            {formatDate(row.added_at)}
          </span>
        ),
      },
      {
        key: 'actions',
        header: 'Action',
        align: 'right',
        render: (row) => (
          <button
            type="button"
            onClick={() => void handleRemoveItem(row.id)}
            className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-secondary transition-colors hover:border-loss/50 hover:text-loss"
          >
            Remove
          </button>
        ),
      },
    ],
    [handleRemoveItem],
  )

  const alertColumns = useMemo<readonly DataTableColumn<PriceAlertResponse>[]>(
    () => [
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
        key: 'condition',
        header: 'Condition',
        render: (row) => (
          <StatusPill tone={row.condition === 'ABOVE' ? 'positive' : 'negative'}>
            {row.condition}
          </StatusPill>
        ),
      },
      {
        key: 'target_price',
        header: 'Target',
        align: 'right',
        render: (row) => (
          <span className="font-mono font-semibold tabular-nums text-primary">
            {formatINR(row.target_price)}
          </span>
        ),
      },
      {
        key: 'last_price',
        header: 'Current',
        align: 'right',
        render: (row) => (
          <span className="font-mono tabular-nums text-secondary">
            {formatINR(row.last_price)}
          </span>
        ),
      },
      {
        key: 'status',
        header: 'Rule Status',
        render: (row) => (
          <div className="flex flex-wrap gap-1">
            <StatusPill tone={row.is_active ? 'accent' : 'neutral'}>
              {row.is_active ? 'ACTIVE' : 'PAUSED'}
            </StatusPill>
            {row.is_triggered && <StatusPill tone="warning">TRIGGERED</StatusPill>}
          </div>
        ),
      },
      {
        key: 'updated_at',
        header: 'Updated',
        align: 'right',
        render: (row) => (
          <span className="font-mono text-secondary">
            {formatDateTime(row.updated_at)}
          </span>
        ),
      },
      {
        key: 'actions',
        header: 'Actions',
        align: 'right',
        render: (row) => (
          <div className="inline-flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => startEditAlert(row)}
              className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-primary transition-colors hover:border-accent/50"
            >
              Edit
            </button>
            {confirmDeleteAlertId === row.id ? (
              <>
                <button
                  type="button"
                  onClick={() => void handleDeleteAlert(row.id)}
                  className="border border-loss/60 bg-loss/15 px-2 py-0.5 font-mono text-[10px] text-loss"
                >
                  Confirm
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmDeleteAlertId(null)}
                  className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-secondary"
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmDeleteAlertId(row.id)}
                className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-secondary transition-colors hover:border-loss/50 hover:text-loss"
              >
                Delete
              </button>
            )}
          </div>
        ),
      },
    ],
    [confirmDeleteAlertId, handleDeleteAlert, startEditAlert],
  )

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <PageHeader
        title="Watchlists & Price Alerts"
        subtitle="Manage user-owned equity watchlists and configured target price rules."
        meta={<SimulatedDataBadge />}
      />

      {/* WATCHLISTS SECTION */}
      <section aria-label="Watchlists" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
            Watchlists
          </h2>
          <span className="font-mono text-[10px] text-secondary">
            {watchlists.length} LISTS
          </span>
        </div>

        {watchlistsError && (
          <ErrorBanner
            title="Watchlists Error"
            message={watchlistsError}
            onRetry={() => void loadWatchlists()}
          />
        )}

        {watchlistActionError && (
          <ErrorBanner
            title="Watchlist Action Failed"
            message={watchlistActionError}
            onDismiss={() => setWatchlistActionError(null)}
          />
        )}

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="space-y-3 border border-hairline bg-surface p-3.5 lg:col-span-4">
            <form
              onSubmit={(event) => void handleCreateWatchlist(event)}
              className="flex gap-2"
            >
              <input
                type="text"
                aria-label="New watchlist name"
                value={newListName}
                onChange={(event) => setNewListName(event.target.value)}
                placeholder="New watchlist name..."
                maxLength={MAX_WATCHLIST_NAME}
                disabled={createListSubmitting}
                className="min-w-0 flex-1 border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
              />
              <button
                type="submit"
                disabled={createListSubmitting}
                className="shrink-0 border border-accent/60 bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:border-accent hover:bg-accent/15 disabled:opacity-50"
              >
                {createListSubmitting ? 'Creating...' : 'Create'}
              </button>
            </form>

            {watchlistsLoading ? (
              <p className="py-6 text-center font-mono text-xs text-secondary">
                LOADING WATCHLISTS...
              </p>
            ) : watchlists.length === 0 ? (
              <EmptyState
                title="No watchlists yet"
                description="Create your first watchlist above to group simulated equities."
              />
            ) : (
              <ul className="divide-y divide-hairline border border-hairline">
                {watchlists.map((wl) => {
                  const isSelected = wl.id === selectedWatchlistId
                  const isRenaming = renamingId === wl.id
                  const isConfirmDelete = confirmDeleteListId === wl.id

                  return (
                    <li
                      key={wl.id}
                      className={`p-2.5 ${
                        isSelected ? 'bg-elevated' : 'bg-surface'
                      }`}
                    >
                      {isRenaming ? (
                        <div className="flex items-center gap-1.5">
                          <input
                            type="text"
                            aria-label="Rename watchlist"
                            value={renameValue}
                            onChange={(event) =>
                              setRenameValue(event.target.value)
                            }
                            maxLength={MAX_WATCHLIST_NAME}
                            className="min-w-0 flex-1 border border-accent bg-canvas px-2 py-1 text-xs text-primary focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => void handleRenameSubmit(wl.id)}
                            className="border border-accent/60 bg-surface px-2 py-1 font-mono text-[10px] text-primary"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setRenamingId(null)}
                            className="border border-hairline bg-surface px-2 py-1 font-mono text-[10px] text-secondary"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              if (wl.id !== selectedWatchlistId) {
                                setItemsLoading(true)
                                setSelectedWatchlistId(wl.id)
                              }
                            }}
                            className="min-w-0 flex-1 text-left"
                          >
                            <span
                              className={`block truncate text-xs font-medium ${
                                isSelected ? 'text-accent' : 'text-primary'
                              }`}
                            >
                              {wl.name}
                            </span>
                            <span className="font-mono text-[10px] text-secondary">
                              {wl.company_count}{' '}
                              {wl.company_count === 1 ? 'company' : 'companies'}
                            </span>
                          </button>

                          <div className="flex shrink-0 items-center gap-1">
                            {isConfirmDelete ? (
                              <>
                                <button
                                  type="button"
                                  onClick={() =>
                                    void handleDeleteWatchlist(wl.id)
                                  }
                                  className="border border-loss/60 bg-loss/15 px-1.5 py-0.5 font-mono text-[10px] text-loss"
                                >
                                  Confirm
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteListId(null)}
                                  className="border border-hairline bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-secondary"
                                >
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setRenamingId(wl.id)
                                    setRenameValue(wl.name)
                                    setConfirmDeleteListId(null)
                                  }}
                                  className="border border-hairline bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-secondary hover:text-primary"
                                >
                                  Rename
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setConfirmDeleteListId(wl.id)
                                    setRenamingId(null)
                                  }}
                                  className="border border-hairline bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-secondary hover:border-loss/50 hover:text-loss"
                                >
                                  Delete
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          <div className="border border-hairline bg-surface lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2.5">
              <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
                {selectedWatchlist ? selectedWatchlist.name : 'Watchlist Items'}
              </h3>
              {selectedWatchlist && (
                <span className="font-mono text-[10px] text-secondary">
                  {items.length} ITEMS
                </span>
              )}
            </div>

            {selectedWatchlist && (
              <div className="relative border-b border-hairline bg-elevated/40 p-3">
                <div className="flex flex-wrap items-end gap-2">
                  <div className="min-w-52 flex-1">
                    <label
                      htmlFor="watchlist-add-search"
                      className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
                    >
                      Add Company (Symbol or Name)
                    </label>
                    <input
                      id="watchlist-add-search"
                      type="text"
                      value={itemSearch}
                      onChange={(event) => setItemSearch(event.target.value)}
                      placeholder="Search TCS, INFY, ITC..."
                      className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
                    />
                  </div>
                  <div className="w-28">
                    <label
                      htmlFor="watchlist-add-exchange"
                      className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
                    >
                      Exchange
                    </label>
                    <select
                      id="watchlist-add-exchange"
                      value={itemExchangeFilter}
                      onChange={(event) =>
                        setItemExchangeFilter(
                          event.target.value as Exchange | '',
                        )
                      }
                      className="w-full border border-hairline bg-canvas px-2 py-1.5 text-xs text-primary focus:border-accent focus:outline-none"
                    >
                      <option value="">All</option>
                      <option value="NSE">NSE</option>
                      <option value="BSE">BSE</option>
                    </select>
                  </div>
                </div>

                {visibleItemMatches.length > 0 && (
                  <ul className="mt-2 max-h-48 overflow-y-auto border border-hairline bg-surface">
                    {visibleItemMatches.map((company) => (
                      <li
                        key={company.id}
                        className="flex items-center justify-between gap-3 border-b border-hairline/60 px-3 py-1.5 text-xs last:border-b-0"
                      >
                        <div className="min-w-0">
                          <span className="font-mono font-semibold text-primary">
                            {company.symbol}
                          </span>
                          <span className="ml-1.5 font-mono text-[10px] text-secondary">
                            {company.exchange}
                          </span>
                          <span className="ml-2 truncate text-secondary">
                            {company.name}
                          </span>
                        </div>
                        <button
                          type="button"
                          disabled={addingItemId === company.id}
                          onClick={() => void handleAddCompany(company)}
                          className="shrink-0 border border-accent/60 bg-elevated px-2.5 py-0.5 font-mono text-[10px] text-primary hover:border-accent disabled:opacity-50"
                        >
                          {addingItemId === company.id ? 'Adding...' : '+ Add'}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {itemsError ? (
              <div className="p-3.5">
                <ErrorBanner
                  title="Watchlist Items Error"
                  message={itemsError}
                  onRetry={
                    selectedWatchlistId !== null
                      ? () => void loadItems(selectedWatchlistId)
                      : undefined
                  }
                />
              </div>
            ) : !selectedWatchlist ? (
              <div className="p-4">
                <EmptyState
                  title="No watchlist selected"
                  description="Select or create a watchlist on the left to inspect and manage its companies."
                />
              </div>
            ) : itemsLoading ? (
              <div className="px-4 py-10 text-center font-mono text-xs text-secondary">
                LOADING WATCHLIST ITEMS...
              </div>
            ) : (
              <DataTable
                columns={itemColumns}
                rows={items}
                getRowKey={(row) => row.id}
                emptyMessage="This watchlist has no companies yet. Search above to add one."
              />
            )}
          </div>
        </div>
      </section>

      {/* PRICE ALERTS SECTION */}
      <section aria-label="Price alerts" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-primary">
              Configured Price Alerts
            </h2>
            <p className="text-[11px] text-secondary">
              Stores target price conditions (ABOVE / BELOW) only. Automated
              price evaluation and notification delivery are not implemented in
              this prototype.
            </p>
          </div>
          <span className="font-mono text-[10px] text-secondary">
            {alerts.length} RULES
          </span>
        </div>

        {alertsError && (
          <ErrorBanner
            title="Price Alerts Error"
            message={alertsError}
            onRetry={() => void loadAlerts()}
          />
        )}

        {alertActionError && (
          <ErrorBanner
            title="Alert Action Failed"
            message={alertActionError}
            onDismiss={() => setAlertActionError(null)}
          />
        )}

        <form
          onSubmit={(event) => void handleCreateAlert(event)}
          className="border border-hairline bg-surface p-3.5"
        >
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <label
                htmlFor="alert-company-search"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Company (Search Symbol / Name)
              </label>
              <input
                id="alert-company-search"
                type="text"
                value={alertSearch}
                onChange={(event) => {
                  setAlertSearch(event.target.value)
                  setSelectedAlertCompany(null)
                }}
                placeholder="Search company..."
                className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
              />
              {selectedAlertCompany && (
                <p className="mt-1 font-mono text-[10px] text-accent">
                  Selected: {selectedAlertCompany.symbol} (
                  {selectedAlertCompany.exchange}) &middot; Current{' '}
                  {formatINR(selectedAlertCompany.last_price)}
                </p>
              )}
              {!selectedAlertCompany && visibleAlertMatches.length > 0 && (
                <ul className="mt-1 max-h-44 overflow-y-auto border border-hairline bg-elevated">
                  {visibleAlertMatches.map((company) => (
                    <li key={company.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedAlertCompany(company)
                          setAlertSearch(`${company.symbol} (${company.exchange})`)
                        }}
                        className="flex w-full items-center justify-between gap-2 border-b border-hairline/60 px-2.5 py-1.5 text-left text-xs last:border-b-0 hover:bg-surface"
                      >
                        <span>
                          <span className="font-mono font-semibold text-primary">
                            {company.symbol}
                          </span>{' '}
                          <span className="font-mono text-[10px] text-secondary">
                            {company.exchange}
                          </span>{' '}
                          <span className="text-secondary">{company.name}</span>
                        </span>
                        <span className="font-mono tabular-nums text-primary">
                          {formatINR(company.last_price)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="lg:col-span-2">
              <label
                htmlFor="alert-condition"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Condition
              </label>
              <select
                id="alert-condition"
                value={alertCondition}
                onChange={(event) =>
                  setAlertCondition(event.target.value as AlertCondition)
                }
                className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary focus:border-accent focus:outline-none"
              >
                <option value="ABOVE">ABOVE</option>
                <option value="BELOW">BELOW</option>
              </select>
            </div>

            <div className="lg:col-span-3">
              <label
                htmlFor="alert-target-price"
                className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
              >
                Target Price (INR)
              </label>
              <input
                id="alert-target-price"
                type="text"
                inputMode="decimal"
                value={alertTargetPrice}
                onChange={(event) => setAlertTargetPrice(event.target.value)}
                placeholder="e.g. 4200.00"
                className="w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none"
              />
            </div>

            <div className="flex items-end lg:col-span-2">
              <button
                type="submit"
                disabled={creatingAlert}
                className="w-full border border-accent/60 bg-elevated px-3 py-1.5 font-mono text-xs uppercase tracking-wider text-primary transition-colors hover:border-accent hover:bg-accent/15 disabled:opacity-50"
              >
                {creatingAlert ? 'Saving...' : 'Create Alert'}
              </button>
            </div>
          </div>
        </form>

        {editingAlertId !== null && (
          <div className="border border-accent/50 bg-elevated p-3.5">
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <span className="block font-mono text-[10px] uppercase tracking-wider text-accent">
                  Editing Alert #{editingAlertId}
                </span>
              </div>
              <div>
                <label
                  htmlFor="edit-alert-condition"
                  className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
                >
                  Condition
                </label>
                <select
                  id="edit-alert-condition"
                  value={editCondition}
                  onChange={(event) =>
                    setEditCondition(event.target.value as AlertCondition)
                  }
                  className="border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary"
                >
                  <option value="ABOVE">ABOVE</option>
                  <option value="BELOW">BELOW</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="edit-alert-price"
                  className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-secondary"
                >
                  Target Price (INR)
                </label>
                <input
                  id="edit-alert-price"
                  type="text"
                  inputMode="decimal"
                  value={editTargetPrice}
                  onChange={(event) => setEditTargetPrice(event.target.value)}
                  className="border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-primary"
                />
              </div>
              <label className="flex items-center gap-2 pb-1.5 text-xs text-primary">
                <input
                  type="checkbox"
                  checked={editIsActive}
                  onChange={(event) => setEditIsActive(event.target.checked)}
                />
                <span className="font-mono text-[11px]">Active</span>
              </label>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={savingAlert}
                  onClick={() => void handleSaveAlert(editingAlertId)}
                  className="border border-accent/60 bg-surface px-3 py-1.5 font-mono text-[11px] text-primary hover:border-accent disabled:opacity-50"
                >
                  {savingAlert ? 'Saving...' : 'Save'}
                </button>
                <button
                  type="button"
                  onClick={() => setEditingAlertId(null)}
                  className="border border-hairline bg-surface px-3 py-1.5 font-mono text-[11px] text-secondary"
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}

        <div className="border border-hairline bg-surface">
          {alertsLoading ? (
            <div className="px-4 py-10 text-center font-mono text-xs text-secondary">
              LOADING PRICE ALERTS...
            </div>
          ) : (
            <DataTable
              columns={alertColumns}
              rows={alerts}
              getRowKey={(row) => row.id}
              emptyMessage="No price alert rules configured yet."
            />
          )}
        </div>
      </section>
    </div>
  )
}
