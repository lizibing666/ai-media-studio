import { flushPromises, mount } from "@vue/test-utils"
import { afterEach, describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"

const instanceId = "11111111-1111-1111-1111-111111111111"

function execution(phase: string, status: string | null, attempts: unknown[] = []) {
  return {
    instance_id: instanceId,
    instance_status: status === "succeeded" ? "succeeded" : status === "failed" ? "failed" : "running",
    project_id: "p",
    project_title: "真实项目",
    idea_title: "真实选题",
    definition_title: "真实模板",
    definition_slug: "flow",
    definition_version: 3,
    progress_completed: status === "succeeded" ? 1 : 0,
    progress_total: 1,
    current_step_id: phase === "done" ? null : "step-1",
    steps: [
      {
        id: "step-1",
        position: 1,
        step_key: "write",
        title: "写作",
        role: "writer",
        phase,
        latest_status: status,
        attempts,
      },
    ],
  }
}

function shellResponse(input: RequestInfo | URL): Response | null {
  if (String(input).includes("/api/v1/projects")) {
    return json({
      items: [{
        id: "p",
        workspace_id: "ws",
        slug: "notes",
        title: "真实项目",
        summary: null,
        status: "active",
        created_at: "2026-12-18T00:00:00Z",
        updated_at: "2026-12-18T00:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 100,
    })
  }
  return null
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  })
}

const mounted: Array<{ unmount: () => void }> = []

async function open(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.unstubAllGlobals()
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
})

