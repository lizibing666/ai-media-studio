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
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = (init?.method || "GET").toUpperCase()
      const response = await handler(url, init)
      if (method === "GET" && (url.includes("/subtitles") || url.includes("/compose")) && response.ok) {
        try {
          const body = (await response.clone().json()) as { id?: unknown }
          if (!body || typeof body !== "object" || typeof body.id !== "string") {
            return json({ detail: { code: "not_found", message: "missing" } }, 404)
          }
        } catch {
          return json({ detail: { code: "not_found", message: "missing" } }, 404)
        }
      }
      return response
    }),
  )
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
    expect(wrapper.text()).toContain("任务就绪或配音完成都不等于成片成功")
    expect(wrapper.text()).toContain("真实 TTS 供应商尚未验收")
    expect(wrapper.text()).toContain("本地桩成功不代表真实云端配音成功")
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
      if (url.includes("/video-productions/job-1/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: false,
          shot_count: 1,
          ready_count: 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "missing",
              asset_id: null,
              task_id: null,
              error_code: null,
              error_message: null,
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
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
    expect(wrapper.text()).toContain("配音尚未配置")
    expect(wrapper.text()).toContain("未配音")
  })

  it("applies the idea query once and keeps a later idea selection", async () => {
    const ideaTwo = { ...idea, id: "idea-2", title: "第二个选题" }
    stub((url) => {
      if (url.includes("/content-ideas/idea-2/video-production-readiness")) {
        return json({ ...blockedReadiness, content_idea_id: "idea-2" })
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/voiceovers")) {
        return json({ job_id: "job-1", configured: false, shot_count: 0, ready_count: 0, shots: [] })
      }
      if (url.includes("/video-productions")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/content-ideas")) return json({ items: [idea, ideaTwo], total: 2, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open("/productions?idea=idea-2")
    const ideaSelect = wrapper.findAll("label").find((item) => item.text().includes("选题"))!.find("select")
    expect((ideaSelect.element as HTMLSelectElement).value).toBe("idea-2")
    await ideaSelect.setValue("idea-1")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(
      (wrapper.findAll("label").find((item) => item.text().includes("选题"))!.find("select").element as HTMLSelectElement)
        .value,
    ).toBe("idea-1")
  })

  it("clears the previous action notice after switching idea or project", async () => {
    const ideaTwo = { ...idea, id: "idea-2", title: "第二个选题" }
    const projectTwo = { ...project, id: "project-2", slug: "notes-2", title: "第二个项目" }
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
      if (url.includes("/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: false,
          shot_count: 1,
          ready_count: 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "missing",
              asset_id: null,
              task_id: null,
              error_code: null,
              error_message: null,
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (url.includes("/video-productions")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [{ ...ideaTwo, project_id: "project-2" }], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea, ideaTwo], total: 2, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project, projectTwo], total: 2, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    const button = wrapper.findAll("button").find((item) => item.text() === "建立生产任务")
    await button!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("生产任务已建立")
    await wrapper.findAll("label").find((item) => item.text().includes("选题"))!.find("select").setValue("idea-2")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).not.toContain("生产任务已建立")
    await wrapper.findAll("button").find((item) => item.text() === "建立生产任务")!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    await wrapper.findAll("label").find((item) => item.text().includes("项目"))!.find("select").setValue("project-2")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).not.toContain("生产任务已建立")
  })

  it("does not restore an old action notice after switching idea mid-request", async () => {
    const ideaTwo = { ...idea, id: "idea-2", title: "第二个选题" }
    let release: (() => void) | undefined
    const pending = new Promise<void>((resolve) => {
      release = resolve
    })
    stub(async (url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/content-ideas/idea-1/video-productions") && method === "POST") {
        await pending
        return json(blockedJob)
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/voiceovers")) {
        return json({ job_id: "job-1", configured: false, shot_count: 0, ready_count: 0, shots: [] })
      }
      if (url.includes("/video-productions")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/content-ideas")) return json({ items: [idea, ideaTwo], total: 2, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    await wrapper.findAll("button").find((item) => item.text() === "建立生产任务")!.trigger("click")
    await flushPromises()
    await wrapper.findAll("label").find((item) => item.text().includes("选题"))!.find("select").setValue("idea-2")
    await flushPromises()
    release?.()
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(wrapper.text()).not.toContain("生产任务已建立")
    expect(
      (wrapper.findAll("label").find((item) => item.text().includes("选题"))!.find("select").element as HTMLSelectElement)
        .value,
    ).toBe("idea-2")
  })

  it("does not retry an unknown voiceover until the confirm dialog is accepted", async () => {
    const retryCalls: Array<{ url: string; body: string }> = []
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/voice-generations/task-1/retry") && method === "POST") {
        retryCalls.push({ url, body: String(init?.body || "") })
        return json({
          id: "task-1",
          shot_id: "shot-1",
          status: "succeeded",
          asset_id: "asset-1",
          error_code: null,
          error_message: null,
          can_retry: false,
          retry_requires_confirmation: false,
        })
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/projects/project-1/video-productions")) {
        return json({ items: [blockedJob], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/video-productions/job-1/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: true,
          shot_count: 1,
          ready_count: 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "failed",
              asset_id: null,
              task_id: "task-1",
              error_code: "voice_provider_result_unknown",
              error_message: "供应商结果不明确，未确认前不会再次调用。",
              can_retry: true,
              retry_requires_confirmation: true,
            },
          ],
        })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    const retry = wrapper.findAll("button").find((item) => item.text() === "确认后重试")
    expect(retry).toBeTruthy()
    await retry!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("再次请求可能产生供应商费用")
    expect(retryCalls).toEqual([])
    await wrapper.findAll("button").find((item) => item.text() === "取消")!.trigger("click")
    await flushPromises()
    expect(retryCalls).toEqual([])
    await wrapper.findAll("button").find((item) => item.text() === "确认后重试")!.trigger("click")
    await flushPromises()
    await wrapper.findAll("button").find((item) => item.text() === "确认重试")!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(retryCalls).toHaveLength(1)
    expect(retryCalls[0].body).toContain("\"confirm_unknown_result\":true")
  })

  it("disables voiceover retry after the production job is cancelled", async () => {
    const retryCalls: string[] = []
    const cancelledJob = { ...blockedJob, status: "cancelled" }
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/voice-generations/task-1/retry") && method === "POST") {
        retryCalls.push(url)
        return json({ id: "task-1", status: "succeeded" })
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/projects/project-1/video-productions")) {
        return json({ items: [cancelledJob], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/video-productions/job-1/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: true,
          shot_count: 1,
          ready_count: 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "failed",
              asset_id: null,
              task_id: "task-1",
              error_code: "voice_provider_error",
              error_message: "语音合成供应商请求失败。",
              can_retry: true,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("已取消的生产任务不能继续生成或重试配音")
    expect(wrapper.text()).toContain("也不能合成成片")
    const assemble = wrapper.findAll("button").find((item) => item.text() === "生成字幕并合成成片")
    expect(assemble).toBeTruthy()
    expect((assemble!.element as HTMLButtonElement).disabled).toBe(true)
    const retry = wrapper.findAll("button").find((item) => item.text() === "重试配音")
    expect(retry).toBeTruthy()
    expect((retry!.element as HTMLButtonElement).disabled).toBe(true)
    await retry!.trigger("click")
    await flushPromises()
    expect(retryCalls).toEqual([])
  })

  it("shows the new production job voiceover state after a cancelled job", async () => {
    const newJob = { ...blockedJob, id: "job-2", title: "验收选题 新成片任务" }
    let generated = false
    const generateCalls: string[] = []
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/video-productions/job-2/voiceovers") && method === "POST") {
        generateCalls.push(url)
        generated = true
        return json({
          job_id: "job-2",
          configured: true,
          shot_count: 1,
          ready_count: 1,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "succeeded",
              asset_id: "asset-2",
              task_id: "task-2",
              error_code: null,
              error_message: null,
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (url.includes("/video-production-readiness")) return json(blockedReadiness)
      if (url.includes("/projects/project-1/video-productions")) {
        return json({ items: [newJob], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/video-productions/job-2/voiceovers")) {
        return json({
          job_id: "job-2",
          configured: true,
          shot_count: 1,
          ready_count: generated ? 1 : 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: generated ? "succeeded" : "missing",
              asset_id: generated ? "asset-2" : null,
              task_id: generated ? "task-2" : null,
              error_code: null,
              error_message: generated ? null : null,
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (url.includes("/video-productions/job-1/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: true,
          shot_count: 1,
          ready_count: 0,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "failed",
              asset_id: null,
              task_id: "task-1",
              error_code: "voice_generation_failed",
              error_message: "生产任务已取消，未调用供应商。",
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("验收选题 新成片任务")
    expect(wrapper.text()).toContain("未配音")
    expect(wrapper.text()).not.toContain("已取消的任务不能继续制作")
    expect(wrapper.text()).not.toContain("生产任务已取消，未调用供应商")
    expect(wrapper.text()).not.toContain("已取消的生产任务不能继续生成或重试配音")
    const generate = wrapper.findAll("button").find((item) => item.text() === "生成配音")
    expect(generate).toBeTruthy()
    expect((generate!.element as HTMLButtonElement).disabled).toBe(false)
    await generate!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(generateCalls).toHaveLength(1)
    expect(wrapper.text()).toContain("已配音")
    expect(wrapper.text()).not.toContain("已取消的任务不能继续制作")
    expect(wrapper.text()).not.toContain("生产任务已取消，未调用供应商")
  })

  it("assembles a local film and does not treat ready as finished", async () => {
    const readyJob = { ...blockedJob, status: "ready", accepted_shot_count: 1 }
    const readyReadiness = { ...blockedReadiness, status: "ready", can_create: false, accepted_shot_count: 1 }
    let assembled = false
    const assembleCalls: string[] = []
    stub((url, init) => {
      const method = init?.method || "GET"
      if (url.includes("/video-productions/job-1/assemble") && method === "POST") {
        assembleCalls.push(url)
        assembled = true
        return json({
          production_job_id: "job-1",
          subtitles: {
            id: "sub-1",
            production_job_id: "job-1",
            status: "ready",
            language: "zh-CN",
            cue_count: 1,
            asset_id: "srt-1",
            body: "1\n00:00:00,000 --> 00:00:01,000\n雾还没有散。\n",
          },
          compose: {
            id: "compose-1",
            production_job_id: "job-1",
            status: "succeeded",
            visual_style: "documentary_motion",
            qc_status: "passed",
            qc_report: "{\"passed\":true}",
            subtitle_track_id: "sub-1",
            output_asset_id: "film-1",
            duration_ms: 1000,
            error_code: null,
            error_message: null,
          },
        })
      }
      if (url.includes("/video-production-readiness")) return json(readyReadiness)
      if (url.includes("/projects/project-1/video-productions")) {
        return json({ items: [readyJob], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/video-productions/job-1/voiceovers")) {
        return json({
          job_id: "job-1",
          configured: true,
          shot_count: 1,
          ready_count: 1,
          shots: [
            {
              shot_id: "shot-1",
              sequence_no: 1,
              shot_key: "shot-01",
              narration: "雾还没有散。",
              status: "succeeded",
              asset_id: "audio-1",
              task_id: "task-1",
              error_code: null,
              error_message: null,
              can_retry: false,
              retry_requires_confirmation: false,
            },
          ],
        })
      }
      if (assembled && url.includes("/video-productions/job-1/subtitles")) {
        return json({
          id: "sub-1",
          production_job_id: "job-1",
          status: "ready",
          language: "zh-CN",
          cue_count: 1,
          asset_id: "srt-1",
          body: "1",
        })
      }
      if (assembled && url.includes("/video-productions/job-1/compose")) {
        return json({
          id: "compose-1",
          production_job_id: "job-1",
          status: "succeeded",
          visual_style: "documentary_motion",
          qc_status: "passed",
          qc_report: "{\"passed\":true}",
          subtitle_track_id: "sub-1",
          output_asset_id: "film-1",
          duration_ms: 1000,
          error_code: null,
          error_message: null,
        })
      }
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 100 })
      if (url.includes("/projects")) return json({ items: [project], total: 1, page: 1, page_size: 100 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await open()
    expect(wrapper.text()).toContain("任务就绪或配音完成都不等于成片成功")
    expect(wrapper.text()).not.toContain("成片文件已导出")
    const assemble = wrapper.findAll("button").find((item) => item.text() === "生成字幕并合成成片")
    expect(assemble).toBeTruthy()
    expect((assemble!.element as HTMLButtonElement).disabled).toBe(false)
    await assemble!.trigger("click")
    await flushPromises()
    for (let i = 0; i < 16; i += 1) await flushPromises()
    expect(assembleCalls).toHaveLength(1)
    expect(wrapper.text()).toContain("已生成字幕 1 条")
    expect(wrapper.text()).toContain("质量检查 passed")
    expect(wrapper.text()).toContain("本地质量检查通过不等于产品验收")
    expect(wrapper.text()).toContain("成片文件已导出")
    expect(wrapper.find("video").attributes("src")).toContain("/api/v1/assets/film-1/file")
  })
})
