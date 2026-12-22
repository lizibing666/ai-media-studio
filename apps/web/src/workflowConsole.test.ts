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

async function open(path: string, router = createRouter({ history: createMemoryHistory(), routes })) {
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
    expect(wrapper.findAll("button").some((button) => button.text() === "取消实例")).toBe(true)
    await wrapper.findAll("button").find((button) => button.text() === "领取")!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("开始执行")

    await wrapper.findAll("button").find((button) => button.text() === "开始执行")!.trigger("click")
    await flushPromises()
    await wrapper.get("textarea").setValue("定稿")
    await wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("成功")
    expect(wrapper.text()).toContain("结果：定稿")
    expect(wrapper.findAll("button").some((button) => button.text() === "取消实例")).toBe(false)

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
    await wrapper.findAll("button").find((button) => button.text() === "提交审核")!.trigger("click")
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
    const button = wrapper.findAll("button").find((item) => item.text() === "领取")!
    const first = button.trigger("click")
    const second = button.trigger("click")
    await Promise.resolve()
    expect(posts).toBe(1)
    release!(json({ id: "run-1" }))
    await first
    await second
    await flushPromises()
  })

  it("cancels a running instance after confirmation", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true)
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
    const cancelled = {
      ...execution("closed", null),
      instance_status: "cancelled" as const,
      progress_completed: 0,
      current_step_id: null,
      steps: [{
        id: "step-1",
        position: 1,
        step_key: "write",
        title: "写作",
        role: "writer",
        phase: "closed" as const,
        latest_status: "cancelled" as const,
        attempts: [{
          id: "run-1",
          attempt_number: 1,
          status: "cancelled",
          trigger: "manual",
          started_at: "2026-12-18T01:00:00Z",
          finished_at: "2026-12-18T01:03:00Z",
          duration_ms: 180000,
          error_code: "user_cancel",
          error_message: null,
          result: null,
        }],
      }],
    }
    const posts: string[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      const url = String(input)
      if ((init?.method || "GET") === "GET") {
        return json(posts.length ? cancelled : running)
      }
      posts.push(url)
      return json({
        id: instanceId,
        workspace_id: "ws",
        project_id: "p",
        content_idea_id: "i",
        workflow_definition_id: "d",
        status: "cancelled",
        started_at: "2026-12-18T01:00:00Z",
        finished_at: "2026-12-18T01:03:00Z",
        created_at: "2026-12-18T00:00:00Z",
        updated_at: "2026-12-18T01:03:00Z",
      })
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    expect(wrapper.text()).toContain("取消实例")
    await wrapper.findAll("button").find((button) => button.text() === "取消实例")!.trigger("click")
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(posts.some((url) => url.includes(`/workflow-instances/${instanceId}/cancel`))).toBe(true)
    expect(wrapper.text()).toContain("已取消")
    expect(wrapper.findAll("button").some((button) => button.text() === "取消实例")).toBe(false)
    confirm.mockRestore()
  })
})

function runningAttempt() {
  return {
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
  }
}

function cancelledExecution() {
  return {
    ...execution("closed", null),
    instance_status: "cancelled" as const,
    progress_total: 2,
    current_step_id: null,
    steps: [
      {
        id: "step-1",
        position: 1,
        step_key: "write",
        title: "写作",
        role: "writer",
        phase: "closed" as const,
        latest_status: "cancelled" as const,
        attempts: [{
          ...runningAttempt(),
          status: "cancelled",
          finished_at: "2026-12-18T01:03:00Z",
          duration_ms: 180000,
          error_code: "user_cancel",
        }],
      },
      {
        id: "step-2",
        position: 2,
        step_key: "review",
        title: "审阅",
        role: "reviewer",
        phase: "closed" as const,
        latest_status: null,
        attempts: [],
      },
    ],
  }
}

function cancelButton(wrapper: Awaited<ReturnType<typeof open>>) {
  return wrapper.findAll("button").find((button) => button.text() === "取消实例")
}

function stepLines(wrapper: Awaited<ReturnType<typeof open>>) {
  return wrapper.findAll("ol.steps > li header span").map((span) => span.text())
}

