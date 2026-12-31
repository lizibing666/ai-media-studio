import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { apiBaseUrl } from "./api/client"
import { routes } from "./router"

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

describe("studio console", () => {
  it("keeps the API client pointed at the local backend by default", () => {
    expect(apiBaseUrl()).toBe("http://127.0.0.1:8000")
  })

  it("loads the dashboard from the API and does not show sample tasks", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/projects")) {
        return json({
          items: [
            {
              id: "project-1",
              workspace_id: "ws-1",
              slug: "notes",
              title: "真实项目",
              summary: null,
              status: "active",
              created_at: "2026-12-18T00:00:00Z",
              updated_at: "2026-12-18T00:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 100,
        })
      }
      if (url.includes("/workflow-instances") && url.includes("status=succeeded")) {
        return json({ items: [], total: 4, page: 1, page_size: 1 })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 4, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      if (url.includes("/content-ideas")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      return json({ items: [], total: 0, page: 1, page_size: 100 })
    }))
    const wrapper = await open("/")
    expect(wrapper.text()).toContain("真实项目")
    expect(wrapper.text()).toContain("4")
    expect(wrapper.text()).toContain("未接入")
    expect(wrapper.text()).not.toContain("模拟数据")
    expect(wrapper.text()).not.toContain("SAMPLE-01")
    expect(wrapper.text()).toContain("个人工作室")
    vi.unstubAllGlobals()
  })

  it("shows an empty asset list instead of invented files", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/projects")) {
        return json({
          items: [
            {
              id: "project-1",
              workspace_id: "ws-1",
              slug: "notes",
              title: "真实项目",
              summary: null,
              status: "active",
              created_at: "2026-12-18T00:00:00Z",
              updated_at: "2026-12-18T00:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 100,
        })
      }
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const wrapper = await open("/assets")
    expect(wrapper.text()).toContain("没有素材记录")
    expect(wrapper.text()).not.toContain("示例文件")
    vi.unstubAllGlobals()
  })

  it("keeps settings free of provider configuration", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes("/ai/voice-status")) {
          return json({ configured: false, provider: "", model: "", speaker: "" })
        }
        return json({ items: [], total: 0, page: 1, page_size: 100 })
      }),
    )
    const wrapper = await open("/settings")
    expect(wrapper.text()).toContain("尚未建设")
    expect(wrapper.text()).toContain("项目归档")
    expect(wrapper.text()).toContain("模型供应商")
    expect(wrapper.text()).toContain("配音尚未配置")
    expect(wrapper.text()).not.toContain("已连接")
    expect(wrapper.text()).not.toContain("replace-with-local-secret")
    vi.unstubAllGlobals()
  })
})
