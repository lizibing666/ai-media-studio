import { apiFileUrl, apiGet, apiSend } from "./client"

export interface AuditionProviderStatus {
  provider: string
  configured: boolean
  allowed: boolean
  remaining: number | null
  unit: string
  reason: string
  billing_mode: string
}

export interface AuditionStatus {
  text: string
  character_count: number
  providers: AuditionProviderStatus[]
  paid_calls_allowed: boolean
}

export interface AuditionRecommendation {
  provider: string
  model: string
  speaker: string
  speaker_name?: string
  speed: number
  reason: string
}

export interface AuditionCatalog {
  content_kind: string
  text: string
  character_count: number
  recommendations: AuditionRecommendation[]
  manual_override: boolean
}

export interface AuditionClip {
  provider: string
  model: string
  speaker: string
  speaker_name?: string
  speed: number
  generated_at: string | null
  elapsed_ms: number | null
  duration_ms: number | null
  byte_size: number | null
  cost_cny: number | null
  cost_note: string
  quota_reason: string
  remaining_quota: number | null
  status: string
  skip_reason: string
  real_provider_audio: boolean
  audio_path: string | null
}

export interface AuditionSession {
  id: string
  created_at: string
  content_kind: string
  text: string
  character_count: number
  source: string
  clips: AuditionClip[]
  scores: Record<string, Record<string, number | null>>
  notes: string
}

export function readAuditionStatus() {
  return apiGet<AuditionStatus>("/api/v1/voice-auditions/status")
}

export function readAuditionCatalog(kind: string) {
  return apiGet<AuditionCatalog>(`/api/v1/voice-auditions/catalog?content_kind=${encodeURIComponent(kind)}`)
}

export function createAudition(body: {
  content_kind: string
  overrides?: Record<string, { speaker?: string; model?: string; speed?: number }>
}) {
  return apiSend<AuditionSession>("/api/v1/voice-auditions", "POST", body)
}

export function readLatestAudition() {
  return apiGet<AuditionSession>("/api/v1/voice-auditions/latest")
}

export function saveAuditionScores(sessionId: string, scores: Record<string, Record<string, number | null>>) {
  return apiSend<AuditionSession>(`/api/v1/voice-auditions/${sessionId}/scores`, "POST", { scores })
}

export function auditionClipUrl(path: string) {
  return apiFileUrl(path)
}
