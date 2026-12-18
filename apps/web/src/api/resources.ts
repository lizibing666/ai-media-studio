import { apiGet, apiSend } from "./client"

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface Project {
  id: string
  workspace_id: string
  slug: string
  title: string
  summary: string | null
  status: "draft" | "active" | "archived"
  created_at: string
  updated_at: string
}

export interface ContentIdea {
  id: string
  workspace_id: string
  project_id: string
  title: string
  brief: string | null
  status: "draft" | "active" | "archived"
  created_at: string
  updated_at: string
}

export interface AssetRecord {
  id: string
  workspace_id: string
  project_id: string
  video_task_id: string | null
  kind: string
  logical_name: string
  version: number
  storage_path: string
  byte_size: number
  format: string
  origin: string
  status: string
  checksum_sha256: string | null
  duration_ms: number | null
  created_at: string
  updated_at: string
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ""
}

export function listProjects(page = 1, pageSize = 100, status?: string) {
  return apiGet<Page<Project>>(`/api/v1/projects${query({ page, page_size: pageSize, status })}`)
}

export function createProject(input: { slug: string; title: string; summary?: string }) {
  return apiSend<Project>("/api/v1/projects", "POST", {
    slug: input.slug,
    title: input.title,
    status: "active",
    ...(input.summary ? { summary: input.summary } : {}),
  })
}

export function archiveProject(projectId: string) {
  return apiSend<Project>(`/api/v1/projects/${projectId}/archive`, "POST", {})
}

export function listIdeas(projectId: string, page = 1, pageSize = 20, status?: string) {
  return apiGet<Page<ContentIdea>>(
    `/api/v1/projects/${projectId}/content-ideas${query({ page, page_size: pageSize, status })}`,
  )
}

export function getIdea(ideaId: string) {
  return apiGet<ContentIdea>(`/api/v1/content-ideas/${ideaId}`)
}

export function createIdea(projectId: string, input: { title: string; brief?: string; status: "draft" | "active" }) {
  return apiSend<ContentIdea>(`/api/v1/projects/${projectId}/content-ideas`, "POST", {
    title: input.title,
    status: input.status,
    ...(input.brief ? { brief: input.brief } : {}),
  })
}

export function updateIdea(ideaId: string, input: { title: string; brief: string }) {
  return apiSend<ContentIdea>(`/api/v1/content-ideas/${ideaId}`, "PATCH", {
    title: input.title,
    brief: input.brief,
  })
}

export function archiveIdea(ideaId: string) {
  return apiSend<ContentIdea>(`/api/v1/content-ideas/${ideaId}/archive`, "POST", {})
}

export function listAssets(projectId: string, page = 1, pageSize = 20, kind?: string, status?: string) {
  return apiGet<Page<AssetRecord>>(
    `/api/v1/projects/${projectId}/assets${query({ page, page_size: pageSize, kind, status })}`,
  )
}

export function createAsset(
  projectId: string,
  input: { kind: string; logical_name: string; storage_path: string; byte_size: number; format: string },
) {
  return apiSend<AssetRecord>(`/api/v1/projects/${projectId}/assets`, "POST", input)
}

export function archiveAsset(assetId: string) {
  return apiSend<AssetRecord>(`/api/v1/assets/${assetId}/archive`, "POST", {})
}

export function readHealth() {
  return apiGet<{ status: "ok"; service: string }>("/api/v1/health")
}
