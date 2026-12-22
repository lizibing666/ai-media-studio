import { apiGet, apiSend } from "./client"

export type RequirementStatus = "missing" | "linked" | "submitted" | "accepted" | "rejected"

export interface LinkedAssetSummary {
  id: string
  logical_name: string
  preview_available: boolean
  review_status: string | null
  shot_key: string | null
}

export interface ShotRequirement {
  id: string
  name: string
  visual_description: string
  image_prompt: string
  material_type: "image"
  required: boolean
  status: RequirementStatus
  linked_assets: LinkedAssetSummary[]
}

export interface ScriptShot {
  id: string
  breakdown_id: string
  project_id: string
  content_idea_id: string
  sequence_no: number
  shot_key: string
  narration: string
  visual_description: string
  scene_description: string
  duration_seconds: number
  shot_type: string | null
  image_prompt: string
  origin: "ai" | "manual"
  human_edited: boolean
  requirement: ShotRequirement
  created_at: string
  updated_at: string
}

export interface ShotBreakdown {
  id: string
  project_id: string
  content_idea_id: string
  script_artifact_id: string
  status: "ready"
  shot_count: number
  protected: boolean
  shots: ScriptShot[]
  created_at: string
  updated_at: string
}

export interface AssetShotLink {
  shot_id: string
  breakdown_id: string
  script_artifact_id: string
  shot_key: string
  sequence_no: number
  project_id: string
  content_idea_id: string
}

export interface ShotWriteInput {
  narration: string
  visual_description: string
  scene_description: string
  duration_seconds: number
  shot_type?: string | null
  image_prompt: string
  material_name?: string | null
}

export function getShotBreakdown(scriptId: string) {
  return apiGet<ShotBreakdown>(`/api/v1/artifact-versions/${scriptId}/shot-breakdown`)
}

export function createShotBreakdown(scriptId: string, input: { regenerate?: boolean; confirm_replace?: boolean } = {}) {
  return apiSend<ShotBreakdown>(`/api/v1/artifact-versions/${scriptId}/shot-breakdown`, "POST", input)
}

export function addShot(breakdownId: string, input: ShotWriteInput) {
  return apiSend<ShotBreakdown>(`/api/v1/shot-breakdowns/${breakdownId}/shots`, "POST", input)
}

export function updateShot(shotId: string, input: Partial<ShotWriteInput>) {
  return apiSend<ScriptShot>(`/api/v1/shots/${shotId}`, "PATCH", input)
}

export function reorderShots(breakdownId: string, shotIds: string[]) {
  return apiSend<ShotBreakdown>(`/api/v1/shot-breakdowns/${breakdownId}/reorder`, "POST", { shot_ids: shotIds })
}

export function deleteShot(shotId: string) {
  return apiSend<ShotBreakdown>(`/api/v1/shots/${shotId}`, "DELETE")
}

export function linkShotAsset(shotId: string, assetId: string) {
  return apiSend<ScriptShot>(`/api/v1/shots/${shotId}/assets`, "POST", { asset_id: assetId })
}

export function unlinkShotAsset(shotId: string, assetId: string) {
  return apiSend<ScriptShot>(`/api/v1/shots/${shotId}/assets/${assetId}`, "DELETE")
}

export function listAssetShots(assetId: string) {
  return apiGet<AssetShotLink[]>(`/api/v1/assets/${assetId}/shots`)
}

export type ImageGenerationStatus = "queued" | "running" | "succeeded" | "failed"

export interface ImageGenerationTask {
  id: string
  shot_id: string
  project_id: string
  content_idea_id: string
  status: ImageGenerationStatus
  prompt: string
  provider: string
  model: string
  image_count: number
  asset_id: string | null
  error_code: string | null
  error_message: string | null
  retry_count: number
  provider_call_count: number
  can_retry: boolean
  retry_requires_confirmation: boolean
  started_at: string | null
  finished_at: string | null
  created_at: string
  updated_at: string
}

export function getShotImageGeneration(shotId: string) {
  return apiGet<ImageGenerationTask>(`/api/v1/shots/${shotId}/image-generations`)
}

export function startShotImageGeneration(shotId: string, input: { confirm_regenerate?: boolean } = {}) {
  return apiSend<ImageGenerationTask>(`/api/v1/shots/${shotId}/image-generations`, "POST", input)
}

export function retryImageGeneration(taskId: string, input: { confirm_unknown_result?: boolean } = {}) {
  return apiSend<ImageGenerationTask>(`/api/v1/image-generations/${taskId}/retry`, "POST", input)
}
