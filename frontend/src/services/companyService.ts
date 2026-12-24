import type { Exchange } from '../types/api'
import type {
  CompanyHistoryResponse,
  CompanyProfileResponse,
  ScreenerParams,
  ScreenerResponse,
} from '../types/company'
import api from './api'

export async function screenCompanies(
  params: ScreenerParams = {},
): Promise<ScreenerResponse> {
  const { data } = await api.get<ScreenerResponse>('/api/screener', {
    params,
  })
  return data
}

export async function getCompanyProfile(
  symbol: string,
  exchange?: Exchange,
): Promise<CompanyProfileResponse> {
  const { data } = await api.get<CompanyProfileResponse>(
    `/api/companies/${encodeURIComponent(symbol)}`,
    {
      params: exchange ? { exchange } : undefined,
    },
  )
  return data
}

export async function getCompanyHistory(
  symbol: string,
  days = 90,
  exchange?: Exchange,
): Promise<CompanyHistoryResponse> {
  const { data } = await api.get<CompanyHistoryResponse>(
    `/api/companies/${encodeURIComponent(symbol)}/history`,
    {
      params: exchange ? { days, exchange } : { days },
    },
  )
  return data
}
