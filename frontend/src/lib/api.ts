import { useCallback, useEffect, useState } from 'react'

const TOKEN_KEY = 'codal-sms-token'
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')
export const LOGOUT_EVENT = 'codal-sms-logout'

export type Params = Record<string, string | number | boolean | null | undefined>

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message)
  }
}

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (value: string) => localStorage.setItem(TOKEN_KEY, value),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

function query(params?: Params): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== null && value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {}
  const saved = token.get()
  if (saved) headers.Authorization = `Bearer ${saved}`
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('ارتباط با سرور برقرار نشد؛ اینترنت خود را بررسی کنید.', 0)
  }
  if (response.ok) return response
  const data = await response.json().catch(() => null)
  const message = typeof data?.detail === 'string' ? data.detail : `خطای سرور (کد ${response.status})`
  if (response.status === 401 && path !== '/auth/login') {
    token.clear()
    window.dispatchEvent(new Event(LOGOUT_EVENT))
  }
  throw new ApiError(message, response.status)
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body)
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const api = {
  get: <T>(path: string, params?: Params) => json<T>('GET', path + query(params)),
  post: <T>(path: string, body?: unknown) => json<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => json<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => json<T>('PATCH', path, body),
  delete: (path: string) => json<void>('DELETE', path),
  /** Downloads need the bearer token, so a plain link would not work. */
  async download(path: string, filename: string) {
    const url = URL.createObjectURL(await (await send('GET', path)).blob())
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
  },
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'خطای ناشناخته رخ داد.'
}

interface QueryState<T> {
  key: string | null
  data?: T
  error?: string
}

/** GET with optional polling. Old data stays visible while new filters load. */
export function useQuery<T>(path: string | null, params?: Params, interval?: number) {
  const key = path === null ? null : path + query(params)
  const [state, setState] = useState<QueryState<T>>({ key: null })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (key === null) return
    let alive = true
    let timer = 0
    const load = async () => {
      try {
        const data = await json<T>('GET', key)
        if (alive) setState({ key, data })
      } catch (error) {
        if (alive) setState((old) => ({ key, data: old.key === key ? old.data : undefined, error: errorText(error) }))
      }
      if (alive && interval) timer = window.setTimeout(load, interval)
    }
    void load()
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [key, interval, version])

  const reload = useCallback(() => setVersion((n) => n + 1), [])
  const setData = useCallback((data: T) => setState((old) => ({ ...old, data, error: undefined })), [])
  return { data: state.data, error: state.error, loading: key !== null && state.key !== key, reload, setData }
}
