import { apiFileUrl, apiGet, apiSend, apiUpload } from "./client"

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
  content_idea_id: string | null
  shot_key: string | null
  mime_type: string | null
  preview_available: boolean
  review_status: "draft" | "submitted" | "accepted" | "rejected" | null
  review_artifact_id: string | null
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

export function getProject(projectId: string) {
  return apiGet<Project>(`/api/v1/projects/${projectId}`)
}

function takeProjectPage(
  page: Page<Project>,
  pageNumber: number,
  expectedTotal: number,
  seen: Set<string>,
  items: Project[],
) {
  if (page.page !== pageNumber) {
    throw new Error("项目分页页码不一致，无法确认成片统计完整性。")
  }
  if ((page.total ?? 0) !== expectedTotal) {
    throw new Error("项目总数在分页过程中发生变化，无法确认成片统计完整性。")
  }
  for (const item of page.items) {
    if (seen.has(item.id)) {
      throw new Error("项目分页出现重复项目，无法确认成片统计完整性。")
    }
    seen.add(item.id)
    items.push(item)
  }
}

export async function listAllProjects(status?: string): Promise<Project[]> {
  const pageSize = 100
  const first = await listProjects(1, pageSize, status)
  const expectedTotal = first.total ?? first.items.length
  const size = first.page_size || pageSize
  const seen = new Set<string>()
  const items: Project[] = []
  takeProjectPage(first, 1, expectedTotal, seen, items)
  const pages = Math.max(1, Math.ceil(expectedTotal / size))
  for (let page = 2; page <= pages; page += 1) {
    const next = await listProjects(page, pageSize, status)
    takeProjectPage(next, page, expectedTotal, seen, items)
  }
  if (items.length !== expectedTotal || seen.size !== expectedTotal) {
    throw new Error("项目列表不完整，没有得到全部未归档项目。")
  }
  return items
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

export interface AiStatus {
  configured: boolean
  provider: string
  model: string
}

export interface GeneratedScript {
  id: string
  content_idea_id: string
  version: number
  artifact_type: string
  artifact_key: string
  title: string
  body: string | null
  status: "draft" | "submitted" | "accepted" | "rejected"
}

export function readAiStatus() {
  return apiGet<AiStatus>("/api/v1/ai/status")
}

export function generateScript(ideaId: string, instruction?: string) {
  return apiSend<GeneratedScript>(`/api/v1/content-ideas/${ideaId}/scripts/generate`, "POST", {
    ...(instruction?.trim() ? { instruction: instruction.trim() } : {}),
  })
}

export function listAssets(
  projectId: string,
  page = 1,
  pageSize = 20,
  kind?: string,
  status?: string,
  contentIdeaId?: string,
) {
  return apiGet<Page<AssetRecord>>(
    `/api/v1/projects/${projectId}/assets${query({
      page,
      page_size: pageSize,
      kind,
      status,
      content_idea_id: contentIdeaId,
    })}`,
  )
}

export function assetFileUrl(assetId: string, stamp?: string) {
  const suffix = stamp ? `?t=${encodeURIComponent(stamp)}` : ""
  return apiFileUrl(`/api/v1/assets/${assetId}/file${suffix}`)
}

export function uploadAsset(
  projectId: string,
  input: {
    file: File
    logical_name: string
    kind: string
    content_idea_id?: string
    shot_key?: string
  },
) {
  const body = new FormData()
  body.set("file", input.file)
  body.set("logical_name", input.logical_name)
  body.set("kind", input.kind)
  if (input.content_idea_id) body.set("content_idea_id", input.content_idea_id)
  if (input.shot_key?.trim()) body.set("shot_key", input.shot_key.trim())
  return apiUpload<AssetRecord>(`/api/v1/projects/${projectId}/assets/upload`, body)
}

export function linkAssetIdea(assetId: string, contentIdeaId: string, shotKey?: string) {
  return apiSend<AssetRecord>(`/api/v1/assets/${assetId}/idea`, "POST", {
    content_idea_id: contentIdeaId,
    shot_key: shotKey?.trim() || null,
  })
}

export function submitAssetReview(assetId: string) {
  return apiSend<AssetRecord>(`/api/v1/assets/${assetId}/submit-review`, "POST", {})
}

export function readImageStatus() {
  return apiGet<{ configured: boolean; provider: string; model: string }>("/api/v1/ai/image-status")
}

export function readVoiceStatus() {
  return apiGet<{ configured: boolean; provider: string; model: string; speaker: string }>("/api/v1/ai/voice-status")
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