describe("workflow console", () => {
  it("loads real instances and shows an empty state", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      return shellResponse(input) || json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    vi.stubGlobal("fetch", fetchMock)
    const wrapper = await open("/workflows")
    expect(wrapper.text()).toContain("当前工作区还没有工作流实例。")
    expect(fetchMock.mock.calls.some((call) => String(call[0]).includes("/workflow-instances?page=1&page_size=100"))).toBe(true)
  })

  it("shows the API error and a loaded instance", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "bad" }, 500)))
    const failed = await open("/workflows")
    expect(failed.text()).toContain("请求失败（500）")

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({
          items: [
            {
              id: instanceId,
              status: "draft",
              project_id: "p",
              project_title: "真实项目",
              content_idea_id: "i",
              idea_title: "真实选题",
              definition_id: "d",
              definition_title: "真实模板",
              definition_slug: "flow",
              definition_version: 3,
              created_at: "2026-12-18T00:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
        }),
      ),
    )
    const wrapper = await open("/workflows")
    expect(wrapper.text()).toContain("真实选题")
    expect(wrapper.text()).toContain("真实项目")
    expect(wrapper.text()).toContain("真实模板 v3")
    expect(wrapper.text()).toContain("未开始")
    expect(wrapper.get("a[href='/workflows/11111111-1111-1111-1111-111111111111']").text()).toBe(
      "进入执行",
    )
  })

  it("loads execution, claims, completes, and keeps the server state after refresh", async () => {
    const payloads = [
      execution("claim", null),
      execution("start", "pending", [
        {
          id: "run-1",
          attempt_number: 1,
          status: "pending",
          trigger: "manual",
          started_at: null,
          finished_at: null,
          duration_ms: null,
          error_code: null,
          error_message: null,
          result: null,
        },
      ]),
      execution("finish", "running", [
        {
          id: "run-1",
          attempt_number: 1,
          status: "running",
          trigger: "manual",
          started_at: "2026-12-18T01:00:00Z",
          finished_at: null,
          duration_ms: null,
          error_code: null,
          error_message: null,
          result: null,
        },
      ]),
      execution("done", "succeeded", [
        {
          id: "run-1",
          attempt_number: 1,
          status: "succeeded",
          trigger: "manual",
          started_at: "2026-12-18T01:00:00Z",
          finished_at: "2026-12-18T01:05:00Z",
          duration_ms: 300000,
          error_code: null,
          error_message: null,
          result: { body: "定稿", title: "节点结果", version: 1 },
        },
      ]),
    ]
    const calls: string[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const shell = shellResponse(input)
      if (shell) return shell
      calls.push(`${init?.method || "GET"} ${url}`)
      if ((init?.method || "GET") === "GET") {
        const next = payloads.shift()
        if (!next) {
          return json(execution("done", "succeeded", payloads.length ? [] : [
            {
              id: "run-1",
              attempt_number: 1,
              status: "succeeded",
              trigger: "manual",
              started_at: "2026-12-18T01:00:00Z",
              finished_at: "2026-12-18T01:05:00Z",
              duration_ms: 300000,
              error_code: null,
              error_message: null,
              result: { body: "定稿", title: "节点结果", version: 1 },
            },
          ]))
        }
        return json(next)
      }
      return json({ id: "run-1", status: "ok" })
    }))

    const wrapper = await open(`/workflows/${instanceId}`)
    expect(wrapper.text()).toContain("真实选题")
    expect(wrapper.text()).toContain("v3")
    expect(wrapper.text()).toContain("当前节点")
    expect(wrapper.text()).toContain("待执行")
    await wrapper.get("button").trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("开始执行")

    await wrapper.get("button").trigger("click")
    await flushPromises()
    await wrapper.get("textarea").setValue("定稿")
    const buttons = wrapper.findAll("button")
    await buttons[0].trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("成功")
    expect(wrapper.text()).toContain("结果：定稿")
    expect(wrapper.find("button").exists()).toBe(false)

    wrapper.unmount()
    const refreshed = await open(`/workflows/${instanceId}`)
    expect(refreshed.text()).toContain("成功")
    expect(refreshed.text()).toContain("结果：定稿")
    expect(calls.some((call) => call.startsWith("POST") && call.includes("/step-runs"))).toBe(true)
    expect(calls.some((call) => call.includes("/start"))).toBe(true)
    expect(calls.some((call) => call.includes("/succeed"))).toBe(true)
  })

  it("records a failure and explains a claim conflict", async () => {
    const running = execution("finish", "running", [
      {
        id: "run-1",
        attempt_number: 1,
        status: "running",
        trigger: "manual",
        started_at: "2026-12-18T01:00:00Z",
        finished_at: null,
        duration_ms: null,
        error_code: null,
        error_message: null,
        result: null,
      },
    ])
    const failed = execution("blocked", "failed", [
      {
        id: "run-1",
        attempt_number: 1,
        status: "failed",
        trigger: "manual",
        started_at: "2026-12-18T01:00:00Z",
        finished_at: "2026-12-18T01:02:00Z",
        duration_ms: 120000,
        error_code: "manual_fail",
        error_message: "缺少素材",
        result: null,
      },
    ])
    const queue = [running, failed, execution("claim", null)]
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") !== "GET") {
        return json({ detail: { code: "workflow_step_run_conflict", message: "busy" } }, 409)
      }
      return json(queue.shift() || execution("claim", null))
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const failButton = wrapper.findAll("button").find((button) => button.text() === "标记失败")
    expect(failButton).toBeTruthy()
    await wrapper.findAll("textarea")[1].setValue("缺少素材")
    await failButton!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("节点正在被其他操作领取，已重新读取服务器状态。")
    expect(wrapper.text()).toContain("失败原因：缺少素材")
  })

  it("shows a missing instance as an error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ detail: { code: "workflow_instance_not_found", message: "找不到实例" } }, 404)),
    )
    const wrapper = await open(`/workflows/${instanceId}`)
    expect(wrapper.text()).toContain("找不到实例")
  })

  it("submits an artifact and reloads after a review conflict", async () => {
    const draft = {
      id: "artifact-1",
      version: 1,
      artifact_type: "script",
      artifact_key: "step-result",
      title: "节点结果",
      content_format: "plain_text",
      body: "第一稿",
      status: "draft",
      parent_version_id: null,
      producing_step_run_id: "run-1",
    }
    const submitted = { ...draft, status: "submitted" }
    const executionBody = {
      ...execution("done", "succeeded", [
        {
          id: "run-1",
          attempt_number: 1,
          status: "succeeded",
          trigger: "manual",
          started_at: "2026-12-18T01:00:00Z",
          finished_at: "2026-12-18T01:05:00Z",
          duration_ms: 1,
          error_code: null,
          error_message: null,
          result: { body: "第一稿", title: "节点结果", version: 1 },
        },
      ]),
      content_idea_id: "idea-1",
    }
    const pages = [
      { items: [draft] },
      { items: [submitted] },
      { items: [submitted] },
    ]
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      const url = String(input)
      if (url.includes("/execution")) return json(executionBody)
      if (url.includes("/artifact-versions?") || url.includes("/artifact-versions?")) return json(pages.shift() || pages[0])
      if (url.endsWith("/reviews") && (init?.method || "GET") === "GET") return json({ items: [] })
      if (url.endsWith("/submit")) return json(submitted)
      return json({ detail: { code: "artifact_not_submitted", message: "只有待审核成果可以应用决定。" } }, 422)
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    expect(wrapper.text()).toContain("草稿")
    expect(wrapper.text()).toContain("第一稿")
    await wrapper.get("button").trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("待审核")
    await wrapper.findAll("button").find((button) => button.text() === "通过")!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("已重新读取服务器状态。")
    expect(wrapper.text()).toContain("待审核")
  })

  it("keeps a later step version off the earlier step", async () => {
    const base = execution("done", "succeeded", [
      {
        id: "run-1",
        attempt_number: 1,
        status: "succeeded",
        trigger: "manual",
        started_at: "2026-12-18T01:00:00Z",
        finished_at: "2026-12-18T01:05:00Z",
        duration_ms: 1,
        error_code: null,
        error_message: null,
        result: null,
      },
    ])
    const first = base.steps[0]
    if (!first) throw new Error("fixture missing")
    const view = {
      ...base,
      content_idea_id: "idea-1",
      progress_total: 2,
      steps: [
        first,
        {
          ...first,
          id: "step-2",
          position: 2,
          step_key: "revise",
          title: "改稿",
          attempts: [
            {
              id: "run-2",
              attempt_number: 1,
              status: "succeeded",
              trigger: "manual",
              started_at: "2026-12-18T01:00:00Z",
              finished_at: "2026-12-18T01:05:00Z",
              duration_ms: 1,
              error_code: null,
              error_message: null,
              result: null,
            },
          ],
        },
      ],
    }
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const shell = shellResponse(input)
      if (shell) return shell
      const url = String(input)
      if (url.includes("/execution")) return json(view)
      if (url.includes("/artifact-versions?")) {
        return json({
          items: [
            {
              id: "artifact-1",
              version: 1,
              artifact_type: "script",
              artifact_key: "step-result",
              title: "节点结果",
              content_format: "plain_text",
              body: "第一稿",
              status: "accepted",
              parent_version_id: null,
              producing_step_run_id: "run-1",
            },
            {
              id: "artifact-2",
              version: 2,
              artifact_type: "script",
              artifact_key: "step-result",
              title: "节点结果",
              content_format: "plain_text",
              body: "第二稿",
              status: "draft",
              parent_version_id: "artifact-1",
              producing_step_run_id: "run-2",
            },
          ],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      return json({ items: [] })
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const panels = wrapper.findAll(".artifact-panel")
    expect(panels).toHaveLength(2)
    expect(panels[0]?.text()).toContain("已通过")
    expect(panels[0]?.text()).not.toContain("第二稿")
    expect(panels[1]?.text()).toContain("草稿")
    expect(panels[1]?.text()).toContain("第二稿")
    expect(panels[0]?.text()).not.toContain("提交审核")
    expect(panels[0]?.text()).not.toContain("保存为新版本")
    expect(panels[1]?.text()).toContain("提交审核")
  })

  it("ignores a second click while the first claim is in flight", async () => {
    let release: ((value: Response) => void) | undefined
    const pending = new Promise<Response>((resolve) => {
      release = resolve
    })
    let posts = 0
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") === "GET") {
        return json(execution("claim", null))
      }
      posts += 1
      return pending
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const button = wrapper.get("button")
    const first = button.trigger("click")
    const second = button.trigger("click")
    await Promise.resolve()
    expect(posts).toBe(1)
    release!(json({ id: "run-1" }))
    await first
    await second
    await flushPromises()
  })
})
