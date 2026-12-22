import { flushPromises, mount, type VueWrapper } from "@vue/test-utils"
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

const script = {
  id: "script-1",
  project_id: "project-1",
  content_idea_id: "idea-1",
  version: 1,
  artifact_type: "script",
  artifact_key: "generated-script",
  title: "验收脚本",
  content_format: "markdown",
  body: "开场：雾还没有散。",
  status: "accepted",
  created_at: "2026-12-22T00:00:00Z",
  updated_at: "2026-12-22T00:00:00Z",
}

function shot(overrides: Record<string, unknown> = {}) {
  return {
    id: "shot-1",
    breakdown_id: "break-1",
    project_id: "project-1",
    content_idea_id: "idea-1",
    sequence_no: 1,
    shot_key: "shot-01",
    narration: "雾还没有散。",
    visual_description: "清晨码头全景",
    scene_description: "安静的码头",
    duration_seconds: 4,
    shot_type: "全景",
    image_prompt: "清晨码头，薄雾，写实",
    origin: "ai",
    human_edited: false,
    requirement: {
      id: "req-1",
      name: "码头全景图",
      visual_description: "清晨码头全景",
      image_prompt: "清晨码头，薄雾，写实",
      material_type: "image",
      required: true,
      status: "missing",
      linked_assets: [],
    },
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:00:00Z",
    ...overrides,
  }
}

function breakdown(current = shot()) {
  return {
    id: "break-1",
    project_id: "project-1",
    content_idea_id: "idea-1",
    script_artifact_id: "script-1",
    status: "ready",
    shot_count: 1,
    protected: false,
    shots: [current],
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:00:00Z",
  }
}

const asset = {
  id: "asset-1",
  workspace_id: "ws-1",
  project_id: "project-1",
  video_task_id: null,
  kind: "material",
  logical_name: "码头图",
  version: 1,
  storage_path: "assets/ws-1/project-1/asset-1.png",
  byte_size: 68,
  format: "png",
  origin: "upload",
  status: "active",
  checksum_sha256: null,
  duration_ms: null,
  content_idea_id: "idea-1",
  shot_key: null,
  mime_type: "image/png",
  preview_available: true,
  review_status: null,
  review_artifact_id: null,
  created_at: "2026-12-22T00:00:00Z",
  updated_at: "2026-12-22T00:00:00Z",
}

let mounted: VueWrapper | null = null

async function open(path = "/shots") {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  mounted = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  for (let i = 0; i < 24; i += 1) await flushPromises()
  return mounted
}

function stub(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => handler(String(input), init)))
}

afterEach(() => {
  mounted?.unmount()
  mounted = null
  vi.unstubAllGlobals()
  resetProjectSelection()
})