describe("workflow console cancel guard and terminal labels", () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("labels cancelled attempts and untouched steps of a cancelled instance", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      return shellResponse(input) || json(cancelledExecution())
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    expect(stepLines(wrapper)).toContain("write · 已取消")
    expect(stepLines(wrapper)).toContain("review · 未执行")
    expect(wrapper.text()).toContain("第 1 次 · 已取消")
    expect(wrapper.text()).not.toContain("待执行")
    expect(cancelButton(wrapper)).toBeUndefined()
  })

  it("keeps pending and empty steps of a running instance as 待执行", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      return shellResponse(input) || json(execution("claim", null))
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    expect(stepLines(wrapper)).toContain("write · 待执行")
  })

  it("does not post when the confirmation is rejected", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false)
    const methods: string[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      methods.push(init?.method || "GET")
      return json(execution("finish", "running", [runningAttempt()]))
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    await cancelButton(wrapper)!.trigger("click")
    await flushPromises()
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(methods.filter((method) => method === "POST")).toEqual([])
    expect(cancelButton(wrapper)).toBeDefined()
  })

  it("sends one cancel request while the first is still pending", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true)
    const posts: string[] = []
    let release: (response: Response) => void = () => undefined
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return Promise.resolve(shell)
      if ((init?.method || "GET") === "GET") {
        return Promise.resolve(json(posts.length ? cancelledExecution() : execution("finish", "running", [runningAttempt()])))
      }
      posts.push(String(input))
      return new Promise<Response>((resolve) => {
        release = resolve
      })
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const button = cancelButton(wrapper)!
    await button.trigger("click")
    await button.trigger("click")
    await button.trigger("click")
    await flushPromises()
    expect(posts).toHaveLength(1)
    expect(posts[0]).toContain(`/workflow-instances/${instanceId}/cancel`)
    release(json({ id: instanceId, status: "cancelled" }))
    await flushPromises()
    expect(posts).toHaveLength(1)
    expect(stepLines(wrapper)).toContain("write · 已取消")
  })

  it.each([
    [
      "409",
      () => json({ detail: { code: "lock_timeout", message: "busy" } }, 409),
      "取消时发生并发冲突或锁超时，已重新读取服务器状态。",
    ],
    [
      "422",
      () => json({ detail: { code: "workflow_instance_closed", message: "This workflow instance cannot accept execution." } }, 422),
      "This workflow instance cannot accept execution. 已重新读取服务器状态。",
    ],
    [
      "network",
      () => {
        throw new TypeError("Failed to fetch")
      },
      "网络异常，已重新读取服务器状态。",
    ],
  ])("shows a notice and reloads after a %s cancel failure", async (_name, failure, message) => {
    vi.spyOn(window, "confirm").mockReturnValue(true)
    let gets = 0
    let posted = false
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") === "GET") {
        gets += 1
        return json(posted ? cancelledExecution() : execution("finish", "running", [runningAttempt()]))
      }
      posted = true
      return failure()
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const before = gets
    await cancelButton(wrapper)!.trigger("click")
    await flushPromises()
    expect(wrapper.find("p.notice[role='status']").text()).toBe(message)
    expect(gets).toBe(before + 1)
    expect(stepLines(wrapper)).toContain("write · 已取消")
    expect(cancelButton(wrapper)).toBeUndefined()
  })

  it("keeps the claim conflict notice for a 409 on a step action", async () => {
    let gets = 0
    let posted = false
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") === "GET") {
        gets += 1
        return json(execution("claim", null))
      }
      posted = true
      return json({ detail: { code: "workflow_step_run_active_conflict", message: "busy" } }, 409)
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    const before = gets
    await wrapper.findAll("button").find((button) => button.text() === "领取")!.trigger("click")
    await flushPromises()
    expect(posted).toBe(true)
    expect(wrapper.find("p.notice[role='status']").text()).toBe("节点正在被其他操作领取，已重新读取服务器状态。")
    expect(gets).toBe(before + 1)
  })
})

