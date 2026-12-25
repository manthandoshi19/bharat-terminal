import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { addWatchlistItem, listWatchlists } from '../services/watchlistService'
import type { WatchlistResponse } from '../types/watchlist'
import { normalizeApiError } from '../utils/errors'

interface AddToWatchlistControlProps {
  companyId: number
  symbol: string
}

export function AddToWatchlistControl({
  companyId,
  symbol,
}: AddToWatchlistControlProps) {
  const [watchlists, setWatchlists] = useState<WatchlistResponse[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [loadingLists, setLoadingLists] = useState<boolean>(true)
  const [submitting, setSubmitting] = useState<boolean>(false)
  const [feedback, setFeedback] = useState<{
    tone: 'positive' | 'negative'
    text: string
  } | null>(null)

  useEffect(() => {
    let active = true
    listWatchlists()
      .then((lists) => {
        if (!active) return
        setWatchlists(lists)
        if (lists.length > 0) {
          setSelectedId(String(lists[0].id))
        }
      })
      .catch(() => {
        if (active) setWatchlists([])
      })
      .finally(() => {
        if (active) setSubmitting(false)
        if (active) setLoadingLists(false)
      })
    return () => {
      active = false
    }
  }, [])

  const handleAdd = async () => {
    const watchlistId = Number(selectedId)
    if (!Number.isInteger(watchlistId) || watchlistId <= 0) {
      return
    }
    setSubmitting(true)
    setFeedback(null)
    try {
      await addWatchlistItem(watchlistId, { company_id: companyId })
      const targetName =
        watchlists.find((w) => w.id === watchlistId)?.name ?? 'watchlist'
      setFeedback({
        tone: 'positive',
        text: `Added ${symbol} to ${targetName}.`,
      })
    } catch (error) {
      setFeedback({
        tone: 'negative',
        text: normalizeApiError(error).message,
      })
    } finally {
      setSubmitting(false)
    }
  }

  if (loadingLists) {
    return (
      <span className="font-mono text-[10px] text-secondary">
        LOADING WATCHLISTS...
      </span>
    )
  }

  if (watchlists.length === 0) {
    return (
      <Link
        to="/watchlist"
        className="border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-accent transition-colors hover:border-accent/50"
      >
        Create Watchlist
      </Link>
    )
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex flex-wrap items-center gap-1.5">
        <select
          aria-label="Select watchlist"
          value={selectedId}
          onChange={(event) => {
            setSelectedId(event.target.value)
            setFeedback(null)
          }}
          disabled={submitting}
          className="border border-hairline bg-canvas px-2 py-1 text-xs text-primary focus:border-accent focus:outline-none disabled:opacity-60"
        >
          {watchlists.map((wl) => (
            <option key={wl.id} value={wl.id}>
              {wl.name}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => void handleAdd()}
          disabled={submitting || !selectedId}
          className="border border-accent/60 bg-elevated px-2.5 py-1 font-mono text-[11px] text-primary transition-colors hover:border-accent hover:bg-accent/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? 'Adding...' : '+ Watchlist'}
        </button>
      </div>
      {feedback && (
        <span
          className={`font-mono text-[10px] ${
            feedback.tone === 'positive' ? 'text-gain' : 'text-loss'
          }`}
        >
          {feedback.text}
        </span>
      )}
    </div>
  )
}
