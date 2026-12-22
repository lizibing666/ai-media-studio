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

async function open(path: string) {
  const opened = await openWithRouter(path)
  return opened.wrapper
}

async function openWithRouter(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  for (let i = 0; i < 12; i += 1) await flushPromises()
  return { wrapper, router }
}

async function settle() {
  for (let i = 0; i < 12; i += 1) await flushPromises()
}

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const deferred = {
    resolve(value: T) {
      resolve(value)
    },
    reject(reason?: unknown) {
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
    brief: null,
    status: "active" as const,
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
  }
}

function submitted(id: string, title: string, projectId: string, ideaId: string) {
  return {
    id,
    project_id: projectId,
    content_idea_id: ideaId,
    version: 1,
    artifact_type: "script",
    artifact_key: "episode",
    title,
    content_format: "plain_text",
    body: title,
    status: "submitted" as const,
    parent_version_id: null,
    producing_step_run_id: null,
    created_at: "2026-12-21T00:00:00Z",
    updated_at: "2026-12-21T00:00:00Z",
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  resetProjectSelection()
})

describe("review deep links", () => {
  it("locates an artifact that is not on the first artifact page", async () => {
    resetProjectSelection()
    const target = submitted("art-target", "第二页成果", "project-1", "idea-1")
    const first = submitted("art-first", "第一条成果", "project-1", "idea-1")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-target") && !url.includes("/reviews")) return json(target)
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/content-ideas?") || url.endsWith("/content-ideas") || url.includes("/content-ideas?page=")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") return json({ items: [target], total: 101, page: 2, page_size: 100 })
        return json({ items: [first], total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/reviews?project=project-1&artifact=art-target")
    expect(wrapper.get("h2").text()).toContain("第二页成果")
    expect(wrapper.get("article.panel h2").text()).toBe("第二页成果")
  })

  it("locates an artifact whose idea is not in the first 100 ideas", async () => {
    resetProjectSelection()
    const firstIdeas = Array.from({ length: 100 }, (_, index) => idea(`idea-${index + 1}`, "project-1", `选题${index + 1}`))
    const lateIdea = idea("idea-101", "project-1", "后页选题")
    const first = submitted("art-first", "第一条成果", "project-1", "idea-1")
    const target = submitted("art-late", "后页选题成果", "project-1", "idea-101")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-late") && !url.includes("/reviews")) return json(target)
      if (url.includes("/content-ideas/idea-101") && !url.includes("/artifact-versions")) {
        return json(lateIdea)
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") return json({ items: [lateIdea], total: 101, page: 2, page_size: 100 })
        return json({ items: firstIdeas, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-101/artifact-versions")) {
        return json({ items: [target], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/reviews?project=project-1&artifact=art-late")
    expect(wrapper.get("h2").text()).toContain("后页选题成果")
    expect(wrapper.text()).toContain("后页选题")
    expect(wrapper.get("article.panel h2").text()).toBe("后页选题成果")
  })

  it("locates a project that is not on the first project page", async () => {
    resetProjectSelection()
    const listed = Array.from({ length: 100 }, (_, index) => project(`project-${index + 1}`, `项目${index + 1}`))
    const targetProject = project("project-late", "后页项目")
    const target = submitted("art-late-project", "后页项目成果", "project-late", "idea-late")
    const other = submitted("art-other", "第一页成果", "project-1", "idea-1")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-late") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(targetProject)
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: listed, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-late-project") && !url.includes("/reviews")) return json(target)
      if (url.includes("/content-ideas/idea-late") && !url.includes("/artifact-versions")) {
        return json(idea("idea-late", "project-late", "后页选题"))
      }
      if (url.includes("/projects/project-late/content-ideas")) {
        return json({ items: [idea("idea-late", "project-late", "后页选题")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-late/artifact-versions")) {
        return json({ items: [target], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [other], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/reviews?project=project-late&artifact=art-late-project")
    expect(wrapper.get("h2").text()).toContain("后页项目成果")
    expect(wrapper.text()).toContain("后页项目")
    expect(wrapper.get("article.panel h2").text()).toBe("后页项目成果")
  })

  it("does not open another artifact when the deep-link target is missing", async () => {
    resetProjectSelection()
    const first = submitted("art-first", "第一条成果", "project-1", "idea-1")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/missing-art") && !url.includes("/reviews")) {
        return json({ detail: { code: "artifact_version_not_found", message: "Artifact version not found." } }, 404)
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/reviews?project=project-1&artifact=missing-art")
    expect(wrapper.text()).toContain("Artifact version not found.")
    expect(wrapper.text()).toContain("返回工作台")
    expect(wrapper.text()).not.toContain("第一条成果")
    expect(wrapper.find("h2").exists()).toBe(false)
  })

  it("keeps a user project switch after opening a deep link", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目乙成果", "project-2", "idea-2")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) return json({ items: [first], total: 1, page: 1, page_size: 100 })
      if (url.includes("/idea-2/artifact-versions")) return json({ items: [second], total: 1, page: 1, page_size: 100 })
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    await wrapper.get(".toolbar select").setValue("project-2")
    await settle()
    expect(wrapper.get(".toolbar select").element).toHaveProperty("value", "project-2")
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    expect(wrapper.text()).not.toContain("项目甲成果")
    expect(String(router.currentRoute.value.query.project)).toBe("project-2")
    expect(router.currentRoute.value.query.artifact).toBeUndefined()
  })

  it("restores deep-link targeting across direct open, back, and forward", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目乙成果", "project-2", "idea-2")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) return json({ items: [first], total: 1, page: 1, page_size: 100 })
      if (url.includes("/idea-2/artifact-versions")) return json({ items: [second], total: 1, page: 1, page_size: 100 })
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const direct = await open("/reviews?project=project-1&artifact=art-1")
    expect(direct.get("article.panel h2").text()).toBe("项目甲成果")
    direct.unmount()

    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1")
    await wrapper.get(".toolbar select").setValue("project-2")
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    router.back()
    await settle()
    expect(String(router.currentRoute.value.query.project)).toBe("project-1")
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-1")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    router.forward()
    await settle()
    expect(String(router.currentRoute.value.query.project)).toBe("project-2")
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
  })

  it("does not let a stale queue response overwrite the current partial marker", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目乙成果", "project-2", "idea-2")
    const staleIdeas = defer<Response>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/projects/project-1/content-ideas")) return staleIdeas.promise
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) return json({ items: [first], total: 1, page: 1, page_size: 100 })
      if (url.includes("/idea-2/artifact-versions")) return json({ items: [second], total: 1, page: 1, page_size: 100 })
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await openWithRouter("/reviews?project=project-1")
    await wrapper.get("header select").setValue("project-2")
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    expect(wrapper.text()).not.toContain("还有未加载的数据")
    staleIdeas.resolve(json({
      items: [idea("idea-1", "project-1", "选题甲")],
      total: 101,
      page: 1,
      page_size: 100,
    }))
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    expect(wrapper.text()).not.toContain("还有未加载的数据")
    expect(wrapper.text()).not.toContain("项目甲成果")
  })

  it("clears the consumed artifact query after a successful deep-link review", async () => {
    resetProjectSelection()
    const target = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const remaining = submitted("art-keep", "剩余成果", "project-1", "idea-1")
    let reviewed = false
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) {
        return json(reviewed ? { ...target, status: "accepted" } : target)
      }
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") {
        reviewed = true
        return json({
          id: "review-1",
          artifact_version_id: "art-1",
          decision: "approve",
          comment: null,
          created_at: "2026-12-22T00:00:00Z",
        })
      }
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        const items = reviewed ? [remaining] : [target, remaining]
        return json({ items, total: items.length, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1&from=queue")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    await wrapper.get("button.primary").trigger("click")
    await settle()
    expect(wrapper.text()).not.toContain("指定成果当前不是待审核状态")
    expect(wrapper.get("article.panel h2").text()).toBe("剩余成果")
    expect(String(router.currentRoute.value.query.project)).toBe("project-1")
    expect(router.currentRoute.value.query.artifact).toBeUndefined()
    expect(String(router.currentRoute.value.query.from)).toBe("queue")
    const nextPath = router.currentRoute.value.fullPath
    wrapper.unmount()
    const refreshed = await openWithRouter(nextPath)
    expect(refreshed.wrapper.text()).not.toContain("指定成果当前不是待审核状态")
    expect(refreshed.wrapper.get("article.panel h2").text()).toBe("剩余成果")
    expect(String(refreshed.router.currentRoute.value.query.project)).toBe("project-1")
    expect(refreshed.router.currentRoute.value.query.artifact).toBeUndefined()
    expect(String(refreshed.router.currentRoute.value.query.from)).toBe("queue")
  })

  it("does not let a stale review success clear a newer project or artifact query", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const secondOnFirst = submitted("art-2", "项目甲另一成果", "project-1", "idea-1")
    const second = submitted("art-b", "项目乙成果", "project-2", "idea-2")
    const staleReview = defer<Response>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) return json(secondOnFirst)
      if (url.includes("/artifact-versions/art-b") && !url.includes("/reviews")) return json(second)
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") return staleReview.promise
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/content-ideas/idea-2") && !url.includes("/artifact-versions")) {
        return json(idea("idea-2", "project-2", "选题乙"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first, secondOnFirst], total: 2, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-2/artifact-versions")) {
        return json({ items: [second], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))

    const switched = await openWithRouter("/reviews?project=project-1&artifact=art-1&from=queue")
    expect(switched.wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    await switched.wrapper.get("button.primary").trigger("click")
    await settle()
    await switched.wrapper.get(".toolbar select").setValue("project-2")
    await settle()
    expect(String(switched.router.currentRoute.value.query.project)).toBe("project-2")
    staleReview.resolve(json({
      id: "review-old",
      artifact_version_id: "art-1",
      decision: "approve",
      comment: null,
      created_at: "2026-12-22T00:00:00Z",
    }))
    await settle()
    expect(String(switched.router.currentRoute.value.query.project)).toBe("project-2")
    expect(switched.router.currentRoute.value.query.artifact).toBeUndefined()
    expect(switched.wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    switched.wrapper.unmount()

    resetProjectSelection()
    const staleArtifactReview = defer<Response>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) return json(secondOnFirst)
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") return staleArtifactReview.promise
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first, secondOnFirst], total: 2, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const newer = await openWithRouter("/reviews?project=project-1&artifact=art-1&from=queue")
    await newer.wrapper.get("button.primary").trigger("click")
    await settle()
    await newer.router.push("/reviews?project=project-1&artifact=art-2&from=queue")
    await settle()
    expect(newer.wrapper.get("article.panel h2").text()).toBe("项目甲另一成果")
    staleArtifactReview.resolve(json({
      id: "review-old-2",
      artifact_version_id: "art-1",
      decision: "approve",
      comment: null,
      created_at: "2026-12-22T00:00:00Z",
    }))
    await settle()
    expect(String(newer.router.currentRoute.value.query.project)).toBe("project-1")
    expect(String(newer.router.currentRoute.value.query.artifact)).toBe("art-2")
    expect(String(newer.router.currentRoute.value.query.from)).toBe("queue")
    expect(newer.wrapper.get("article.panel h2").text()).toBe("项目甲另一成果")
  })

  it("does not keep an old project notice after switching projects", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目乙成果", "project-2", "idea-2")
    const staleHistory = defer<Response>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/artifact-versions/art-1/reviews")) return staleHistory.promise
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) return json({ items: [first], total: 1, page: 1, page_size: 100 })
      if (url.includes("/idea-2/artifact-versions")) return json({ items: [second], total: 1, page: 1, page_size: 100 })
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await openWithRouter("/reviews?project=project-1")
    await wrapper.get("header select").setValue("project-2")
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    staleHistory.reject(new Error("history failed"))
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    expect(wrapper.text()).not.toContain("网络异常，已清除当前页面上的旧数据。")
  })

  it("clears a project-local validation notice when the project changes", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目乙成果", "project-2", "idea-2")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects/project-2") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-2", "项目乙"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [project("project-1", "项目甲"), project("project-2", "项目乙")],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/projects/project-2/content-ideas")) {
        return json({ items: [idea("idea-2", "project-2", "选题乙")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) return json({ items: [first], total: 1, page: 1, page_size: 100 })
      if (url.includes("/idea-2/artifact-versions")) return json({ items: [second], total: 1, page: 1, page_size: 100 })
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper } = await openWithRouter("/reviews?project=project-1")
    await wrapper.findAll("button").find((button) => button.text() === "要求修改")!.trigger("click")
    await settle()
    expect(wrapper.text()).toContain("要求修改时必须填写意见。")
    await wrapper.get(".toolbar select").setValue("project-2")
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目乙成果")
    expect(wrapper.text()).not.toContain("要求修改时必须填写意见。")
  })

  it("refreshes the current queue after reviewing another item from a deep-link page", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目甲另一成果", "project-1", "idea-1")
    let reviewedSecond = false
    let queueLoads = 0
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) {
        return json(reviewedSecond ? { ...second, status: "accepted" } : second)
      }
      if (url.includes("/artifact-versions/art-2/reviews") && method === "POST") {
        reviewedSecond = true
        return json({
          id: "review-2",
          artifact_version_id: "art-2",
          decision: "approve",
          comment: null,
          created_at: "2026-12-22T00:00:00Z",
        })
      }
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        queueLoads += 1
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        const items = reviewedSecond ? [first] : [first, second]
        return json({ items, total: items.length, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    await wrapper.findAll("button.linkish")[1].trigger("click")
    await settle()
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲另一成果")
    const loadsBeforeReview = queueLoads
    await wrapper.get("button.primary").trigger("click")
    await settle()
    expect(queueLoads).toBeGreaterThan(loadsBeforeReview)
    expect(wrapper.text()).not.toContain("项目甲另一成果")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    expect(wrapper.text()).toContain("项目甲成果")
    expect(String(router.currentRoute.value.query.project)).toBe("project-1")
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-1")
  })

  it("keeps repeated query parameters when clearing a consumed artifact", async () => {
    resetProjectSelection()
    const target = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const remaining = submitted("art-keep", "剩余成果", "project-1", "idea-1")
    let reviewed = false
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) {
        return json(reviewed ? { ...target, status: "accepted" } : target)
      }
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") {
        reviewed = true
        return json({
          id: "review-1",
          artifact_version_id: "art-1",
          decision: "approve",
          comment: null,
          created_at: "2026-12-22T00:00:00Z",
        })
      }
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        const items = reviewed ? [remaining] : [target, remaining]
        return json({ items, total: items.length, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1&tag=alpha&tag=beta&tag=gamma")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    expect(router.currentRoute.value.query.tag).toEqual(["alpha", "beta", "gamma"])
    await wrapper.get("button.primary").trigger("click")
    await settle()
    expect(String(router.currentRoute.value.query.project)).toBe("project-1")
    expect(router.currentRoute.value.query.artifact).toBeUndefined()
    expect(router.currentRoute.value.query.tag).toEqual(["alpha", "beta", "gamma"])
    expect(wrapper.get("article.panel h2").text()).toBe("剩余成果")
  })

  it("does not refresh or clear the URL when a review request fails", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目甲另一成果", "project-1", "idea-1")
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) return json(second)
      if (url.includes("/artifact-versions/art-2/reviews") && method === "POST") {
        return json({ detail: { code: "review_conflict", message: "审核失败" } }, 409)
      }
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first, second], total: 2, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1&tag=alpha&tag=beta")
    await wrapper.findAll("button.linkish")[1].trigger("click")
    await settle()
    await wrapper.get("button.primary").trigger("click")
    await settle()
    expect(String(router.currentRoute.value.query.project)).toBe("project-1")
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-1")
    expect(router.currentRoute.value.query.tag).toEqual(["alpha", "beta"])
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲另一成果")
    expect(wrapper.text()).toContain("项目甲另一成果")
  })

  it("does not let an older review success displace a newer artifact deep link", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目甲另一成果", "project-1", "idea-1")
    const third = submitted("art-3", "项目甲第三成果", "project-1", "idea-1")
    const staleReview = defer<Response>()
    const lateTarget = defer<Response>()
    let reviewedFirst = false
    let art3Loads = 0
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) {
        return json(reviewedFirst ? { ...first, status: "accepted" } : first)
      }
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) return json(second)
      if (url.includes("/artifact-versions/art-3") && !url.includes("/reviews")) {
        art3Loads += 1
        return lateTarget.promise
      }
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") return staleReview.promise
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        const items = reviewedFirst ? [second, third] : [first, second, third]
        return json({ items, total: items.length, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲成果")
    await wrapper.get("button.primary").trigger("click")
    await settle()
    await router.push("/reviews?project=project-1&artifact=art-3")
    await settle()
    expect(art3Loads).toBeGreaterThan(0)
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-3")
    reviewedFirst = true
    staleReview.resolve(json({
      id: "review-old",
      artifact_version_id: "art-1",
      decision: "approve",
      comment: null,
      created_at: "2026-12-22T00:00:00Z",
    }))
    await settle()
    expect(wrapper.find("h2").exists()).toBe(false)
    lateTarget.resolve(json(third))
    await settle()
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-3")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲第三成果")
    expect(wrapper.text()).not.toContain("项目甲成果")
    expect(wrapper.findAll("button.linkish").map((button) => button.text()).join(" ")).not.toContain("项目甲成果")
  })

  it("does not leak an older review failure into a newer artifact deep link", async () => {
    resetProjectSelection()
    const first = submitted("art-1", "项目甲成果", "project-1", "idea-1")
    const second = submitted("art-2", "项目甲另一成果", "project-1", "idea-1")
    const third = submitted("art-3", "项目甲第三成果", "project-1", "idea-1")
    const staleReview = defer<Response>()
    const lateTarget = defer<Response>()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || "GET"
      if (url.includes("/api/v1/projects/project-1") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json(project("project-1", "项目甲"))
      }
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({ items: [project("project-1", "项目甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/artifact-versions/art-1") && !url.includes("/reviews")) return json(first)
      if (url.includes("/artifact-versions/art-2") && !url.includes("/reviews")) return json(second)
      if (url.includes("/artifact-versions/art-3") && !url.includes("/reviews")) return lateTarget.promise
      if (url.includes("/artifact-versions/art-1/reviews") && method === "POST") return staleReview.promise
      if (url.includes("/content-ideas/idea-1") && !url.includes("/artifact-versions")) {
        return json(idea("idea-1", "project-1", "选题甲"))
      }
      if (url.includes("/projects/project-1/content-ideas")) {
        return json({ items: [idea("idea-1", "project-1", "选题甲")], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/idea-1/artifact-versions")) {
        return json({ items: [first, second, third], total: 3, page: 1, page_size: 100 })
      }
      if (url.includes("/reviews")) return json({ items: [] })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const { wrapper, router } = await openWithRouter("/reviews?project=project-1&artifact=art-1")
    await wrapper.get("button.primary").trigger("click")
    await settle()
    await router.push("/reviews?project=project-1&artifact=art-3")
    await settle()
    staleReview.resolve(json({ detail: { code: "review_conflict", message: "旧审核失败" } }, 409))
    await settle()
    expect(wrapper.text()).not.toContain("旧审核失败")
    expect(wrapper.text()).not.toContain("网络异常，已清除当前页面上的旧数据。")
    lateTarget.resolve(json(third))
    await settle()
    expect(String(router.currentRoute.value.query.artifact)).toBe("art-3")
    expect(wrapper.get("article.panel h2").text()).toBe("项目甲第三成果")
    expect(wrapper.text()).not.toContain("旧审核失败")
    expect(wrapper.text()).not.toContain("网络异常，已清除当前页面上的旧数据。")
    expect(wrapper.find(".notice.alert").exists()).toBe(false)
  })
})
