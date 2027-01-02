import { defineComponent, ref } from "vue"
import { flushPromises, mount } from "@vue/test-utils"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"
import { resetProjectSelection } from "./state/projects"
import { createRequestGuard } from "./state/requestGuard"

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
  settled: boolean
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const deferred = {
    settled: false,
    resolve(value: T) {
      deferred.settled = true
      resolve(value)
    },
    reject(reason?: unknown) {
      deferred.settled = true
      reject(reason)
    },
    promise: undefined as unknown as Promise<T>,
  }
  deferred.promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return deferred
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  })
}

function project(id: string, title: string) {
  return {
    id,
    workspace_id: "ws-1",
    slug: id,
    title,
    summary: null,
    status: "active" as const,
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
  }
}

function idea(id: string, projectId: string, title: string) {
  return {
    id,
    workspace_id: "ws-1",
    project_id: projectId,
    title,
    brief: `${title}简介`,
    status: "active" as const,
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
  }
}

function artifact(id: string, title: string) {
  return {
    id,
    version: 1,
    artifact_type: "script",
    artifact_key: "step-result",
    title,
    content_format: "plain_text",
    body: title,
    status: "draft" as const,
    parent_version_id: null,
    producing_step_run_id: null,
  }
}

function instance(id: string, title: string) {
  return {
    id,
    status: "draft" as const,
    project_id: "project-1",
    project_title: "项目甲",
    content_idea_id: "idea-1",
    idea_title: title,
    definition_id: "definition-1",
    definition_title: "模板",
    definition_slug: "flow",
    definition_version: 1,
    created_at: "2026-12-18T00:00:00Z",
  }
}

const hanging: Deferred<Response>[] = []
const wrappers: Array<{ unmount: () => void }> = []

function hang() {
  const deferred = defer<Response>()
  hanging.push(deferred)
  return deferred
}

async function settle() {
  for (let step = 0; step < 8; step += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0))
  }
}

async function open(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  wrappers.push(wrapper)
  return { wrapper, router }
}

beforeEach(() => {
  sessionStorage.clear()
  resetProjectSelection()
})

afterEach(async () => {
  for (const wrapper of wrappers.splice(0)) wrapper.unmount()
  for (const deferred of hanging.splice(0)) {
    if (!deferred.settled) deferred.reject(new Error("测试结束"))
  }
  vi.unstubAllGlobals()
  await settle()
})

