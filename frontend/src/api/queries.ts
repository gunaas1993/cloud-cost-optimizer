/**
 * TanStack Query hooks, one per API call the dashboard makes (design section 11.2).
 *
 * Changes that can alter findings (uploads, deletes, demo data, analysis runs) invalidate every
 * query, because each of them can change the summary, the findings, and the history at once.
 */
import { keepPreviousData, skipToken, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api, unwrap } from './client'
import type { FindingPatch, FindingQuery, Scan } from './client'

/** The Findings page filters: exactly the query parameters of GET /findings. */
export type FindingFilters = FindingQuery

/** Cache keys. Every hook uses these, so invalidation and cache seeding stay consistent. */
export const queryKeys = {
  meta: ['meta'],
  summary: ['summary'],
  costTrend: (days: number) => ['cost-trend', days],
  findings: (filters: FindingFilters) => ['findings', filters],
  finding: (id: number | null) => ['finding', id],
  remediation: (id: number | null) => ['remediation', id],
  ingestions: (page: number) => ['ingestions', page],
  rules: ['rules'],
  analyses: ['analyses'],
  latestScan: ['scans', 'latest'],
  scan: (id: number | null) => ['scans', id],
} as const

/** How often the dashboard asks for the status of a running scan (design section 2.4). */
export const SCAN_POLL_MS = 2000

/**
 * Polls before the dashboard stops asking: 15 minutes. A scan waits up to 10 minutes for a busy
 * analysis, so a scan still running after this is stuck, and polling it forever helps no one.
 */
export const MAX_SCAN_POLLS = (15 * 60 * 1000) / SCAN_POLL_MS

/** Server settings the dashboard needs: demo mode, upload limit, formats, and scan Regions. */
export function useMeta() {
  return useQuery({
    queryKey: queryKeys.meta,
    queryFn: async () => unwrap(await api.GET('/api/v1/meta')),
    staleTime: Infinity,
  })
}

/** KPIs, breakdowns, top findings, and the last analysis run. */
export function useSummary() {
  return useQuery({
    queryKey: queryKeys.summary,
    queryFn: async () => unwrap(await api.GET('/api/v1/summary')),
  })
}

/** Daily spend per service over the last `days` days of billing data. */
export function useCostTrend(days = 30) {
  return useQuery({
    queryKey: queryKeys.costTrend(days),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/costs/trend', { params: { query: { days } } })),
  })
}

/** One page of findings. The previous page stays on screen while the next one loads. */
export function useFindings(filters: FindingFilters) {
  return useQuery({
    queryKey: queryKeys.findings(filters),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/findings', { params: { query: filters } })),
    placeholderData: keepPreviousData,
  })
}

/** One finding with its evidence. Pass null to fetch nothing. */
export function useFinding(id: number | null) {
  return useQuery({
    queryKey: queryKeys.finding(id),
    queryFn:
      id === null
        ? skipToken
        : async () =>
            unwrap(await api.GET('/api/v1/findings/{finding_id}', { params: { path: { finding_id: id } } })),
  })
}

/** The generated remediation for one finding. Pass null to fetch nothing. */
export function useRemediation(id: number | null) {
  return useQuery({
    queryKey: queryKeys.remediation(id),
    queryFn:
      id === null
        ? skipToken
        : async () =>
            unwrap(
              await api.GET('/api/v1/findings/{finding_id}/remediation', {
                params: { path: { finding_id: id } },
              }),
            ),
  })
}

/** Every rule with its thresholds and open finding count. */
export function useRules() {
  return useQuery({
    queryKey: queryKeys.rules,
    queryFn: async () => unwrap(await api.GET('/api/v1/rules')),
  })
}

/** The 200 most recent analysis runs and the total number of runs. */
export function useAnalyses() {
  return useQuery({
    queryKey: queryKeys.analyses,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/analyses', { params: { query: { page_size: 200 } } })),
  })
}

/** One page of uploads, newest first. */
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

/** True while a scan is queued or running. */
export function isScanActive(scan: Scan | null | undefined): boolean {
  return scan?.status === 'queued' || scan?.status === 'running'
}

/**
 * One scan, polled every SCAN_POLL_MS while it is queued or running, up to MAX_SCAN_POLLS times.
 * `stalled` turns true when polling stops at that limit with the scan still unfinished.
 *
 * When the scan finishes, every query refreshes, because the scan changed the inventory and its
 * analysis changed the findings. The scan only reports success after that analysis.
 */
export function useScan(id: number | null): { scan: Scan | undefined; stalled: boolean } {
  const queryClient = useQueryClient()
  const key = queryKeys.scan(id)
  const query = useQuery({
    queryKey: key,
    queryFn:
      id === null
        ? skipToken
        : async () => unwrap(await api.GET('/api/v1/scans/{scan_id}', { params: { path: { scan_id: id } } })),
    refetchInterval: ({ state }) =>
      isScanActive(state.data) && state.dataUpdateCount < MAX_SCAN_POLLS ? SCAN_POLL_MS : false,
    // Re-render after every poll, even an unchanged one, so the poll count below stays current.
    notifyOnChangeProps: ['data', 'dataUpdatedAt'],
  })
  const active = isScanActive(query.data)
  const polls = queryClient.getQueryState(key)?.dataUpdateCount ?? 0
  const wasActive = useRef(false)
  useEffect(() => {
    if (wasActive.current && !active) void queryClient.invalidateQueries()
    wasActive.current = active
  }, [active, queryClient])
  return { scan: query.data, stalled: active && polls >= MAX_SCAN_POLLS }
}

/**
 * Starts a scan of these Regions. The queued scan goes straight into the cache, so useScan sees
 * it as active from the start and refreshes the page even when the scan finishes before the
 * first poll.
 */
export function useStartScan() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (regions: string[]) =>
      unwrap(await api.POST('/api/v1/scans/aws', { body: { regions } })),
    onSuccess: (scan) => queryClient.setQueryData(queryKeys.scan(scan.id), scan),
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

/** Runs the analysis now. */
export function useRunAnalysis() {
  return useRefreshingMutation(async () => unwrap(await api.POST('/api/v1/analyses')))
}

/** Loads the sample files and runs the analysis (demo mode only). */
export function useSeedDemo() {
  return useRefreshingMutation(async () => unwrap(await api.POST('/api/v1/demo/seed')))
}

/** One upload: the file, an optional format that skips detection, and whether to replace a duplicate. */
export interface UploadArgs {
  file: File
  sourceType?: string
  force?: boolean
}

/** Uploads a billing export or inventory as multipart form data. */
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

/** Deletes an upload and its rows; the API then runs the analysis again (R1.12). */
export function useDeleteIngestion() {
  return useRefreshingMutation(async (id: number) =>
    unwrap(
      await api.DELETE('/api/v1/ingestions/{ingestion_id}', {
        params: { path: { ingestion_id: id } },
      }),
    ),
  )
}

/** Acknowledges, suppresses (with a reason), or reopens a finding. */
export function useUpdateFindingStatus() {
  return useRefreshingMutation(async ({ id, status, reason = null }: FindingPatch & { id: number }) =>
    unwrap(
      await api.PATCH('/api/v1/findings/{finding_id}', {
        params: { path: { finding_id: id } },
        body: { status, reason },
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
