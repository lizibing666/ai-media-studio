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
  result: { body: string | null; title: string; version: number } | null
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

export interface ExecutionView {
  instance_id: string
  instance_status: WorkspaceInstanceItem["status"]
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

export function listWorkflowInstances(): Promise<WorkspaceInstanceList> {
  return apiGet("/api/v1/workflow-instances?page=1&page_size=100")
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
  return apiSend(`/api/v1/workflow-step-runs/${runId}/start`, "POST", {})
}

export function succeedStep(runId: string, body: string) {
  const artifact = body.trim()
    ? {
        artifact_type: "script",
        artifact_key: "step-result",
        title: "节点结果",
        content_format: "plain_text",
        body: body.trim(),
      }
    : null
  return apiSend(`/api/v1/workflow-step-runs/${runId}/succeed`, "POST", { artifact })
}

export function failStep(runId: string, message: string) {
  return apiSend(`/api/v1/workflow-step-runs/${runId}/fail`, "POST", {
    error_code: "manual_fail",
    error_message: message,
  })
}

export function retryStep(runId: string, idempotencyKey: string) {
  return apiSend(`/api/v1/workflow-step-runs/${runId}/retry`, "POST", {
    idempotency_key: idempotencyKey,
  })
}