describe("lease console contract", () => {
  it("keeps the start token in memory and sends it on success", async () => {
    const pending = execution("start", "pending", [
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
        lease_required: true,
        result: null,
      },
    ])
    const running = execution("finish", "running", [
      {
        id: "run-1",
        attempt_number: 1,
        status: "running",
        trigger: "manual",
        started_at: "2026-12-21T01:00:00Z",
        finished_at: null,
        duration_ms: null,
        error_code: null,
        error_message: null,
        lease_required: true,
        lease_expires_at: "2026-12-21T01:02:00Z",
        deadline_at: "2026-12-21T02:00:00Z",
        result: null,
      },
    ])
    const bodies: unknown[] = []
    const queue = [pending, running, execution("done", "succeeded")]
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") === "GET") return json(queue.shift() || execution("done", "succeeded"))
      if (String(input).includes("/start")) {
        return json({
          id: "run-1",
          status: "running",
          lease: {
            generation: 1,
            token: "lease-token",
            expires_at: "2026-12-21T01:02:00Z",
            deadline_at: "2026-12-21T02:00:00Z",
            heartbeat_interval_seconds: 30,
          },
        })
      }
      bodies.push(JSON.parse(String(init?.body || "{}")))
      return json({ id: "run-1", status: "succeeded" })
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    await wrapper.findAll("button").find((button) => button.text() === "开始执行")!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("租约到期")
    await wrapper.get("textarea").setValue("定稿")
    await wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await flushPromises()
    expect(bodies[0]).toMatchObject({
      lease: { generation: 1, token: "lease-token" },
    })
  })

  it.each(["leave console", "switch instance and return"])(
    "ignores a late start token after %s",
    async (navigation) => {
      vi.useFakeTimers()
      try {
        const router = createRouter({ history: createMemoryHistory(), routes })
        const other = "22222222-2222-2222-2222-222222222222"
        const path = `/workflows/${instanceId}`
        const otherPath = `/workflows/${other}`
        const run = { id: "run-1", lease_required: true, status: "pending" }
        const pending = execution("start", "pending", [run])
        const running = execution("finish", "running", [{ ...run, status: "running" }])
        type Reply = (response: Response) => void
        const starts: Reply[] = []
        const heartbeats: unknown[] = []
        let current = pending
        vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
          const shell = shellResponse(input)
          if (shell) return shell
          const url = String(input)
          if (url.endsWith("/start")) return new Promise<Response>((resolve) => starts.push(resolve))
          if (url.endsWith("/heartbeat")) {
            heartbeats.push(JSON.parse(String(init?.body)))
            return json({})
          }
          if (url.includes(`/workflow-instances/${other}/`)) {
            return json({ ...execution("claim", null), instance_id: other })
          }
          return json(current)
        }))
        const wrapper = await open(path, router)
        const start = () => wrapper.findAll("button")
          .find((button) => button.text() === "开始执行")!.trigger("click")
        const grant = (token: string) => json({
          lease: { generation: 1, token, heartbeat_interval_seconds: 30 },
        })

        await start()
        expect(starts).toHaveLength(1)
        if (navigation === "leave console") {
          await router.push("/settings")
          await flushPromises()
          expect(wrapper.text()).toContain("检查服务")
        } else {
          await router.push(otherPath)
          await flushPromises()
          expect(wrapper.text()).toContain("领取")
          await router.push(path)
          await flushPromises()
          await start()
          expect(starts).toHaveLength(2)
          current = running
          starts[1]!(grant("current-token"))
          await flushPromises()
        }

        starts[0]!(grant("stale-token"))
        await flushPromises()
        await vi.advanceTimersByTimeAsync(60_000)
        expect(heartbeats).toEqual(navigation === "leave console" ? [] : [
          { generation: 1, token: "current-token" },
          { generation: 1, token: "current-token" },
        ])
      } finally {
        vi.clearAllTimers()
        vi.useRealTimers()
      }
    },
  )

  it("keeps the lease token after a transient heartbeat failure", async () => {
    vi.useFakeTimers()
    const pending = execution("start", "pending", [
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
        lease_required: true,
        result: null,
      },
    ])
    const running = execution("finish", "running", [
      {
        id: "run-1",
        attempt_number: 1,
        status: "running",
        trigger: "manual",
        started_at: "2026-12-21T01:00:00Z",
        finished_at: null,
        duration_ms: null,
        error_code: null,
        error_message: null,
        lease_required: true,
        lease_expires_at: "2026-12-21T01:02:00Z",
        deadline_at: "2026-12-21T02:00:00Z",
        result: null,
      },
    ])
    const bodies: unknown[] = []
    const queue = [pending, running, running, execution("done", "succeeded")]
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const shell = shellResponse(input)
      if (shell) return shell
      if ((init?.method || "GET") === "GET") return json(queue.shift() || running)
      if (String(input).includes("/start")) {
        return json({
          id: "run-1",
          status: "running",
          lease: {
            generation: 1,
            token: "lease-token",
            expires_at: "2026-12-21T01:02:00Z",
            deadline_at: "2026-12-21T02:00:00Z",
            heartbeat_interval_seconds: 30,
          },
        })
      }
      if (String(input).includes("/heartbeat")) {
        return json({ detail: { code: "lock_timeout", message: "busy" } }, 409)
      }
      bodies.push(JSON.parse(String(init?.body || "{}")))
      return json({ id: "run-1", status: "succeeded" })
    }))
    const wrapper = await open(`/workflows/${instanceId}`)
    await wrapper.findAll("button").find((button) => button.text() === "开始执行")!.trigger("click")
    await flushPromises()
    await vi.advanceTimersByTimeAsync(30000)
    await flushPromises()
    await wrapper.get("textarea").setValue("定稿")
    await wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await flushPromises()
    expect(bodies[0]).toMatchObject({
      lease: { generation: 1, token: "lease-token" },
    })
    vi.useRealTimers()
  })
})

describe("recoverStep client contract", () => {
  it("posts only the idempotency key and explicit confirmation", async () => {
    const { recoverStep } = await import("./api/workflows")
    const calls: Array<{ url: string; init?: RequestInit }> = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init })
      return json({ id: "run-2" }, 201)
    }))
    await recoverStep("run-1", "recover-key")
    expect(calls).toHaveLength(1)
    expect(calls[0].url).toMatch(/\/api\/v1\/workflow-step-runs\/run-1\/recover$/)
    expect(calls[0].init?.method).toBe("POST")
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      idempotency_key: "recover-key",
      confirm_not_running: true,
    })
  })

  it("surfaces backend refusal as ApiError", async () => {
    const { recoverStep } = await import("./api/workflows")
    const { ApiError } = await import("./api/client")
    vi.stubGlobal("fetch", vi.fn(async () =>
      json({ detail: { code: "workflow_instance_closed", message: "closed" } }, 422),
    ))
    const failure = await recoverStep("run-1", "k").catch((caught: unknown) => caught)
    expect(failure).toBeInstanceOf(ApiError)
    expect((failure as InstanceType<typeof ApiError>).code).toBe("workflow_instance_closed")
  })
})
