import type {
  IndexHistoryResponse,
  MarketDashboardResponse,
} from '../types/market'
import api from './api'

export async function getMarketDashboard(): Promise<MarketDashboardResponse> {
  const { data } = await api.get<MarketDashboardResponse>(
    '/api/market/dashboard',
  )
  return data
}

export async function getIndexHistory(
  symbol: string,
  days = 90,
): Promise<IndexHistoryResponse> {
  const { data } = await api.get<IndexHistoryResponse>(
    `/api/market/indices/${encodeURIComponent(symbol)}/history`,
    { params: { days } },
  )
  return data
}
