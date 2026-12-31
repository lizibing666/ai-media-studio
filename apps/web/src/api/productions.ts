import { apiGet, apiSend } from "./client"
import type { Page } from "./resources"

export type ProductionStatus = "blocked" | "ready" | "cancelled"
export type RequirementStatus = "missing" | "linked" | "submitted" | "accepted" | "rejected"

export interface ProductionShot {
  id: string
  sequence_no: number
  shot_key: string
  narration: string
  duration_seconds: number
  required: boolean
  requirement_status: RequirementStatus
  accepted_asset_id: string | null
}

export interface ProductionReadiness {
  content_idea_id: string
  project_id: string
  script_artifact_id: string | null
  breakdown_id: string | null
  can_create: boolean
  status: "blocked" | "ready"
  blockers: string[]
  shot_count: number
  required_shot_count: number
  accepted_shot_count: number
  shots: ProductionShot[]
}

export interface ProductionJob {
  id: string
  workspace_id: string
  project_id: string
  content_idea_id: string
  video_task_id: string
  script_artifact_id: string
  breakdown_id: string
  title: string
  status: ProductionStatus
  shot_count: number
  required_shot_count: number
  accepted_shot_count: number
  shots: ProductionShot[]
  created_at: string
  updated_at: string
}

export function readProductionReadiness(ideaId: string) {
  return apiGet<ProductionReadiness>(`/api/v1/content-ideas/${ideaId}/video-production-readiness`)
}

export function createProductionJob(ideaId: string, title?: string) {
  return apiSend<ProductionJob>(`/api/v1/content-ideas/${ideaId}/video-productions`, "POST", title ? { title } : {})
}

export function listProductionJobs(projectId: string, page = 1, pageSize = 20, ideaId?: string) {
  const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  if (ideaId) params.set("content_idea_id", ideaId)
  return apiGet<Page<ProductionJob>>(`/api/v1/projects/${projectId}/video-productions?${params}`)
}

export function refreshProductionJob(jobId: string) {
  return apiSend<ProductionJob>(`/api/v1/video-productions/${jobId}/refresh`, "POST", {})
}

export function cancelProductionJob(jobId: string) {
  return apiSend<ProductionJob>(`/api/v1/video-productions/${jobId}/cancel`, "POST", {})
}

export interface VoiceStatus {
  configured: boolean
  provider: string
  model: string
  speaker: string
}

export interface ProductionVoiceShot {
  shot_id: string
  sequence_no: number
  shot_key: string
  narration: string
  status: string
  asset_id: string | null
  task_id: string | null
  error_code: string | null
  error_message: string | null
  can_retry: boolean
  retry_requires_confirmation: boolean
}

export interface ProductionVoiceover {
  job_id: string
  configured: boolean
  shot_count: number
  ready_count: number
  shots: ProductionVoiceShot[]
}

export interface VoiceGenerationTask {
  id: string
  shot_id: string
  status: string
  asset_id: string | null
  error_code: string | null
  error_message: string | null
  can_retry: boolean
  retry_requires_confirmation: boolean
}

export function readVoiceStatus() {
  return apiGet<VoiceStatus>("/api/v1/ai/voice-status")
}

export function readProductionVoiceovers(jobId: string) {
  return apiGet<ProductionVoiceover>(`/api/v1/video-productions/${jobId}/voiceovers`)
}

export function generateProductionVoiceovers(jobId: string) {
  return apiSend<ProductionVoiceover>(`/api/v1/video-productions/${jobId}/voiceovers`, "POST", {})
}

export function retryVoiceGeneration(taskId: string, confirmUnknown = false) {
  return apiSend<VoiceGenerationTask>(`/api/v1/voice-generations/${taskId}/retry`, "POST", {
    confirm_unknown_result: confirmUnknown,
  })
}

export interface SubtitleTrack {
  id: string
  production_job_id: string
  status: string
  language: string
  cue_count: number
  asset_id: string | null
  body: string
}

export interface VideoComposeJob {
  id: string
  production_job_id: string
  status: string
  visual_style: string
  qc_status: string
  qc_report: string
  subtitle_track_id: string | null
  output_asset_id: string | null
  duration_ms: number | null
  error_code: string | null
  error_message: string | null
}

export interface FilmAssemble {
  production_job_id: string
  subtitles: SubtitleTrack
  compose: VideoComposeJob
}

export function readProductionSubtitles(jobId: string) {
  return apiGet<SubtitleTrack>(`/api/v1/video-productions/${jobId}/subtitles`)
}

export function generateProductionSubtitles(jobId: string) {
  return apiSend<SubtitleTrack>(`/api/v1/video-productions/${jobId}/subtitles`, "POST", {})
}

export function readProductionCompose(jobId: string) {
  return apiGet<VideoComposeJob>(`/api/v1/video-productions/${jobId}/compose`)
}

export function assembleProductionFilm(jobId: string) {
  return apiSend<FilmAssemble>(`/api/v1/video-productions/${jobId}/assemble`, "POST", {})
}