describe("shot management", () => {
  it("shows an empty state when no accepted script exists", async () => {
    stub((url) => {
      if (url.includes("/content-ideas/idea-1/artifact-versions")) {
        return json({ items: [{ ...script, status: "draft" }], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("镜头管理")
    expect(wrapper.text()).toContain("没有已通过脚本")
  })

  it("loads shots and saves an edited description", async () => {
    let current = breakdown()
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/shot-breakdown") && method === "GET") return json(current)
      if (url.includes("/shots/shot-1") && method === "PATCH") {
        current = breakdown(shot({ visual_description: "人工改过的码头", human_edited: true }))
        return json(current.shots[0])
      }
      if (url.includes("/content-ideas/idea-1/artifact-versions")) {
        return json({ items: [script], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/assets")) {
        return json({ items: [asset], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/ai/image-status")) return json({ configured: false, provider: "placeholder", model: "" })
      if (url.includes("/image-generations")) {
        return json({ detail: { code: "image_generation_not_found", message: "missing" } }, 404)
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open("/shots?idea=idea-1&script=script-1")
    expect(wrapper.text()).toContain("清晨码头全景")
    expect(wrapper.text()).toContain("码头全景图")
    expect(wrapper.text()).toContain("待关联")
    expect(wrapper.text()).toContain("图片生成尚未配置")
    const generate = wrapper.findAll("button").find((item) => item.text() === "生成图片")
    expect(generate?.attributes("disabled")).toBeDefined()
    const area = wrapper.findAll("textarea").find((item) => (item.element as HTMLTextAreaElement).value === "清晨码头全景")
    expect(area).toBeTruthy()
    await area!.setValue("人工改过的码头")
    await wrapper.get("form.stack-form").trigger("submit")
    await flushPromises()
    for (let i = 0; i < 8; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("镜头已保存")
    expect(wrapper.text()).toContain("人工改过的码头")
  })

  it("links and unlinks an existing image", async () => {
    let current = breakdown()
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/shot-breakdown") && method === "GET") return json(current)
      if (url.endsWith("/shots/shot-1/assets") && method === "POST") {
        current = breakdown(
          shot({
            requirement: {
              ...shot().requirement,
              status: "linked",
              linked_assets: [
                {
                  id: "asset-1",
                  logical_name: "码头图",
                  preview_available: true,
                  review_status: null,
                  shot_key: "shot-01",
                },
              ],
            },
          }),
        )
        return json(current.shots[0])
      }
      if (url.includes("/shots/shot-1/assets/asset-1") && method === "DELETE") {
        current = breakdown()
        return json(current.shots[0])
      }
      if (url.includes("/content-ideas/idea-1/artifact-versions")) {
        return json({ items: [script], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/assets")) {
        return json({ items: [asset], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/ai/image-status")) return json({ configured: false, provider: "placeholder", model: "" })
      if (url.includes("/image-generations")) {
        return json({ detail: { code: "image_generation_not_found", message: "missing" } }, 404)
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open("/shots?idea=idea-1&script=script-1")
    const select = wrapper.findAll("select").find((item) => item.html().includes("码头图"))
    expect(select).toBeTruthy()
    await select!.setValue("asset-1")
    const linkButton = wrapper.findAll("button").find((item) => item.text() === "关联素材")
    await linkButton!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 8; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("素材已关联到当前镜头")
    expect(wrapper.text()).toContain("已关联")
    const unlink = wrapper.findAll("button").find((item) => item.text() === "解除关联")
    await unlink!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 8; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("已解除素材关联")
    expect(wrapper.text()).toContain("待关联")
  })

  it("retries after a load failure", async () => {
    let fail = true
    stub((url) => {
      if (url.includes("/projects") && fail) return json({ detail: { code: "boom", message: "读取失败" } }, 500)
      if (url.includes("/content-ideas/idea-1/artifact-versions")) {
        return json({ items: [script], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/shot-breakdown")) return json({ detail: { code: "shot_breakdown_not_found", message: "missing" } }, 404)
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects/project-1/assets")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/ai/image-status")) return json({ configured: false, provider: "placeholder", model: "" })
      if (url.includes("/image-generations")) {
        return json({ detail: { code: "image_generation_not_found", message: "missing" } }, 404)
      }
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("读取失败")
    fail = false
    const retry = wrapper.findAll("button").find((item) => item.text().includes("重新读取"))
    await retry!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("还没有镜头")
  })

  it("starts image generation and keeps manual linking", async () => {
    let current = breakdown()
    let generated = false
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/shot-breakdown") && method === "GET") return json(current)
      if (url.includes("/ai/image-status")) {
        return json({ configured: true, provider: "volcengine", model: "doubao-seedream-5-0-flash-260915" })
      }
      if (url.includes("/shots/shot-1/image-generations") && method === "GET") {
        if (!generated) return json({ detail: { code: "image_generation_not_found", message: "missing" } }, 404)
        return json({
          id: "task-1",
          shot_id: "shot-1",
          project_id: "project-1",
          content_idea_id: "idea-1",
          status: "succeeded",
          prompt: "清晨码头，薄雾，写实",
          provider: "volcengine",
          model: "doubao-seedream-5-0-flash-260915",
          image_count: 1,
          asset_id: "asset-1",
          error_code: null,
          error_message: null,
          retry_count: 0,
          provider_call_count: 1,
          can_retry: false,
          retry_requires_confirmation: false,
          started_at: "2026-12-22T00:00:00Z",
          finished_at: "2026-12-22T00:00:01Z",
          created_at: "2026-12-22T00:00:00Z",
          updated_at: "2026-12-22T00:00:01Z",
        })
      }
      if (url.includes("/shots/shot-1/image-generations") && method === "POST") {
        generated = true
        current = breakdown(
          shot({
            requirement: {
              ...shot().requirement,
              status: "linked",
              linked_assets: [
                {
                  id: "asset-1",
                  logical_name: "shot-01-ai",
                  preview_available: true,
                  review_status: null,
                  shot_key: "shot-01",
                },
              ],
            },
          }),
        )
        return json({
          id: "task-1",
          shot_id: "shot-1",
          status: "succeeded",
          asset_id: "asset-1",
          error_message: null,
          provider_call_count: 1,
          retry_count: 0,
          can_retry: false,
          retry_requires_confirmation: false,
        })
      }
      if (url.includes("/content-ideas/idea-1/artifact-versions")) {
        return json({ items: [script], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/assets")) {
        return json({ items: generated ? [{ ...asset, logical_name: "shot-01-ai", origin: "generate" }] : [asset], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open("/shots?idea=idea-1&script=script-1")
    expect(wrapper.text()).toContain("生成图片")
    expect(wrapper.text()).toContain("关联素材")
    const generate = wrapper.findAll("button").find((item) => item.text() === "生成图片")
    await generate!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 12; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("图片已生成并关联到当前镜头，尚未提交审核。")
    expect(wrapper.text()).toContain("已生成")
    expect(wrapper.text()).toContain("shot-01-ai")
  })
})
