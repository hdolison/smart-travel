import type { ProblemDetail } from './types'

export class ApiError extends Error {
  readonly problem: ProblemDetail
  readonly status: number

  constructor(status: number, problem: ProblemDetail) {
    super(problem.title || problem.detail || `请求失败 (${status})`)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
  }
}

export type TokenProvider = () => string | null
export type UnauthorizedHandler = () => void

let tokenProvider: TokenProvider = () => null
let unauthorizedHandler: UnauthorizedHandler = () => undefined

export function configureHttp(provider: TokenProvider, onUnauthorized: UnauthorizedHandler) {
  tokenProvider = provider
  unauthorizedHandler = onUnauthorized
}

function authHeaders(): Record<string, string> {
  const token = tokenProvider()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function readProblem(response: Response): Promise<ProblemDetail> {
  try {
    return (await response.json()) as ProblemDetail
  } catch {
    return { title: `请求失败 (${response.status})`, status: response.status }
  }
}

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  Object.entries(authHeaders()).forEach(([key, value]) => headers.set(key, value))
  const response = await fetch(path, { ...init, headers })
  if (response.status === 401) {
    unauthorizedHandler()
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response))
  }
  if (response.status === 204) {
    return undefined as T
  }
  const text = await response.text()
  if (text === '') {
    return undefined as T
  }
  return JSON.parse(text) as T
}

export async function requestForm<T>(path: string, form: FormData): Promise<T> {
  const headers = new Headers()
  headers.set('Accept', 'application/json')
  Object.entries(authHeaders()).forEach(([key, value]) => headers.set(key, value))
  const response = await fetch(path, { method: 'POST', headers, body: form })
  if (response.status === 401) {
    unauthorizedHandler()
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response))
  }
  const text = await response.text()
  return text === '' ? (undefined as T) : (JSON.parse(text) as T)
}

export async function requestBlob(path: string): Promise<Blob> {
  const headers = new Headers()
  Object.entries(authHeaders()).forEach(([key, value]) => headers.set(key, value))
  const response = await fetch(path, { headers })
  if (response.status === 401) {
    unauthorizedHandler()
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response))
  }
  return response.blob()
}

export async function postStream(path: string, body: unknown, signal: AbortSignal): Promise<Response> {
  const headers = new Headers()
  headers.set('Content-Type', 'application/json')
  headers.set('Accept', 'text/event-stream')
  Object.entries(authHeaders()).forEach(([key, value]) => headers.set(key, value))
  const response = await fetch(path, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal,
  })
  if (response.status === 401) {
    unauthorizedHandler()
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response))
  }
  return response
}
