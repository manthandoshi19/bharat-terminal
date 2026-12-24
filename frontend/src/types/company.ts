import type { DecimalValue, Exchange, SortDirection } from './api'

export interface CompanyScreenerItem {
  id: number
  symbol: string
  name: string
  exchange: Exchange
  sector: string
  industry: string
  market_cap_cr: DecimalValue
  pe_ratio: DecimalValue | null
  pb_ratio: DecimalValue | null
  roe_pct: DecimalValue | null
  dividend_yield_pct: DecimalValue | null
  last_price: DecimalValue
  change_pct: DecimalValue
  week_52_high: DecimalValue | null
  week_52_low: DecimalValue | null
  is_simulated: boolean
}

export interface ScreenerResponse {
  is_simulated: boolean
  total: number
  page: number
  page_size: number
  items: CompanyScreenerItem[]
}

export interface ScreenerParams {
  q?: string
  exchange?: Exchange
  sector?: string
  min_pe?: DecimalValue
  max_pe?: DecimalValue
  min_roe?: DecimalValue
  min_market_cap?: DecimalValue
  min_div_yield?: DecimalValue
  sort_by?: string
  sort_dir?: SortDirection
  page?: number
  page_size?: number
}

export interface CompanyProfileResponse {
  is_simulated: boolean
  id: number
  symbol: string
  name: string
  exchange: Exchange
  sector: string
  industry: string
  description: string | null
  website: string | null
  market_cap_cr: DecimalValue
  pe_ratio: DecimalValue | null
  pb_ratio: DecimalValue | null
  roe_pct: DecimalValue | null
  dividend_yield_pct: DecimalValue | null
  last_price: DecimalValue
  change_pct: DecimalValue
  week_52_high: DecimalValue | null
  week_52_low: DecimalValue | null
}

export interface CompanyHistoryBar {
  date: string
  open: DecimalValue
  high: DecimalValue
  low: DecimalValue
  close: DecimalValue
  volume: number
}

export interface CompanyHistoryResponse {
  is_simulated: boolean
  company: CompanyProfileResponse
  history: CompanyHistoryBar[]
}
