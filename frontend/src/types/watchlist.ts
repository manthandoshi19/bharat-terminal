import type { AlertCondition, DecimalValue, Exchange } from './api'

export interface WatchlistCreateRequest {
  name: string
}

export interface WatchlistUpdateRequest {
  name: string
}

export interface WatchlistResponse {
  id: number
  name: string
  created_at: string
  company_count: number
}

export interface WatchlistItemCreateRequest {
  company_id: number
}

export interface WatchlistItemResponse {
  id: number
  watchlist_id: number
  company_id: number
  symbol: string
  name: string
  exchange: Exchange
  last_price: DecimalValue
  change_pct: DecimalValue
  added_at: string
  is_simulated: boolean
}

export interface PriceAlertCreateRequest {
  company_id: number
  condition: AlertCondition
  target_price: DecimalValue
  is_active?: boolean
}

export interface PriceAlertUpdateRequest {
  target_price?: DecimalValue
  condition?: AlertCondition
  is_active?: boolean
}

export interface PriceAlertResponse {
  id: number
  company_id: number
  symbol: string
  name: string
  exchange: Exchange
  last_price: DecimalValue
  change_pct: DecimalValue
  condition: AlertCondition
  target_price: DecimalValue
  is_active: boolean
  is_triggered: boolean
  triggered_at: string | null
  created_at: string
  updated_at: string
  is_simulated: boolean
}
