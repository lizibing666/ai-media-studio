export interface HealthResponse {
  status: "ok"
  service: string
}

const fallbackBaseUrl = "http://127.0.0.1:8000"

export function apiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL
  return (configured || fallbackBaseUrl).replace(/\/$/, "")
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function read<T>(response: Response): Promise<T> {
  if (response.ok) {
    return (await response.json()) as T
  }
  let code = "request_failed"
  let message = `请求失败（${response.status}）`
  try {
    const payload = (await response.json()) as { detail?: unknown }
    const detail = payload.detail
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const body = detail as { code?: unknown; message?: unknown }
      if (typeof body.code === "string") {
        code = body.code
      }
      if (typeof body.message === "string") {
        message = body.message
      }
    } else if (response.status === 422) {
      code = "validation_error"
      message = "请求参数不正确。"
    }
  } catch {
    message = `请求失败（${response.status}）`
  }
  throw new ApiError(response.status, code, message)
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`)
  return read<T>(response)
}

export async function apiSend<T>(path: string, method: string, body?: unknown): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    method,
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return read<T>(response)
}

export async function apiUpload<T>(path: string, body: FormData): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    method: "POST",
    body,
  })
  return read<T>(response)
}

export function apiFileUrl(path: string): string {
  return `${apiBaseUrl()}${path}`
}
