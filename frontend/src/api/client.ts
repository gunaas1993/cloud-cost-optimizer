/**
 * Typed HTTP client for the CCO API.
 *
 * Request and response types come from `schema.d.ts`, which `make gen-api` generates from the
 * backend's OpenAPI document (design section 11.3). Do not write API types by hand.
 */
import createClient from 'openapi-fetch'
import type { components, operations, paths } from './schema'

type Schemas = components['schemas']

// Short names for the generated schema types the dashboard uses.
export type AnalysisRun = Schemas['AnalysisRunOut']
export type BreakdownItem = Schemas['BreakdownItem']
export type CostTrend = Schemas['CostTrendOut']
export type Finding = Schemas['FindingOut']
/** Query parameters of GET /findings, as the API declares them. */
export type FindingQuery = NonNullable<operations['list_findings_api_v1_findings_get']['parameters']['query']>
export type FindingStatus = Finding['status']
/** The statuses a user can set; only analysis resolves a finding (design section 8.2). */
export type FindingStatusChange = Schemas['FindingPatch']['status']
export type FindingPatch = Schemas['FindingPatch']
export type Ingestion = Schemas['IngestionOut']
export type Meta = Schemas['MetaOut']
export type Remediation = Schemas['RemediationOut']
export type RemediationStep = Schemas['StepOut']
export type Rule = Schemas['RuleOut']
export type RowError = Schemas['RowErrorOut']
export type Scan = Schemas['ScanOut']
export type Summary = Schemas['SummaryOut']
/** One page of a list endpoint. */
export type Page<T> = { items: T[]; total: number; page: number; page_size: number }

/** A failed request, carrying the fields of the API's error envelope (design section 10). */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

/** The typed client. Paths, parameters, and bodies are checked against the OpenAPI contract. */
export const api = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? '',
  // Look up fetch on every call rather than once, so tests can replace it.
  fetch: (request) => globalThis.fetch(request),
})

interface FetchResult<T> {
  data?: T
  error?: unknown
  response: Response
}

/** Returns the response data, or throws an ApiError built from the error envelope. */
export function unwrap<T>({ data, error, response }: FetchResult<T>): T {
  if (!response.ok) {
    throw toApiError(response.status, error)
  }
  return data as T
}

/** Builds an ApiError from the error envelope, or a generic one when the body is not an envelope. */
function toApiError(status: number, body: unknown): ApiError {
  const envelope = (body as { error?: { code?: unknown; message?: unknown; details?: unknown } })
    ?.error
  if (envelope && typeof envelope.code === 'string' && typeof envelope.message === 'string') {
    return new ApiError(status, envelope.code, envelope.message, envelope.details)
  }
  return new ApiError(status, 'http_error', `The request failed with status ${status}.`)
}
