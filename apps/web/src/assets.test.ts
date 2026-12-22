import { flushPromises, mount } from "@vue/test-utils"
import { afterEach, describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"
import { resetProjectSelection } from "./state/projects"

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  })
}

const project = {
  id: "project-1",
  workspace_id: "ws-1",
  slug: "notes",
  title: "真实项目",
  summary: null,
  status: "active",
  created_at: "2026-12-18T00:00:00Z",
  updated_at: "2026-12-18T00:00:00Z",
}

const idea = {
  id: "idea-1",
  workspace_id: "ws-1",
  project_id: "project-1",
  title: "验收选题",
  brief: null,
  status: "active",
  created_at: "2026-12-18T00:00:00Z",
  updated_at: "2026-12-18T00:00:00Z",
}

function asset() {
  return {
    id: "asset-1",
    workspace_id: "ws-1",
    project_id: "project-1",
    video_task_id: null,
    kind: "material",
    logical_name: "镜头图",
    version: 1,
    storage_path: "assets/ws-1/project-1/asset-1.png",
    byte_size: 68,
    format: "png",
    origin: "upload",
    status: "active",
    checksum_sha256: null,
    duration_ms: null,
    content_idea_id: "idea-1",
    shot_key: "shot-01",
    mime_type: "image/png",
    preview_available: true,
    review_status: null,
    review_artifact_id: null,
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:00:00Z",
  }
}

async function openAssets() {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push("/assets")
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  for (let i = 0; i < 12; i += 1) await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.unstubAllGlobals()
  resetProjectSelection()
})

describe("asset library", () => {
  it("shows a real thumbnail and upload form", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/ai/image-status")) {
        return json({ configured: false, provider: "placeholder", model: "replace-with-model-name" })
      }
      if (url.includes("/content-ideas")) {
        return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/assets/asset-1/shots")) {
        return json([])
      }
      if (url.includes("/projects/project-1/assets")) {
        return json({ items: [asset()], total: 1, page: 1, page_size: 20 })
      }
      if (url.includes("/projects")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await openAssets()
    expect(wrapper.text()).toContain("上传图片素材")
    expect(wrapper.text()).toContain("镜头图")
    expect(wrapper.text()).toContain("shot-01")
    const thumb = wrapper.get("img.asset-thumb")
    expect(thumb.attributes("src")).toContain("/api/v1/assets/asset-1/file")
    expect(wrapper.text()).not.toContain("不会上传文件")
  })
})
