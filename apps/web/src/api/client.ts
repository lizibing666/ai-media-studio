export interface HealthResponse {
  status: "ok"
  service: string
}

const fallbackBaseUrl = "http://127.0.0.1:8000"

export function apiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL
  return (configured || fallbackBaseUrl).replace(/\/$/, "")
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`)
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`)
  }
  return (await response.json()) as T
}
