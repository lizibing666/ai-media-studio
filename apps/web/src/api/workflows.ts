import { apiGet, apiSend } from "./client"

export interface WorkspaceInstanceItem {
  id: string
  status: "draft" | "running" | "succeeded" | "failed" | "cancelled"
  project_id: string
  project_title: string
  content_idea_id: string
  idea_title: string
  definition_id: string
  definition_title: string
  definition_slug: string
  definition_version: number
  created_at: string
  started_at: string | null
  finished_at: string | null
  updated_at: string
}

export interface WorkspaceInstanceList {
  items: WorkspaceInstanceItem[]
  total: number
  page: number
  page_size: number
}

export interface AttemptView {
  id: string
  attempt_number: number
  status: "pending" | "running" | "succeeded" | "failed" | "cancelled"
  trigger: "manual" | "retry" | "automated"
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  error_code: string | null
  error_message: string | null
  lease_required?: boolean
  lease_generation?: number
  lease_expires_at?: string | null
  heartbeat_at?: string | null
  deadline_at?: string | null
  result: { body: string | null; title: string; version: number } | null
}

export interface LeaseGrant {
  generation: number
  token: string
  expires_at: string
  deadline_at: string
  heartbeat_interval_seconds: number
}

export interface StepRunStart {
  id: string
  status: string
  lease: LeaseGrant | null
}

export interface StepExecution {
  id: string
  position: number
  step_key: string
  title: string
  role: string
  phase: "claim" | "start" | "finish" | "blocked" | "done" | "waiting" | "closed"
  latest_status: AttemptView["status"] | null
  attempts: AttemptView[]
}

export interface ArtifactVersion {
  id: string
  project_id?: string
  content_idea_id?: string
  version: number
  artifact_type: string
  artifact_key: string
  title: string
  content_format: string | null
  body: string | null
  asset_id?: string | null
  status: "draft" | "submitted" | "accepted" | "rejected"
  parent_version_id: string | null
  producing_step_run_id: string | null
  created_at?: string
  updated_at?: string
}

export interface ReviewQueueItem {
  id: string
  project_id: string
  project_title: string
  content_idea_id: string
  idea_title: string
  version: number
  artifact_type: string
  artifact_key: string
  title: string
  status: "submitted"
  created_at: string
  updated_at: string
}

export interface ReviewRecord {
  id: string
  artifact_version_id: string
  decision: "approve" | "request_changes"
  comment: string | null
  reviewer_kind: string
  reviewer_ref: string | null
  created_at: string
}

export interface ExecutionView {
  instance_id: string
  instance_status: WorkspaceInstanceItem["status"]
  project_id: string
  content_idea_id?: string
  project_title: string
  idea_title: string
  definition_title: string
  definition_slug: string
  definition_version: number
  progress_completed: number
  progress_total: number
  current_step_id: string | null
  steps: StepExecution[]
}

export function listWorkflowInstances(page = 1, pageSize = 100, status?: string): Promise<WorkspaceInstanceList> {
  const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
  if (status) params.set("status", status)
  return apiGet(`/api/v1/workflow-instances?${params}`)
}

export function getExecution(instanceId: string): Promise<ExecutionView> {
  return apiGet(`/api/v1/workflow-instances/${instanceId}/execution`)
}

export function claimStep(instanceId: string, idempotencyKey: string, stepId: string) {
  return apiSend(`/api/v1/workflow-instances/${instanceId}/step-runs`, "POST", {
    idempotency_key: idempotencyKey,
    workflow_step_id: stepId,
  })
}

export function startStep(runId: string) {
  return apiSend<StepRunStart>(`/api/v1/workflow-step-runs/${runId}/start`, "POST", {})
}

export function heartbeatStep(runId: string, lease: Pick<LeaseGrant, "generation" | "token">) {
  return apiSend(`/api/v1/workflow-step-runs/${runId}/heartbeat`, "POST", {
    generation: lease.generation,
    token: lease.token,
  })
}

