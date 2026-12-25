import axios from 'axios'

export type ApiErrorCode =
  | 'NETWORK'
  | 'UNAUTHORIZED'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'VALIDATION'
  | 'RATE_LIMITED'
  | 'SERVER'
  | 'UNKNOWN'

export interface NormalizedApiError {
  status: number | null
  code: ApiErrorCode
  message: string
  retryAfterSeconds?: number
  fieldErrors?: Record<string, string>
}

interface FastApiValidationItem {
  loc?: Array<string | number>
  msg?: string
}

interface FastApiErrorPayload {
  detail?: string | FastApiValidationItem[]
}

function parseRetryAfter(headers: unknown): number | undefined {
  if (!headers || typeof headers !== 'object') {
    return undefined
  }
  const record = headers as Record<string, unknown>
  const raw = record['retry-after'] ?? record['Retry-After']
  if (typeof raw === 'number' && Number.isFinite(raw) && raw >= 0) {
    return Math.ceil(raw)
  }
  if (typeof raw === 'string') {
    const parsed = Number(raw.trim())
    if (Number.isFinite(parsed) && parsed >= 0) {
      return Math.ceil(parsed)
    }
  }
  return undefined
}

function extractValidationDetails(detail: unknown): {
  message: string
  fieldErrors?: Record<string, string>
} {
  if (typeof detail === 'string' && detail.trim()) {
    return { message: detail.trim() }
  }
  if (!Array.isArray(detail) || detail.length === 0) {
    return { message: 'Request validation failed.' }
  }

  const fieldErrors: Record<string, string> = {}
  const messages: string[] = []

  for (const item of detail) {
    if (!item || typeof item !== 'object') {
      continue
    }
    const entry = item as FastApiValidationItem
    const msg = typeof entry.msg === 'string' ? entry.msg.trim() : ''
    if (!msg) {
      continue
    }
    const loc = Array.isArray(entry.loc)
      ? entry.loc.filter(
          (segment) =>
            segment !== 'body' && segment !== 'query' && segment !== 'path',
        )
      : []
    const field = loc.length > 0 ? String(loc[loc.length - 1]) : ''
    if (field) {
      fieldErrors[field] = msg
      messages.push(`${field}: ${msg}`)
    } else {
      messages.push(msg)
    }
  }

  return {
    message:
      messages.length > 0
        ? messages.join(' ')
        : 'Request validation failed.',
    fieldErrors: Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined,
  }
}

export function normalizeApiError(error: unknown): NormalizedApiError {
  if (!axios.isAxiosError(error)) {
    return {
      status: null,
      code: 'UNKNOWN',
      message: 'An unexpected error occurred.',
    }
  }

  if (!error.response) {
    return {
      status: null,
      code: 'NETWORK',
      message: 'Unable to reach the server. Check your connection and try again.',
    }
  }

  const { status, data, headers } = error.response
  const payload = (data && typeof data === 'object' ? data : {}) as FastApiErrorPayload
  const detailText =
    typeof payload.detail === 'string' && payload.detail.trim()
      ? payload.detail.trim()
      : null

  switch (status) {
    case 401:
      return {
        status,
        code: 'UNAUTHORIZED',
        message: detailText ?? 'Authentication required or session expired.',
      }
    case 404:
      return {
        status,
        code: 'NOT_FOUND',
        message: detailText ?? 'Requested resource was not found.',
      }
    case 409:
      return {
        status,
        code: 'CONFLICT',
        message: detailText ?? 'Resource conflict.',
      }
    case 422: {
      const parsed = extractValidationDetails(payload.detail)
      return {
        status,
        code: 'VALIDATION',
        message: parsed.message,
        fieldErrors: parsed.fieldErrors,
      }
    }
    case 429: {
      const retryAfterSeconds = parseRetryAfter(headers)
      const waitHint =
        retryAfterSeconds !== undefined
          ? ` Please retry in ${retryAfterSeconds}s.`
          : ''
      return {
        status,
        code: 'RATE_LIMITED',
        message: `${detailText ?? 'Too many requests.'}${waitHint}`.trim(),
        retryAfterSeconds,
      }
    }
    default:
      if (status >= 500) {
        return {
          status,
          code: 'SERVER',
          message:
            detailText ?? 'Server error occurred. Please try again later.',
        }
      }
      return {
        status,
        code: 'UNKNOWN',
        message: detailText ?? 'Request could not be completed.',
      }
  }
}
