import { apiFileUrl, apiGet, apiSend } from "./client"

export interface Employee { name: string; role: string; floor: number; stage: string; status: string; queue: number }
export interface PipelineNode { key: string; label: string; count: number }
export interface PlatformTotals {
  platform: string; views: number; likes: number; comments: number
  shares: number; followers_gained: number; records: number
  latest_date: string | null; data_source: string
}
export interface RunCost {
  ai_input_tokens: number; ai_output_tokens: number; image_count: number
  tts_chars: number; ai_cny: number; image_cny: number; tts_cny: number
  total_cny: number; estimated: boolean
}
export interface PipelineRun {
  id: string; title: string; status: string; stage: string; progress: number
  detail: string; error: string | null; job_id: string | null; cost: RunCost
}
export interface OpsOverview {
  counts: Record<string, number>
  month_cost_cny?: number
  pipeline_runs?: PipelineRun[]
  employees: Employee[]
  pipeline: PipelineNode[]
  platforms: PlatformTotals[]
  note: string
}
export interface TrendCandidate {
  id: string; source: string; title: string; url: string | null
  heat: number; matched_keywords: string; score: number; status: string
}
export interface PlatformMetric {
  id: string; platform: string; metric_date: string; content_title: string
  views: number; likes: number; comments: number; shares: number
  followers_gained: number; source: string
}
export interface PublishPackage {
  id: string; video_production_job_id: string; platform: string; title: string
  caption: string; topics: string; cover_text: string; ai_declaration: string
  byte_size: number; published_at: string | null; created_at: string
}

export const getOpsOverview = () => apiGet<OpsOverview>("/api/v1/ops/overview")
export const fetchTrends = (source: string) =>
  apiSend<{ created: number; updated: number; skipped: number; total: number }>(
    "/api/v1/ops/trends/fetch", "POST", { source })
export const listTrends = (status = "pending") =>
  apiGet<TrendCandidate[]>(`/api/v1/ops/trends?status=${status}`)
export const approveTrend = (id: string) =>
  apiSend<TrendCandidate>(`/api/v1/ops/trends/${id}/approve`, "POST")
export const rejectTrend = (id: string) =>
  apiSend<TrendCandidate>(`/api/v1/ops/trends/${id}/reject`, "POST")
export const createMetric = (body: Record<string, unknown>) =>
  apiSend<PlatformMetric>("/api/v1/ops/metrics", "POST", body)
export const importMetrics = (csv_text: string) =>
  apiSend<{ imported: number; skipped: number }>("/api/v1/ops/metrics/import", "POST", { csv_text })
export const listMetrics = () => apiGet<PlatformMetric[]>("/api/v1/ops/metrics")
export const listPackages = () => apiGet<PublishPackage[]>("/api/v1/ops/publish-packages")
export const createPackage = (jobId: string, body: Record<string, unknown> = {}) =>
  apiSend<PublishPackage>(`/api/v1/ops/video-productions/${jobId}/publish-package`, "POST", body)
export const packageDownloadUrl = (id: string) =>
  apiFileUrl(`/api/v1/ops/publish-packages/${id}/download`)

export interface PendingTopic { kind: "trend" | "idea"; id: string; title: string; detail: string; score: number | null }
export interface PendingPublish { kind: "package" | "job"; id: string; job_id: string; title: string; platform: string; has_package: boolean; byte_size: number; cost?: RunCost | null }
export interface PendingForOwner { topics: PendingTopic[]; publish: PendingPublish[]; runs?: PipelineRun[]; failures?: PipelineRun[] }
export const retryPipelineRun = (id: string) =>
  apiSend(`/api/v1/ops/pipeline-runs/${id}/retry`, "POST")
export const getPending = () => apiGet<PendingForOwner>("/api/v1/ops/pending")
export const approveIdea = (id: string) => apiSend(`/api/v1/ops/ideas/${id}/approve`, "POST")
export const rejectIdea = (id: string) => apiSend(`/api/v1/ops/ideas/${id}/reject`, "POST")
export const markPublished = (id: string) =>
  apiSend<PublishPackage>(`/api/v1/ops/publish-packages/${id}/mark-published`, "POST")