describe("stale responses", () => {
  it("keeps a late write from an unmounted request", async () => {
    const pending = defer<string>()
    const state = { label: "初始" }
    const Probe = defineComponent({
      setup() {
        const guard = createRequestGuard()
        const label = ref("初始")
        const token = guard.next()
        void pending.promise.then((value) => {
          if (!guard.active(token)) return
          label.value = value
          state.label = value
        })
        return { label }
      },
      template: "<p>{{ label }}</p>",
    })
    const wrapper = mount(Probe)
    expect(wrapper.text()).toBe("初始")
    wrapper.unmount()
    pending.resolve("过期")
    await settle()
    expect(state.label).toBe("初始")
  })

  it("ignores an older project response that returns after the new project", async () => {
    const queues: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      if (url.includes("/api/v1/artifact-versions")) {
        const deferred = hang()
        queues.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/dashboard")
    await settle()
    expect(queues.length).toBeGreaterThan(0)
    const firstWave = queues.length
    await wrapper.get("header select").setValue("project-2")
    await settle()
    expect(queues.length).toBeGreaterThan(firstWave)
    const newerBody = json({
      items: [{
        id: "new",
        project_id: "project-2",
        project_title: "项目乙",
        content_idea_id: "idea-2",
        idea_title: "选题乙",
        version: 1,
        artifact_type: "script",
        artifact_key: "episode",
        title: "新成果",
        status: "submitted",
        created_at: "2026-12-21T00:00:00Z",
        updated_at: "2026-12-21T01:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    for (const item of queues.slice(firstWave)) item.resolve(newerBody.clone())
    await settle()
    expect(wrapper.text()).toContain("新成果")
    const olderBody = json({
      items: [{
        id: "old",
        project_id: "project-1",
        project_title: "项目甲",
        content_idea_id: "idea-1",
        idea_title: "选题甲",
        version: 1,
        artifact_type: "script",
        artifact_key: "episode",
        title: "旧成果",
        status: "submitted",
        created_at: "2026-12-20T00:00:00Z",
        updated_at: "2026-12-20T01:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    for (const item of queues.slice(0, firstWave)) item.resolve(olderBody.clone())
    await settle()
    expect(wrapper.text()).toContain("新成果")
    expect(wrapper.text()).not.toContain("旧成果")
  })

  it("ignores an older project failure after the new project has loaded", async () => {
    const queues: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      if (url.includes("/api/v1/artifact-versions")) {
        const deferred = hang()
        queues.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/dashboard")
    await settle()
    const firstWave = queues.length
    await wrapper.get("header select").setValue("project-2")
    await settle()
    const newerBody = json({
      items: [{
        id: "new",
        project_id: "project-2",
        project_title: "项目乙",
        content_idea_id: "idea-2",
        idea_title: "选题乙",
        version: 1,
        artifact_type: "script",
        artifact_key: "episode",
        title: "新成果",
        status: "submitted",
        created_at: "2026-12-21T00:00:00Z",
        updated_at: "2026-12-21T01:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    for (const item of queues.slice(firstWave)) item.resolve(newerBody.clone())
    await settle()
    for (const item of queues.slice(0, firstWave)) item.reject(new Error("旧项目网络失败"))
    await settle()
    expect(wrapper.text()).toContain("新成果")
    expect(wrapper.text()).not.toContain("网络异常")
    expect(wrapper.text()).not.toContain("旧项目网络失败")
  })

  it("keeps the newer idea detail when an older detail returns later", async () => {
    const details = new Map<string, Deferred<Response>[]>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({
          items: [idea("idea-a", "project-1", "选题甲"), idea("idea-b", "project-1", "选题乙")],
          total: 2,
          page: 1,
          page_size: 20,
        })
      }
      const detail = url.match(/\/api\/v1\/content-ideas\/([^/?]+)$/)
      if (detail && (!init || !init.method || init.method === "GET")) {
        const id = detail[1]
        const deferred = hang()
        details.set(id, [...(details.get(id) || []), deferred])
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/ideas")
    await settle()
    details.get("idea-a")![0].resolve(json(idea("idea-a", "project-1", "选题甲")))
    await settle()
    const rows = wrapper.findAll("tbody tr")
    expect(rows).toHaveLength(2)
    await rows[1].trigger("click")
    await settle()
    expect(wrapper.findAll("button").some((button) => button.text() === "保存")).toBe(false)
    await rows[0].trigger("click")
    await settle()
    details.get("idea-a")![1].resolve(json(idea("idea-a", "project-1", "选题甲最新")))
    await settle()
    details.get("idea-b")![0].resolve(json(idea("idea-b", "project-1", "选题乙过期")))
    await settle()
    expect(wrapper.text()).toContain("选题甲最新")
    expect(wrapper.text()).not.toContain("选题乙过期")
    const save = wrapper.findAll("form").find((form) => form.text().includes("保存"))
    expect(save).toBeTruthy()
    await save!.trigger("submit")
    await settle()
    const saved = vi.mocked(fetch).mock.calls.filter((call) => {
      const init = call[1] as RequestInit | undefined
      return String(call[0]).includes("/content-ideas/idea-a") && init?.method === "PATCH"
    })
    const staleSave = vi.mocked(fetch).mock.calls.filter((call) => {
      const init = call[1] as RequestInit | undefined
      return String(call[0]).includes("/content-ideas/idea-b") && init?.method === "PATCH"
    })
    expect(saved).toHaveLength(1)
    expect(staleSave).toHaveLength(0)
  })

  it("ignores an older artifact list that returns after the new project's list", async () => {
    const artifacts = new Map<string, Deferred<Response>>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      const listed = url.match(/\/projects\/([^/]+)\/content-ideas/)
      if (listed) {
        const projectId = listed[1]
        const id = projectId === "project-1" ? "idea-1" : "idea-2"
        return json({ items: [idea(id, projectId, id)], total: 1, page: 1, page_size: 100 })
      }
      const loaded = url.match(/\/content-ideas\/([^/]+)\/artifact-versions/)
      if (loaded) {
        const deferred = hang()
        artifacts.set(loaded[1], deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/artifacts")
    await settle()
    await wrapper.get("header select").setValue("project-2")
    await settle()
    artifacts.get("idea-2")!.resolve(json({ items: [artifact("new", "新成果")], total: 1, page: 1, page_size: 100 }))
    await settle()
    expect(wrapper.text()).toContain("新成果")
    expect(wrapper.text()).toContain("提交审核")
    artifacts.get("idea-1")!.resolve(json({ items: [artifact("old", "旧成果")], total: 1, page: 1, page_size: 100 }))
    await settle()
    expect(wrapper.text()).toContain("新成果")
    expect(wrapper.text()).not.toContain("旧成果")
  })

  it("does not let an older request clear the loading flag of the newer request", async () => {
    const queues: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      if (url.includes("/api/v1/artifact-versions")) {
        const deferred = hang()
        queues.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/dashboard")
    await settle()
    expect(wrapper.text()).toContain("正在读取服务器数据。")
    const firstWave = queues.length
    await wrapper.get("header select").setValue("project-2")
    await settle()
    const olderBody = json({
      items: [{
        id: "old",
        project_id: "project-1",
        project_title: "项目甲",
        content_idea_id: "idea-1",
        idea_title: "选题甲",
        version: 1,
        artifact_type: "script",
        artifact_key: "episode",
        title: "旧成果",
        status: "submitted",
        created_at: "2026-12-20T00:00:00Z",
        updated_at: "2026-12-20T01:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    for (const item of queues.slice(0, firstWave)) item.resolve(olderBody.clone())
    await settle()
    expect(wrapper.text()).toContain("正在读取服务器数据。")
    expect(wrapper.text()).not.toContain("旧成果")
    const newerBody = json({
      items: [{
        id: "new",
        project_id: "project-2",
        project_title: "项目乙",
        content_idea_id: "idea-2",
        idea_title: "选题乙",
        version: 1,
        artifact_type: "script",
        artifact_key: "episode",
        title: "新成果",
        status: "submitted",
        created_at: "2026-12-21T00:00:00Z",
        updated_at: "2026-12-21T01:00:00Z",
      }],
      total: 1,
      page: 1,
      page_size: 20,
    })
    for (const item of queues.slice(firstWave)) item.resolve(newerBody.clone())
    await settle()
    expect(wrapper.text()).not.toContain("正在读取服务器数据。")
    expect(wrapper.text()).toContain("新成果")
    expect(wrapper.text()).not.toContain("旧成果")
  })

  it("does not apply a dashboard response after the page has been left", async () => {
    const pending = hang()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/artifact-versions")) return pending.promise
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/content-ideas")) return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 20 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await open("/dashboard")
    await settle()
    await router.push("/settings")
    await settle()
    pending.resolve(json({ items: [artifact("late", "卸载后才返回")], total: 1, page: 1, page_size: 100 }))
    await flushPromises()
    expect(wrapper.text()).toContain("尚未建设")
    expect(wrapper.text()).not.toContain("卸载后才返回")
  })

  it("keeps the newer workflow list when the project changes before the old list returns", async () => {
    const lists: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances")) {
        const deferred = hang()
        lists.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/workflows")
    await settle()
    expect(lists.length).toBeGreaterThan(0)
    const before = lists.length
    await wrapper.get("header select").setValue("project-2")
    await settle()
    expect(lists.length).toBeGreaterThan(before)
    lists[lists.length - 1].resolve(json({
      items: [instance("instance-new", "新实例")],
      total: 1,
      page: 1,
      page_size: 100,
    }))
    await settle()
    for (const deferred of lists.slice(0, -1)) {
      if (!deferred.settled) {
        deferred.resolve(json({
          items: [instance("instance-old", "旧实例")],
          total: 1,
          page: 1,
          page_size: 100,
        }))
      }
    }
    await settle()
    expect(wrapper.text()).toContain("新实例")
    expect(wrapper.text()).not.toContain("旧实例")
  })

  it("drops a late workflow detail after the project changes", async () => {
    const calls = await mountConsole()
    await calls.wrapper.get("header select").setValue("project-2")
    await settle()
    expect(calls.executions.length).toBe(2)
    calls.executions[0].resolve(json(consoleView("旧实例迟到", "project-1")))
    await settle()
    expect(calls.wrapper.text()).not.toContain("旧实例迟到")
    expect(calls.wrapper.text()).not.toContain("领取")
    calls.executions[1].resolve(json(consoleView("仍是甲", "project-1")))
    await settle()
    expect(calls.wrapper.text()).toContain("这个实例不属于当前项目，不能继续操作。")
    expect(calls.wrapper.text()).not.toContain("领取")
    expect(calls.wrapper.text()).not.toContain("仍是甲")
  })

  it("drops a late workflow detail failure after the project changes", async () => {
    const calls = await mountConsole()
    await calls.wrapper.get("header select").setValue("project-2")
    await settle()
    calls.executions[1].resolve(json(consoleView("当前项目看不到的实例", "project-1")))
    await settle()
    calls.executions[0].resolve(json({ detail: { code: "stale", message: "旧详情失败" } }, 500))
    await settle()
    expect(calls.wrapper.text()).toContain("这个实例不属于当前项目，不能继续操作。")
    expect(calls.wrapper.text()).not.toContain("旧详情失败")
  })

  it("removes the old instance actions as soon as the project changes", async () => {
    const calls = await mountConsole()
    calls.executions[0].resolve(json(consoleView("实例甲", "project-1")))
    await settle()
    expect(calls.wrapper.text()).toContain("领取")
    await calls.wrapper.get("header select").setValue("project-2")
    await settle()
    expect(calls.wrapper.text()).not.toContain("领取")
  })

  it("does not apply an old artifact submit failure to the newly selected artifact", async () => {
    let lists = 0
    const submits: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) return projects()
      if (url.includes("/content-ideas") && !url.includes("/artifact-versions")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions") && (init?.method || "GET") === "GET" && !url.includes("/submit")) {
        lists += 1
        return json({
          items: [artifact("artifact-a", "成果甲"), artifact("artifact-b", "成果乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/artifact-a/submit")) {
        const deferred = hang()
        submits.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/artifacts")
    await settle()
    await wrapper.get("button.primary").trigger("click")
    await settle()
    expect(submits).toHaveLength(1)
    await wrapper.findAll("tbody tr")[1].trigger("click")
    await settle()
    submits[0].resolve(json({ detail: { code: "stale", message: "旧成果提交失败" } }, 500))
    await settle()
    expect(wrapper.get("h2").text()).toContain("成果乙")
    expect(wrapper.text()).not.toContain("旧成果提交失败")
    expect(lists).toBe(1)
    expect(submits).toHaveLength(1)
  })

  it("does not apply an old review failure to the newly selected review", async () => {
    let lists = 0
    const posts: string[] = []
    const reviews: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) return projects()
      if (url.includes("/artifact-versions") && method === "GET" && !url.includes("/reviews")) {
        const first = submitted("review-a", "审核甲")
        const second = submitted("review-b", "审核乙")
        return json({ items: [first, second], total: 2, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas")) {
        lists += 1
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews") && method === "GET") return json({ items: [] })
      if (url.includes("/reviews") && method === "POST") {
        posts.push(url)
        const deferred = hang()
        reviews.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/reviews")
    await settle()
    await wrapper.get("button.primary").trigger("click")
    await settle()
    await wrapper.findAll("button.linkish")[1].trigger("click")
    await settle()
    reviews[0].resolve(json({ detail: { code: "stale", message: "旧审核失败" } }, 500))
    await settle()
    expect(wrapper.get("h2").text()).toContain("审核乙")
    expect(wrapper.text()).not.toContain("旧审核失败")
    expect(lists).toBe(1)
    expect(posts.some((url) => url.includes("review-b"))).toBe(false)
    expect(posts.some((url) => url.includes("review-a"))).toBe(true)
  })

  it("does not refresh the new idea when an older archive fails", async () => {
    const seen = await archiveIdeas()
    await seen.wrapper.findAll("tbody tr")[1].trigger("click")
    await settle()
    const lists = seen.lists
    seen.archives[0].resolve(json({ detail: { code: "stale", message: "旧选题归档失败" } }, 500))
    await settle()
    expect(seen.wrapper.get(".panel-head h2").text()).toBe("选题乙")
    expect(seen.wrapper.text()).not.toContain("旧选题归档失败")
    expect(seen.lists).toBe(lists)
    expect(seen.posts).toEqual(["idea-a"])
  })

  it("does not refresh the new project's assets when an older archive fails", async () => {
    let lists = 0
    const posts: string[] = []
    const archives: Deferred<Response>[] = []
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets")) return projects()
      if (url.includes("/assets") && !url.includes("/shots") && (init?.method || "GET") === "GET") {
        lists += 1
        if (lists === 1) {
          return json({
            items: [asset("asset-a", "project-1", "素材甲"), asset("asset-b", "project-1", "素材乙")],
            total: 2,
            page: 1,
            page_size: 20,
          })
        }
        const deferred = hang()
        return deferred.promise
      }
      if (url.includes("/archive")) {
        posts.push(url)
        const deferred = hang()
        archives.push(deferred)
        return deferred.promise
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await open("/assets")
    await settle()
    await wrapper.findAll("button").find((button) => button.text() === "归档素材")!.trigger("click")
    await wrapper.get(".dialog button.danger").trigger("click")
    await settle()
    await wrapper.findAll("tbody tr")[1].trigger("click")
    await settle()
    const before = lists
    archives[0].resolve(json({ detail: { code: "stale", message: "旧素材归档失败" } }, 500))
    await settle()
    expect(wrapper.get("h2").text()).toBe("素材乙")
    expect(wrapper.text()).not.toContain("旧素材归档失败")
    expect(lists).toBe(before)
    expect(posts.some((url) => url.includes("asset-b"))).toBe(false)
  })

  it("keeps the newer archive loading when an older archive finishes", async () => {
    const seen = await archiveIdeas()
    await seen.wrapper.findAll("tbody tr")[1].trigger("click")
    await settle()
    await seen.wrapper.findAll("button").find((button) => button.text() === "归档选题")!.trigger("click")
    await seen.wrapper.get(".dialog button.danger").trigger("click")
    await settle()
    expect(seen.archives).toHaveLength(2)
    seen.archives[0].resolve(json({ detail: { code: "stale", message: "旧选题归档失败" } }, 500))
    await settle()
    const button = seen.wrapper.findAll("button").find((item) => item.text() === "归档选题")
    expect(button?.attributes("disabled")).toBeDefined()
    expect(seen.wrapper.text()).not.toContain("旧选题归档失败")
    expect(seen.lists).toBe(1)
  })

  it("does not write a workflow detail after the console unmounts", async () => {
    const calls = await mountConsole()
    await calls.router.push("/settings")
    await settle()
    calls.executions[0].resolve(json(consoleView("卸载后的实例", "project-1")))
    await settle()
    expect(calls.wrapper.text()).toContain("本地工作区")
    expect(calls.wrapper.text()).not.toContain("卸载后的实例")
    expect(calls.wrapper.text()).not.toContain("领取")
  })

  it("keeps the new instance form when an older succeed returns", async () => {
    const seen = await mountFinish()
    seen.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await seen.wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await settle()
    await seen.router.push(`/workflows/${otherConsoleId}`)
    await settle()
    seen.executions[1].resolve(json(finishView(otherConsoleId, "实例乙")))
    await settle()
    const field = seen.wrapper.findAll("textarea")[0]
    await field.setValue("新实例结果")
    seen.posts[0].resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect((field.element as HTMLTextAreaElement).value).toBe("新实例结果")
    expect(seen.wrapper.text()).toContain("实例乙")
    expect(seen.wrapper.text()).not.toContain("已重新读取服务器状态")
  })

  it("keeps the new instance error when an older action fails", async () => {
    const seen = await mountFinish()
    seen.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await seen.wrapper.findAll("textarea")[1].setValue("旧原因")
    await seen.wrapper.findAll("button").find((button) => button.text() === "标记失败")!.trigger("click")
    await settle()
    await seen.router.push(`/workflows/${otherConsoleId}`)
    await settle()
    seen.executions[1].resolve(json({ detail: { code: "stale", message: "新实例错误" } }, 500))
    await settle()
    seen.posts[0].resolve(json({ detail: { code: "stale", message: "旧实例失败" } }, 500))
    await settle()
    expect(seen.wrapper.text()).toContain("新实例错误")
    expect(seen.wrapper.text()).not.toContain("旧实例失败")
  })

  it("does not let an older action finish the new instance load", async () => {
    const seen = await mountFinish()
    seen.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await seen.wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await settle()
    await seen.router.push(`/workflows/${otherConsoleId}`)
    await settle()
    expect(seen.wrapper.text()).toContain("正在加载执行状态。")
    seen.posts[0].resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(seen.wrapper.text()).toContain("正在加载执行状态。")
    expect(seen.wrapper.text()).not.toContain("旧实例写回")
    expect(seen.executions).toHaveLength(2)
  })

  it("drops an older console action after the project changes", async () => {
    const seen = await mountFinish()
    seen.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await seen.wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await settle()
    await seen.wrapper.get("header select").setValue("project-2")
    await settle()
    seen.executions[1].resolve(json(finishView(consoleId, "仍是甲")))
    await settle()
    seen.posts[0].resolve(json({ detail: { code: "stale", message: "旧项目失败" } }, 500))
    await settle()
    expect(seen.wrapper.text()).toContain("这个实例不属于当前项目，不能继续操作。")
    expect(seen.wrapper.text()).not.toContain("旧项目失败")
    expect(seen.wrapper.text()).not.toContain("标记成功")
  })

  it("does not write succeed or fail results after the console unmounts", async () => {
    const succeeded = await mountFinish()
    succeeded.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await succeeded.wrapper.findAll("button").find((button) => button.text() === "标记成功")!.trigger("click")
    await settle()
    await succeeded.router.push("/settings")
    await settle()
    const afterSuccessLeave = succeeded.wrapper.text()
    succeeded.posts[0].resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(succeeded.wrapper.text()).toBe(afterSuccessLeave)
    expect(succeeded.wrapper.text()).not.toContain("已重新读取服务器状态")

    const failed = await mountFinish()
    failed.executions[0].resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    await failed.wrapper.findAll("textarea")[1].setValue("旧原因")
    await failed.wrapper.findAll("button").find((button) => button.text() === "标记失败")!.trigger("click")
    await settle()
    await failed.router.push("/settings")
    await settle()
    const afterFailureLeave = failed.wrapper.text()
    failed.posts[0].resolve(json({ detail: { code: "stale", message: "卸载后的失败" } }, 500))
    await settle()
    expect(failed.wrapper.text()).toBe(afterFailureLeave)
    expect(failed.wrapper.text()).not.toContain("卸载后的失败")
  })

  it("keeps the new form when an older succeed returns to the same instance", async () => {
    const seen = await roundTrip()
    await show(seen, finishView(consoleId, "实例甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    expect(seen.posts).toHaveLength(1)
    await showOther(seen)
    await showReturn(seen, finishView(consoleId, "回到甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    expect(seen.posts).toHaveLength(2)
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(valueAt(seen, 0)).toBe("同一文本")
    expect(seen.wrapper.text()).not.toContain("已重新读取服务器状态")
    expect(seen.executions).toHaveLength(loads)
    seen.posts[1].deferred.resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(seen.executions.length).toBeGreaterThan(loads)
    seen.executions[loads].resolve(json(finishView(consoleId, "回到甲")))
    await settle()
    expect(valueAt(seen, 0)).toBe("")
  })

  it("does not let an older failure replace the new notice", async () => {
    const seen = await roundTrip()
    await show(seen, finishView(consoleId, "实例甲"))
    await seen.wrapper.findAll("textarea")[1].setValue("同一原因")
    await click(seen, "标记失败")
    await showOther(seen)
    await showReturn(seen, finishView(consoleId, "回到甲"))
    await seen.wrapper.findAll("textarea")[1].setValue("同一原因")
    await click(seen, "标记失败")
    expect(seen.posts).toHaveLength(2)
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ detail: { code: "stale", message: "旧失败文案" } }, 500))
    await settle()
    expect(valueAt(seen, 1)).toBe("同一原因")
    expect(seen.wrapper.text()).not.toContain("旧失败文案")
    expect(seen.executions).toHaveLength(loads)
    seen.posts[1].deferred.resolve(json({ detail: { code: "stale", message: "新失败文案" } }, 500))
    await settle()
    expect(seen.executions.length).toBeGreaterThan(loads)
    seen.executions[loads].resolve(json(finishView(consoleId, "回到甲")))
    await settle()
    expect(seen.wrapper.text()).toContain("新失败文案")
    expect(seen.wrapper.text()).not.toContain("旧失败文案")
  })

  it("does not let an older finally drop the new action token", async () => {
    const seen = await roundTrip()
    await show(seen, finishView(consoleId, "实例甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    await showOther(seen)
    await showReturn(seen, finishView(consoleId, "回到甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ id: "run-old", status: "succeeded" }))
    await settle()
    seen.posts[1].deferred.resolve(json({ id: "run-new", status: "succeeded" }))
    await settle()
    expect(seen.executions.length).toBe(loads + 1)
    expect(seen.posts[1].deferred.settled).toBe(true)
  })

  it("keeps a new version body when the older save returns", async () => {
    const artifact = draftArtifact()
    const seen = await roundTrip([artifact])
    await show(seen, revisionView(consoleId, "实例甲", artifact))
    await seen.wrapper.findAll("textarea")[2].setValue("同一正文")
    await click(seen, "保存为新版本")
    await showOther(seen)
    await showReturn(seen, revisionView(consoleId, "回到甲", artifact))
    await seen.wrapper.findAll("textarea")[2].setValue("同一正文")
    await click(seen, "保存为新版本")
    expect(seen.posts).toHaveLength(2)
    expect(seen.posts.every((post) => post.url.includes("/artifact-versions"))).toBe(true)
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ id: "artifact-new", version: 2 }))
    await settle()
    expect(valueAt(seen, 2)).toBe("同一正文")
    expect(seen.executions).toHaveLength(loads)
  })

  it("keeps a new review comment when the older decision returns", async () => {
    const artifact = { ...draftArtifact(), status: "submitted" as const }
    const seen = await roundTrip([artifact])
    await show(seen, revisionView(consoleId, "实例甲", artifact))
    await seen.wrapper.findAll("textarea")[2].setValue("同一意见")
    await click(seen, "通过")
    await showOther(seen)
    await showReturn(seen, revisionView(consoleId, "回到甲", artifact))
    await seen.wrapper.findAll("textarea")[2].setValue("同一意见")
    await click(seen, "通过")
    expect(seen.posts).toHaveLength(2)
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ id: "review-old", decision: "approve" }))
    await settle()
    expect(valueAt(seen, 2)).toBe("同一意见")
    expect(seen.executions).toHaveLength(loads)
    expect(seen.wrapper.text()).not.toContain("已重新读取服务器状态")
  })

  it("drops an older succeed after leaving and returning to the project", async () => {
    const seen = await roundTrip()
    await show(seen, finishView(consoleId, "实例甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    await seen.wrapper.get("header select").setValue("project-2")
    await settle()
    seen.executions.at(-1)!.resolve(json(finishView(consoleId, "实例甲")))
    await settle()
    expect(seen.wrapper.text()).toContain("这个实例不属于当前项目，不能继续操作。")
    await seen.wrapper.get("header select").setValue("project-1")
    await settle()
    seen.executions.at(-1)!.resolve(json(finishView(consoleId, "回到甲")))
    await settle()
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    expect(seen.posts).toHaveLength(2)
    const loads = seen.executions.length
    seen.posts[0].deferred.resolve(json({ id: "run-old", status: "succeeded" }))
    await settle()
    expect(valueAt(seen, 0)).toBe("同一文本")
    expect(seen.executions).toHaveLength(loads)
    expect(seen.wrapper.text()).not.toContain("旧项目失败")
  })

  it("does not write a returned action after the console unmounts", async () => {
    const seen = await roundTrip()
    await show(seen, finishView(consoleId, "实例甲"))
    await seen.wrapper.findAll("textarea")[0].setValue("同一文本")
    await click(seen, "标记成功")
    await seen.router.push("/settings")
    await settle()
    const loads = seen.executions.length
    const left = seen.wrapper.text()
    seen.posts[0].deferred.resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(seen.wrapper.text()).toBe(left)
    expect(seen.wrapper.text()).toContain("本地工作区")
    expect(seen.executions).toHaveLength(loads)
    expect(seen.wrapper.text()).not.toContain("同一文本")
    expect(seen.wrapper.text()).not.toContain("已重新读取服务器状态")
  })

  it("runs a step claim and another step claim at the same time", async () => {
    const seen = await roundTrip()
    await show(seen, claimView())
    const buttons = seen.wrapper.findAll("button").filter((button) => button.text() === "领取")
    expect(buttons).toHaveLength(2)
    await buttons[0].trigger("click")
    await buttons[1].trigger("click")
    await buttons[0].trigger("click")
    await settle()
    expect(seen.posts).toHaveLength(2)
    expect(seen.posts[0].body).toContain("step-1")
    expect(seen.posts[1].body).toContain("step-2")
    expect(seen.posts[0].body).not.toContain("step-2")
  })

  it("keeps a run action and an artifact action independent", async () => {
    const artifact = draftArtifact()
    const seen = await roundTrip([artifact])
    await show(seen, revisionView(consoleId, "实例甲", artifact))
    await seen.wrapper.findAll("textarea")[0].setValue("节点结果")
    await seen.wrapper.findAll("textarea")[2].setValue("新版本")
    await click(seen, "标记成功")
    await click(seen, "保存为新版本")
    await settle()
    expect(seen.posts).toHaveLength(2)
    expect(seen.posts.some((post) => post.url.includes("/succeed"))).toBe(true)
    expect(seen.posts.some((post) => post.url.includes("/artifact-versions"))).toBe(true)
    expect(valueAt(seen, 0)).toBe("节点结果")
    expect(valueAt(seen, 2)).toBe("新版本")
    const loads = seen.executions.length
    const succeed = seen.posts.find((post) => post.url.includes("/succeed"))!
    const save = seen.posts.find((post) => post.url.includes("/artifact-versions"))!
    succeed.deferred.resolve(json({ id: "run-1", status: "succeeded" }))
    await settle()
    expect(seen.executions.length).toBe(loads + 1)
    save.deferred.resolve(json({ id: "artifact-2", version: 2 }))
    await settle()
    expect(seen.executions.length).toBe(loads + 2)
  })
})

const consoleId = "11111111-1111-1111-1111-111111111111"
const otherConsoleId = "22222222-2222-2222-2222-222222222222"

function projects() {
  return json({
    items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
    total: 2,
    page: 1,
    page_size: 100,
  })
}

function consoleView(title: string, projectId: string) {
  return {
    instance_id: consoleId,
    instance_status: "running",
    project_id: projectId,
    project_title: title,
    idea_title: title,
    definition_title: "模板",
    definition_slug: "flow",
    definition_version: 1,
    progress_completed: 0,
    progress_total: 1,
    current_step_id: "step-1",
    steps: [{
      id: "step-1",
      position: 1,
      step_key: "write",
      title: "写作",
      role: "writer",
      phase: "claim",
      latest_status: null,
      attempts: [],
    }],
  }
}

function submitted(id: string, title: string) {
  return { ...artifact(id, title), status: "submitted" as const }
}

function asset(id: string, projectId: string, name: string) {
  return {
    id,
    workspace_id: "ws-1",
    project_id: projectId,
    video_task_id: null,
    kind: "image",
    logical_name: name,
    version: 1,
    storage_path: `storage/${name}.png`,
    byte_size: 10,
    format: "png",
    origin: "registered",
    status: "active",
    checksum_sha256: null,
    duration_ms: null,
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
  }
}

function finishView(instance: string, title: string) {
  return {
    ...consoleView(title, "project-1"),
    instance_id: instance,
    steps: [{
      id: "step-1",
      position: 1,
      step_key: "write",
      title: "写作",
      role: "writer",
      phase: "finish",
      latest_status: "running",
      attempts: [{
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
      }],
    }],
  }
}

function draftArtifact() {
  return {
    id: "artifact-1",
    version: 1,
    artifact_type: "script",
    artifact_key: "step-result",
    title: "节点结果",
    content_format: "plain_text",
    body: "旧正文",
    status: "draft" as const,
    parent_version_id: null,
    producing_step_run_id: "run-1",
  }
}

function claimView() {
  return {
    ...consoleView("并行", "project-1"),
    instance_id: consoleId,
    steps: [
      { id: "step-1", position: 1, step_key: "write", title: "写作", role: "writer", phase: "claim" as const, latest_status: null, attempts: [] },
      { id: "step-2", position: 2, step_key: "edit", title: "修改", role: "editor", phase: "claim" as const, latest_status: null, attempts: [] },
    ],
  }
}

function revisionView(instance: string, title: string, item: { producing_step_run_id: string }) {
  return {
    ...finishView(instance, title),
    content_idea_id: "idea-1",
    steps: [{
      ...finishView(instance, title).steps[0],
      attempts: [{
        ...finishView(instance, title).steps[0].attempts[0],
        id: item.producing_step_run_id,
      }],
    }],
  }
}

async function roundTrip(artifacts: unknown[] = []) {
  const executions: Deferred<Response>[] = []
  const posts: Array<{ deferred: Deferred<Response>; url: string; body: string }> = []
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method || "GET"
    if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) return projects()
    if (url.includes("/execution")) {
      const deferred = hang()
      executions.push(deferred)
      return deferred.promise
    }
    if (url.includes("/artifact-versions") && method === "GET" && !url.includes("/reviews")) {
      return json({ items: artifacts, total: artifacts.length, page: 1, page_size: 100 })
    }
    if (url.includes("/reviews") && method === "GET") return json({ items: [] })
    if (method !== "GET") {
      const deferred = hang()
      posts.push({ deferred, url, body: String(init?.body || "") })
      return deferred.promise
    }
    return json({ items: [], total: 0, page: 1, page_size: 20 })
  }))
  const opened = await open(`/workflows/${consoleId}`)
  await settle()
  return { ...opened, executions, posts }
}

async function show(seen: Awaited<ReturnType<typeof roundTrip>>, view: unknown) {
  const pending = seen.executions.find((item) => !item.settled)
  if (!pending) throw new Error("没有等待中的执行详情")
  pending.resolve(json(view))
  await settle()
}

async function showOther(seen: Awaited<ReturnType<typeof roundTrip>>) {
  await seen.router.push(`/workflows/${otherConsoleId}`)
  await settle()
  await show(seen, finishView(otherConsoleId, "实例乙"))
}

async function showReturn(seen: Awaited<ReturnType<typeof roundTrip>>, view: unknown) {
  await seen.router.push(`/workflows/${consoleId}`)
  await settle()
  await show(seen, view)
}

async function click(seen: Awaited<ReturnType<typeof roundTrip>>, label: string) {
  await seen.wrapper.findAll("button").find((button) => button.text() === label)!.trigger("click")
  await settle()
}

function valueAt(seen: Awaited<ReturnType<typeof roundTrip>>, index: number) {
  return (seen.wrapper.findAll("textarea")[index].element as HTMLTextAreaElement).value
}

async function mountFinish() {
  const executions: Deferred<Response>[] = []
  const posts: Deferred<Response>[] = []
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes("/api/v1/projects")) return projects()
    if (url.includes("/execution")) {
      if (executions.length >= 2) return json(finishView(otherConsoleId, "旧实例写回"))
      const deferred = hang()
      executions.push(deferred)
      return deferred.promise
    }
    if ((init?.method || "GET") !== "GET") {
      const deferred = hang()
      posts.push(deferred)
      return deferred.promise
    }
    return json({ items: [], total: 0, page: 1, page_size: 20 })
  }))
  const opened = await open(`/workflows/${consoleId}`)
  await settle()
  return { ...opened, executions, posts }
}

async function mountConsole() {
  const executions: Deferred<Response>[] = []
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url.includes("/api/v1/projects")) return projects()
    if (url.includes("/execution")) {
      const deferred = hang()
      executions.push(deferred)
      return deferred.promise
    }
    return json({ items: [], total: 0, page: 1, page_size: 20 })
  }))
  const opened = await open(`/workflows/${consoleId}`)
  await settle()
  return { ...opened, executions }
}

async function archiveIdeas() {
  let lists = 0
  const posts: string[] = []
  const archives: Deferred<Response>[] = []
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes("/api/v1/projects") && !url.includes("/content-ideas")) return projects()
    if (url.match(/\/projects\/[^/]+\/content-ideas/)) {
      lists += 1
      return json({
        items: [idea("idea-a", "project-1", "选题甲"), idea("idea-b", "project-1", "选题乙")],
        total: 2,
        page: 1,
        page_size: 20,
      })
    }
    const loaded = url.match(/\/content-ideas\/([^/]+)$/)
    if (loaded && (init?.method || "GET") === "GET") {
      const id = loaded[1]
      return json(idea(id, "project-1", id === "idea-a" ? "选题甲" : "选题乙"))
    }
    const archived = url.match(/\/content-ideas\/([^/]+)\/archive/)
    if (archived) {
      posts.push(archived[1])
      const deferred = hang()
      archives.push(deferred)
      return deferred.promise
    }
    return json({ items: [], total: 0, page: 1, page_size: 20 })
  }))
  const opened = await open("/ideas")
  await settle()
  await opened.wrapper.findAll("button").find((button) => button.text() === "归档选题")!.trigger("click")
  await opened.wrapper.get(".dialog button.danger").trigger("click")
  await settle()
  return { ...opened, get lists() { return lists }, posts, archives }
}
