import type {
  PriceAlertCreateRequest,
  PriceAlertResponse,
  PriceAlertUpdateRequest,
  WatchlistCreateRequest,
  WatchlistItemCreateRequest,
  WatchlistItemResponse,
  WatchlistResponse,
  WatchlistUpdateRequest,
} from '../types/watchlist'
import api from './api'

export async function listWatchlists(): Promise<WatchlistResponse[]> {
  const { data } = await api.get<WatchlistResponse[]>('/api/watchlists')
  return data
}

export async function createWatchlist(
  payload: WatchlistCreateRequest,
): Promise<WatchlistResponse> {
  const { data } = await api.post<WatchlistResponse>('/api/watchlists', payload)
  return data
}

export async function renameWatchlist(
  watchlistId: number,
  payload: WatchlistUpdateRequest,
): Promise<WatchlistResponse> {
  const { data } = await api.patch<WatchlistResponse>(
    `/api/watchlists/${watchlistId}`,
    payload,
  )
  return data
}

export async function deleteWatchlist(watchlistId: number): Promise<void> {
  await api.delete(`/api/watchlists/${watchlistId}`)
}

export async function listWatchlistItems(
  watchlistId: number,
): Promise<WatchlistItemResponse[]> {
  const { data } = await api.get<WatchlistItemResponse[]>(
    `/api/watchlists/${watchlistId}/items`,
  )
  return data
}

export async function addWatchlistItem(
  watchlistId: number,
  payload: WatchlistItemCreateRequest,
): Promise<WatchlistItemResponse> {
  const { data } = await api.post<WatchlistItemResponse>(
    `/api/watchlists/${watchlistId}/items`,
    payload,
  )
  return data
}

export async function removeWatchlistItem(
  watchlistId: number,
  itemId: number,
): Promise<void> {
  await api.delete(`/api/watchlists/${watchlistId}/items/${itemId}`)
}

export async function listAlerts(): Promise<PriceAlertResponse[]> {
  const { data } = await api.get<PriceAlertResponse[]>('/api/alerts')
  return data
}

export async function createAlert(
  payload: PriceAlertCreateRequest,
): Promise<PriceAlertResponse> {
  const { data } = await api.post<PriceAlertResponse>('/api/alerts', payload)
  return data
}

export async function updateAlert(
  alertId: number,
  payload: PriceAlertUpdateRequest,
): Promise<PriceAlertResponse> {
  const { data } = await api.patch<PriceAlertResponse>(
    `/api/alerts/${alertId}`,
    payload,
  )
  return data
}

export async function deleteAlert(alertId: number): Promise<void> {
  await api.delete(`/api/alerts/${alertId}`)
}
