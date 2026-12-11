interface Envelope<T> {
  code: number | string
  message: string
  data: T
}

export class ApiError extends Error {
  public readonly status: number
  public readonly code: Envelope<unknown>['code']
  public readonly data: unknown

  constructor(
    status: number,
    code: Envelope<unknown>['code'],
    message: string,
    data: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.data = data
  }
}

type SessionIssue = 'expired' | 'password'
let onSessionIssue: (issue: SessionIssue) => void = () => {}
let tokenRequest: Promise<string> | undefined

export function handleSessionIssues(handler: (issue: SessionIssue) => void) {
  onSessionIssue = handler
}

export function isPasswordRequired(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403
    && (error.code === 'password_required' || error.message === '请先修改临时密码')
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '请求失败，请重试'
}

export async function api<T>(
  path: string,
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE' = 'GET',
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  try {
    const headers = new Headers({ Accept: 'application/json' })
    if (method !== 'GET') {
      tokenRequest ??= request<{ token: string }>('/api/auth/csrf')
        .then(({ token }) => token)
        .finally(() => { tokenRequest = undefined })
      headers.set('X-CSRF-Token', await tokenRequest)
      headers.set('Content-Type', 'application/json')
    }
    return await request<T>(path, {
      method,
      headers,
      body: method === 'GET' || method === 'DELETE'
        ? undefined : JSON.stringify(body ?? {}),
      signal,
    })
  } catch (error) {
    if (signal?.aborted) throw signal.reason
    if (error instanceof ApiError && path !== '/api/auth/login' && path !== '/api/auth/me') {
      if (error.status === 401) onSessionIssue('expired')
      if (isPasswordRequired(error)) onSessionIssue('password')
    }
    throw error
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { ...options, credentials: 'same-origin', cache: 'no-store' })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('无法连接 Web 服务，请重试')
  }
  const payload = await response.json().catch(() => null) as Envelope<T> | null
  if (!response.ok || !payload || payload.code !== 0) {
    throw new ApiError(response.status, payload?.code ?? response.status,
      payload?.message ?? 'Web 服务返回了无效响应', payload?.data)
  }
  return payload.data
}
