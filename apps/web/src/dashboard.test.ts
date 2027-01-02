import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"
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
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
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

describe("dashboard workbench", () => {
  it("shows independent metrics and keeps video production unconnected", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances") && url.includes("status=succeeded")) {
        return json({ items: [], total: 2, page: 1, page_size: 1 })
      }
      if (url.includes("/workflow-instances")) {
        return json({
          items: [{
            id: "inst-1",
            status: "succeeded",
            project_id: "project-1",
            project_title: "真实项目",
            content_idea_id: "idea-1",
            idea_title: "选题甲",
            definition_id: "def-1",
            definition_title: "流程甲",
            definition_slug: "flow",
            definition_version: 1,
            created_at: "2026-12-20T00:00:00Z",
            started_at: "2026-12-20T01:00:00Z",
            finished_at: "2026-12-20T02:00:00Z",
            updated_at: "2026-12-20T02:00:00Z",
          }],
          total: 3,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/api/v1/artifact-versions?")) {
        return json({
          items: [{
            id: "art-1",
            project_id: "project-1",
            project_title: "真实项目",
            content_idea_id: "idea-1",
            idea_title: "选题甲",
            version: 1,
            artifact_type: "script",
            artifact_key: "episode",
            title: "待审稿件",
            status: "submitted",
            created_at: "2026-12-21T00:00:00Z",
            updated_at: "2026-12-21T03:00:00Z",
          }],
          total: 1,
          page: 1,
          page_size: 20,
        })
      }
      if (url.includes("/assets")) return json({ items: [], total: 4, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    expect(wrapper.text()).toContain("工作流完成数")
    expect(wrapper.text()).toContain("2")
    expect(wrapper.text()).toContain("待审核数量")
    expect(wrapper.text()).toContain("待审稿件")
    expect(wrapper.text()).toContain("实际成片数量")
    expect(wrapper.text()).toContain("4")
    expect(wrapper.text()).toContain("视频生产数量")
    expect(wrapper.text()).toContain("未接入")
    expect(wrapper.text()).not.toContain("SAMPLE-01")
    expect(wrapper.text()).not.toContain("模拟数据")
    vi.unstubAllGlobals()
  })

  it("keeps the rest of the dashboard when one metric request fails", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances") && url.includes("status=succeeded")) {
        return json({ detail: "失败" }, 500)
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/api/v1/artifact-versions?")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    expect(wrapper.text()).toContain("工作流完成数")
    expect(wrapper.text()).toContain("待审核数量")
    expect(wrapper.text()).toContain("暂无待审核内容")
    expect(wrapper.text()).toContain("视频生产数量")
    expect(wrapper.text()).toContain("未接入")
    expect(wrapper.text()).toContain("真实项目")
    vi.unstubAllGlobals()
  })

  it("opens the create-project modal from the workbench", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    await wrapper.findAll("button").find((button) => button.text() === "新建项目")!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("创建项目")
    expect(wrapper.find(".modal").exists()).toBe(true)
    vi.unstubAllGlobals()
  })

  it("counts film assets across more than 100 projects", async () => {
    resetProjectSelection()
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      ...project,
      id: `project-${index + 1}`,
      slug: `p-${index + 1}`,
      title: `项目${index + 1}`,
    }))
    const last = { ...project, id: "project-101", slug: "p-101", title: "项目101" }
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") return json({ items: [last], total: 101, page: 2, page_size: 100 })
        return json({ items: firstPage, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) {
        const total = url.includes("/projects/project-101/") ? 2 : 1
        return json({ items: [], total, page: 1, page_size: 1 })
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    for (let i = 0; i < 30; i += 1) await flushPromises()
    const film = wrapper.findAll(".metric").find((card) => card.text().includes("实际成片数量"))
    expect(film?.attributes("data-state")).toBe("ready")
    expect(film?.text()).toContain("102")
    expect(film?.text()).not.toContain("只统计已加载项目")
    vi.unstubAllGlobals()
  })

  it("does not present a partial film total when project pagination fails", async () => {
    resetProjectSelection()
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      ...project,
      id: `project-${index + 1}`,
      slug: `p-${index + 1}`,
      title: `项目${index + 1}`,
    }))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") return json({ detail: { code: "failed", message: "第二页项目读取失败" } }, 500)
        return json({ items: firstPage, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances") && url.includes("status=succeeded")) {
        return json({ items: [], total: 7, page: 1, page_size: 1 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 1, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    for (let i = 0; i < 10; i += 1) await flushPromises()
    const film = wrapper.findAll(".metric").find((card) => card.text().includes("实际成片数量"))
    expect(film?.attributes("data-state")).toBe("error")
    expect(film?.text()).toContain("第二页项目读取失败")
    expect(film?.text()).not.toContain("100")
    expect(wrapper.text()).toContain("工作流完成数")
    expect(wrapper.text()).toContain("7")
    vi.unstubAllGlobals()
  })

  it("does not present a partial film total when one project asset request fails", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        return json({
          items: [project, { ...project, id: "project-2", slug: "two", title: "项目乙" }],
          total: 2,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/projects/project-2/assets")) {
        return json({ detail: { code: "failed", message: "项目乙成片读取失败" } }, 500)
      }
      if (url.includes("/assets")) return json({ items: [], total: 5, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    for (let i = 0; i < 10; i += 1) await flushPromises()
    const film = wrapper.findAll(".metric").find((card) => card.text().includes("实际成片数量"))
    expect(film?.attributes("data-state")).toBe("error")
    expect(film?.text()).toContain("项目乙成片读取失败")
    expect(film?.find("strong").exists()).toBe(false)
    vi.unstubAllGlobals()
  })

  it("does not present a film total when project pagination drifts", async () => {
    resetProjectSelection()
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      ...project,
      id: `project-${index + 1}`,
      slug: `p-${index + 1}`,
      title: `项目${index + 1}`,
    }))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") {
          return json({
            items: [{ ...project, id: "project-100", slug: "p-100", title: "项目100" }, { ...project, id: "project-101", slug: "p-101", title: "项目101" }],
            total: 101,
            page: 2,
            page_size: 100,
          })
        }
        return json({ items: firstPage, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 1, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    for (let i = 0; i < 10; i += 1) await flushPromises()
    const film = wrapper.findAll(".metric").find((card) => card.text().includes("实际成片数量"))
    expect(film?.attributes("data-state")).toBe("error")
    expect(film?.text()).toContain("项目分页出现重复项目")
    expect(film?.find("strong").exists()).toBe(false)
    vi.unstubAllGlobals()
  })

  it("does not present a film total when project total changes during pagination", async () => {
    resetProjectSelection()
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      ...project,
      id: `project-${index + 1}`,
      slug: `p-${index + 1}`,
      title: `项目${index + 1}`,
    }))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/assets") && !url.includes("/content-ideas")) {
        const page = new URL(url, "http://local.test").searchParams.get("page") || "1"
        if (page === "2") {
          return json({
            items: [{ ...project, id: "project-101", slug: "p-101", title: "项目101" }],
            total: 102,
            page: 2,
            page_size: 100,
          })
        }
        return json({ items: firstPage, total: 101, page: 1, page_size: 100 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 1, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/dashboard")
    for (let i = 0; i < 10; i += 1) await flushPromises()
    const film = wrapper.findAll(".metric").find((card) => card.text().includes("实际成片数量"))
    expect(film?.attributes("data-state")).toBe("error")
    expect(film?.text()).toContain("项目总数在分页过程中发生变化")
    expect(film?.find("strong").exists()).toBe(false)
    vi.unstubAllGlobals()
  })
})
