import type { Exchange, NewsCategory, SortDirection } from './api'

export interface NewsCompanySummary {
  id: number
  symbol: string
  name: string
  exchange: Exchange
}

export interface NewsItemResponse {
  id: number
  headline: string
  summary: string
  category: NewsCategory
  source: string
  published_at: string
  company_id: number | null
  company: NewsCompanySummary | null
  is_simulated: boolean
}

export interface NewsListResponse {
  is_simulated: boolean
  total: number
  page: number
  page_size: number
  items: NewsItemResponse[]
}

export interface NewsListParams {
  q?: string
  category?: NewsCategory
  company_id?: number
  page?: number
  page_size?: number
  sort_dir?: SortDirection
}