export function succeedStep(runId: string, body: string, lease?: Pick<LeaseGrant, "generation" | "token"> | null) {
  const artifact = body.trim()
    ? {
        artifact_type: "script",
        artifact_key: "step-result",
        title: "节点结果",
        content_format: "plain_text",
        body: body.trim(),
      }
    : null
  return apiSend(`/api/v1/workflow-step-runs/${runId}/succeed`, "POST", {
    artifact,
    ...(lease ? { lease: { generation: lease.generation, token: lease.token } } : {}),
  })
}

export function failStep(runId: string, message: string, lease?: Pick<LeaseGrant, "generation" | "token"> | null) {
  return apiSend(`/api/v1/workflow-step-runs/${runId}/fail`, "POST", {
    error_code: "manual_fail",
    error_message: message,
    ...(lease ? { lease: { generation: lease.generation, token: lease.token } } : {}),
  })
}

export function retryStep(runId: string, idempotencyKey: string) {
  return apiSend(`/api/v1/workflow-step-runs/${runId}/retry`, "POST", {
    idempotency_key: idempotencyKey,
  })
}

export function cancelInstance(instanceId: string) {
  return apiSend(`/api/v1/workflow-instances/${instanceId}/cancel`, "POST", {})
}

export function recoverStep(runId: string, idempotencyKey: string) {
  return apiSend<StepRunStart>(`/api/v1/workflow-step-runs/${runId}/recover`, "POST", {
    idempotency_key: idempotencyKey,
    confirm_not_running: true,
  })
}

export function readReaperStatus() {
  return apiGet<{
    state: string
    alert: boolean
    last_success_at: string | null
    last_error: string | null
    last_reclaimed_count: number
  }>("/api/v1/workflow-reaper")
}

export function listReviewQueue(page = 1, pageSize = 20) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    status: "submitted",
  })
  return apiGet<{ items: ReviewQueueItem[]; total: number; page: number; page_size: number }>(
    `/api/v1/artifact-versions?${params}`,
  )
}

export function listArtifacts(ideaId: string, page = 1) {
  return apiGet<{ items: ArtifactVersion[]; total: number; page: number; page_size: number }>(
    `/api/v1/content-ideas/${ideaId}/artifact-versions?page=${page}&page_size=100`,
  )
}

export function getArtifact(artifactId: string) {
  return apiGet<ArtifactVersion>(`/api/v1/artifact-versions/${artifactId}`)
}

export async function listAllArtifacts(ideaId: string): Promise<ArtifactVersion[]> {
  const first = await listArtifacts(ideaId, 1)
  const pageSize = first.page_size || 100
  const total = first.total ?? first.items.length
  const pages = Math.ceil(total / pageSize)
  if (pages <= 1) return first.items
  const rest = await Promise.all(
    Array.from({ length: pages - 1 }, (_, index) => listArtifacts(ideaId, index + 2)),
  )
  return first.items.concat(...rest.map((page) => page.items))
}

export function submitArtifact(artifactId: string) {
  return apiSend<ArtifactVersion>(`/api/v1/artifact-versions/${artifactId}/submit`, "POST", {})
}

export function createArtifactVersion(
  ideaId: string,
  source: ArtifactVersion,
  body: string,
) {
  return apiSend<ArtifactVersion>(`/api/v1/content-ideas/${ideaId}/artifact-versions`, "POST", {
    artifact_type: source.artifact_type,
    artifact_key: source.artifact_key,
    title: source.title,
    content_format: source.content_format || "plain_text",
    body,
  })
}

export function listReviews(artifactId: string) {
  return apiGet<{ items: ReviewRecord[] }>(`/api/v1/artifact-versions/${artifactId}/reviews`)
}

export function reviewArtifact(
  artifactId: string,
  decision: "approve" | "request_changes",
  comment: string,
) {
  return apiSend<ReviewRecord>(`/api/v1/artifact-versions/${artifactId}/reviews`, "POST", {
    decision,
    comment: comment.trim() || null,
    apply: true,
    reviewer_role: "reviewer",
  })
}
