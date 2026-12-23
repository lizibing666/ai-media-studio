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

const blockedReadiness = {
  content_idea_id: "idea-1",
  project_id: "project-1",
  script_artifact_id: "script-1",
  breakdown_id: "break-1",
  can_create: true,
  status: "blocked",
  blockers: ["shot_images_incomplete"],
  shot_count: 1,
  required_shot_count: 1,
  accepted_shot_count: 0,
  shots: [
    {
      id: "shot-1",
      sequence_no: 1,
      shot_key: "shot-01",
      narration: "雾还没有散。",
      duration_seconds: 4,
      required: true,
      requirement_status: "missing",
      accepted_asset_id: null,
    },
  ],
}

const blockedJob = {
  id: "job-1",
  workspace_id: "ws-1",
  project_id: "project-1",
  content_idea_id: "idea-1",
  video_task_id: "task-1",
  script_artifact_id: "script-1",
  breakdown_id: "break-1",
  title: "验收选题 成片任务",
  status: "blocked",
  shot_count: 1,
  required_shot_count: 1,
  accepted_shot_count: 0,
  shots: blockedReadiness.shots,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
}

let mounted: VueWrapper | null = null

async function open(path = "/productions") {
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

describe("video production jobs", () => {
  it("shows readiness blockers and does not claim a finished film", async () => {
    stub((url) => {
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/video-productions")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("视频生产")
    expect(wrapper.text()).toContain("任务就绪不等于成片成功")
    expect(wrapper.text()).toContain("仍有镜头缺少已通过图片")
    expect(wrapper.text()).toContain("雾还没有散。")
    expect(wrapper.text()).not.toContain("成片已完成")
  })

  it("creates a blocked production job from the current idea", async () => {
    let jobs: unknown[] = []
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/content-ideas/idea-1/video-productions") && method === "POST") {
        jobs = [blockedJob]
        return json(blockedJob)
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/projects/project-1/video-productions")) {
        return json({ items: jobs, total: jobs.length, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    const button = wrapper.findAll("button").find((item) => item.text() === "建立生产任务")
    expect(button).toBeTruthy()
    await button!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("生产任务已建立")
    expect(wrapper.text()).toContain("验收选题 成片任务")
    expect(wrapper.text()).toContain("阻塞")
  })
})
