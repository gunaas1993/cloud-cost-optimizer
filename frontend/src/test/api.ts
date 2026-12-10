/**
 * A fake API for component tests. Routes are keyed by "METHOD /path" (query string ignored).
 * A route is a response body, a Response, or a function of the Request that returns either.
 */
import { vi } from 'vitest'

type RouteResult = unknown
type Route = RouteResult | ((request: Request) => RouteResult | Promise<RouteResult>)

export interface RecordedCall {
  method: string
  url: URL
  body: string
}

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

export function apiError(status: number, code: string, message: string): Response {
  return json(status, { error: { code, message, details: null } })
}

export function mockApi(routes: Record<string, Route>) {
  const calls: RecordedCall[] = []
  const fetchMock = vi.fn(async (input: Request) => {
    const url = new URL(input.url)
    const key = `${input.method} ${url.pathname}`
    calls.push({ method: input.method, url, body: input.body ? await input.clone().text() : '' })
    if (!(key in routes)) return apiError(404, 'not_found', `No mock for ${key}`)
    const route = routes[key]
    const result = typeof route === 'function' ? await route(input) : route
    if (result instanceof Response) return result
    return result === undefined ? new Response(null, { status: 204 }) : json(200, result)
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    calls,
    /** Calls to one route, in order. */
    callsTo: (method: string, path: string) => calls.filter((c) => c.method === method && c.url.pathname === path),
  }
}
