/**
 * TanStack Query hooks, one per API call the dashboard makes (design section 11.2).
 *
 * Changes that can alter findings (uploads, deletes, demo data, analysis runs) invalidate every
 * query, because each of them can change the summary, the findings, and the history at once.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api, unwrap } from './client'
import type { FindingQuery, Scan } from './client'

export type FindingFilters = FindingQuery

export const queryKeys = {
  meta: ['meta'],
  summary: ['summary'],
  costTrend: (days: number) => ['cost-trend', days],
  findings: (filters: FindingFilters) => ['findings', filters],
  finding: (id: number) => ['finding', id],
  remediation: (id: number) => ['remediation', id],
  ingestions: (page: number) => ['ingestions', page],
  rules: ['rules'],
  analyses: ['analyses'],
  latestScan: ['scans', 'latest'],
  scan: (id: number) => ['scans', id],
} as const

/** How often the dashboard asks for the status of a running scan (design section 2.4). */
export const SCAN_POLL_MS = 2000

export function useMeta() {
  return useQuery({
    queryKey: queryKeys.meta,
    queryFn: async () => unwrap(await api.GET('/api/v1/meta')),
    staleTime: Infinity,
  })
}

export function useSummary() {
  return useQuery({
    queryKey: queryKeys.summary,
    queryFn: async () => unwrap(await api.GET('/api/v1/summary')),
  })
}

export function useCostTrend(days = 30) {
  return useQuery({
    queryKey: queryKeys.costTrend(days),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/costs/trend', { params: { query: { days } } })),
  })
}

export function useFindings(filters: FindingFilters) {
  return useQuery({
    queryKey: queryKeys.findings(filters),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/findings', { params: { query: filters } })),
    placeholderData: keepPreviousData,
  })
}

export function useFinding(id: number | null) {
  return useQuery({
    queryKey: queryKeys.finding(id ?? 0),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/findings/{finding_id}', { params: { path: { finding_id: id! } } })),
    enabled: id !== null,
  })
}

export function useRemediation(id: number | null) {
  return useQuery({
    queryKey: queryKeys.remediation(id ?? 0),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/findings/{finding_id}/remediation', {
          params: { path: { finding_id: id! } },
        }),
      ),
    enabled: id !== null,
  })
}

export function useRules() {
  return useQuery({
    queryKey: queryKeys.rules,
    queryFn: async () => unwrap(await api.GET('/api/v1/rules')),
  })
}

export function useAnalyses() {
  return useQuery({
    queryKey: queryKeys.analyses,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/analyses', { params: { query: { page_size: 200 } } })),
  })
}

export function useIngestions(page = 1) {
  return useQuery({
    queryKey: queryKeys.ingestions(page),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/ingestions', { params: { query: { page } } })),
    placeholderData: keepPreviousData,
  })
}

/** The most recent scan, so its status survives leaving and reopening the page. */
export function useLatestScan() {
  return useQuery({
    queryKey: queryKeys.latestScan,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/scans', { params: { query: { page_size: 1 } } })).items[0] ?? null,
  })
}

export function isScanActive(scan: Scan | null | undefined): boolean {
  return scan?.status === 'queued' || scan?.status === 'running'
}

/**
 * One scan, polled every SCAN_POLL_MS while it is queued or running. When it finishes, every
 * query refreshes, because the scan changed the inventory and the analysis changed the findings.
 */
export function useScan(id: number | null) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: queryKeys.scan(id ?? 0),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/scans/{scan_id}', { params: { path: { scan_id: id! } } })),
    enabled: id !== null,
    refetchInterval: (current) => (isScanActive(current.state.data) ? SCAN_POLL_MS : false),
  })
  const active = isScanActive(query.data)
  const wasActive = useRef(false)
  useEffect(() => {
    if (wasActive.current && !active) void queryClient.invalidateQueries()
    wasActive.current = active
  }, [active, queryClient])
  return query
}

export function useStartScan() {
  return useMutation({
    mutationFn: async (regions: string[]) =>
      unwrap(await api.POST('/api/v1/scans/aws', { body: { regions } })),
  })
}

/** A mutation whose success refreshes every query. */
function useRefreshingMutation<TArgs, TResult>(run: (args: TArgs) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: () => queryClient.invalidateQueries(),
  })
}

export function useRunAnalysis() {
  return useRefreshingMutation(async () => unwrap(await api.POST('/api/v1/analyses')))
}

export function useSeedDemo() {
  return useRefreshingMutation(async () => unwrap(await api.POST('/api/v1/demo/seed')))
}

export interface UploadArgs {
  file: File
  sourceType?: string
  force?: boolean
}

export function useUpload() {
  return useRefreshingMutation(async ({ file, sourceType, force = false }: UploadArgs) => {
    const form = new FormData()
    form.append('file', file)
    if (sourceType) form.append('source_type', sourceType)
    form.append('force', String(force))
    return unwrap(
      await api.POST('/api/v1/ingestions', {
        // The generated type describes the form fields; the browser sends the FormData as is.
        body: { file: '', force },
        bodySerializer: () => form,
      }),
    )
  })
}

export function useDeleteIngestion() {
  return useRefreshingMutation(async (id: number) =>
    unwrap(
      await api.DELETE('/api/v1/ingestions/{ingestion_id}', {
        params: { path: { ingestion_id: id } },
      }),
    ),
  )
}

export function useUpdateFindingStatus() {
  return useRefreshingMutation(
    async (args: { id: number; status: 'open' | 'acknowledged' | 'suppressed'; reason?: string }) =>
      unwrap(
        await api.PATCH('/api/v1/findings/{finding_id}', {
          params: { path: { finding_id: args.id } },
          body: { status: args.status, reason: args.reason ?? null },
        }),
      ),
  )
}

/** Downloads the bash script for the selected findings (design section 9.4). */
export function useDownloadPlan() {
  return useMutation({
    mutationFn: async (findingIds: number[]) =>
      unwrap(
        await api.POST('/api/v1/remediation-plans', {
          body: { finding_ids: findingIds },
          parseAs: 'blob',
        }),
      ) as Blob,
  })
}
