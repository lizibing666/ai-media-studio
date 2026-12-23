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
