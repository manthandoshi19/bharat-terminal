export type Exchange = 'NSE' | 'BSE'
export type AlertCondition = 'ABOVE' | 'BELOW'
export type NewsCategory = 'NEWS' | 'FILING' | 'MACRO'
export type SortDirection = 'asc' | 'desc'

/**
 * Backend Pydantic v2 serializes Python Decimal values as JSON strings
 * (for example "4125.00"). Allow string | number for safe parsing.
 */
export type DecimalValue = string | number

export interface HealthResponse {
  status: string
  application: string
}

export * from './auth'
export * from './market'
export * from './company'
export * from './watchlist'
export * from './news'
