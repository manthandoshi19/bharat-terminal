import type { DecimalValue, Exchange } from './api'

export interface MarketIndexSummary {
  id: number
  symbol: string
  name: string
  exchange: Exchange
  last_value: DecimalValue
  change_pct: DecimalValue
  is_simulated: boolean
}

export interface SectorOverview {
  sector: string
  company_count: number
  total_market_cap_cr: DecimalValue
  avg_change_pct: DecimalValue
  advancers: number
  decliners: number
}

export interface MarketMover {
  id: number
  symbol: string
  name: string
  exchange: Exchange
  sector: string
  last_price: DecimalValue
  change_pct: DecimalValue
  is_simulated: boolean
}

export interface MarketDashboardResponse {
  is_simulated: boolean
  indices: MarketIndexSummary[]
  sectors: SectorOverview[]
  top_gainers: MarketMover[]
  top_losers: MarketMover[]
}

export interface IndexHistoryBar {
  date: string
  open: DecimalValue
  high: DecimalValue
  low: DecimalValue
  close: DecimalValue
}

export interface IndexHistoryResponse {
  is_simulated: boolean
  index: MarketIndexSummary
  history: IndexHistoryBar[]
}
