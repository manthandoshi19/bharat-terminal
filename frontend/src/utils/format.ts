import type { DecimalValue } from '../types/api'

const FALLBACK = '—'

const inrFormatters = new Map<number, Intl.NumberFormat>()
const numberFormatters = new Map<number, Intl.NumberFormat>()

function getInrFormatter(decimals: number): Intl.NumberFormat {
  let formatter = inrFormatters.get(decimals)
  if (!formatter) {
    formatter = new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
    inrFormatters.set(decimals, formatter)
  }
  return formatter
}

function getNumberFormatter(decimals: number): Intl.NumberFormat {
  let formatter = numberFormatters.get(decimals)
  if (!formatter) {
    formatter = new Intl.NumberFormat('en-IN', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
    numberFormatters.set(decimals, formatter)
  }
  return formatter
}

const integerFormatter = new Intl.NumberFormat('en-IN', {
  maximumFractionDigits: 0,
})

const dateFormatter = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
})

const dateTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

/**
 * Parse a serialized Decimal string or number into a finite JS number.
 * Returns null for null, undefined, blank strings, NaN, or Infinity.
 */
export function parseDecimal(
  value: DecimalValue | null | undefined,
): number | null {
  if (value === null || value === undefined) {
    return null
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }
  const trimmed = value.trim()
  if (!trimmed) {
    return null
  }
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : null
}

export function formatDecimal(
  value: DecimalValue | null | undefined,
  decimals = 2,
  fallback = FALLBACK,
): string {
  const num = parseDecimal(value)
  if (num === null) {
    return fallback
  }
  return getNumberFormatter(decimals).format(num)
}

export function formatINR(
  value: DecimalValue | null | undefined,
  decimals = 2,
  fallback = FALLBACK,
): string {
  const num = parseDecimal(value)
  if (num === null) {
    return fallback
  }
  return getInrFormatter(decimals).format(num)
}

export function formatMarketCapCr(
  value: DecimalValue | null | undefined,
  decimals = 0,
  fallback = FALLBACK,
): string {
  const num = parseDecimal(value)
  if (num === null) {
    return fallback
  }
  return `${getInrFormatter(decimals).format(num)} Cr`
}

export function formatPercentChange(
  value: DecimalValue | null | undefined,
  decimals = 2,
  fallback = FALLBACK,
): string {
  const num = parseDecimal(value)
  if (num === null) {
    return fallback
  }
  const sign = num > 0 ? '+' : ''
  return `${sign}${getNumberFormatter(decimals).format(num)}%`
}

export function formatVolume(
  value: DecimalValue | null | undefined,
  fallback = FALLBACK,
): string {
  const num = parseDecimal(value)
  if (num === null || num < 0) {
    return fallback
  }
  return integerFormatter.format(Math.round(num))
}

export function formatDate(
  value: string | Date | null | undefined,
  fallback = FALLBACK,
): string {
  if (!value) {
    return fallback
  }
  const parsed = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return fallback
  }
  return dateFormatter.format(parsed)
}

export function formatDateTime(
  value: string | Date | null | undefined,
  fallback = FALLBACK,
): string {
  if (!value) {
    return fallback
  }
  const parsed = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return fallback
  }
  return dateTimeFormatter.format(parsed)
}
