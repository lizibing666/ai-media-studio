import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"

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
  title: "晨雾码头",
  brief: "清晨",
  status: "active",
  created_at: "2026-12-18T00:00:00Z",
  updated_at: "2026-12-18T00:00:00Z",
}

async function openIdeas(fetchImpl: typeof fetch) {
  vi.stubGlobal("fetch", fetchImpl)
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push("/ideas")
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe("idea script generation", () => {
  it("does not pretend a script exists when the adapter is unconfigured", async () => {
    const wrapper = await openIdeas(vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/ai/status")) return json({ configured: false, provider: "", model: "" })
      if (url.includes("/projects") && !url.includes("content-ideas")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas/idea-1")) return json(idea)
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 20 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }) as typeof fetch)
    expect(wrapper.text()).toContain("模型适配层尚未配置")
    expect(wrapper.text()).not.toContain("已保存脚本草稿")
    const generate = wrapper.findAll("button").find((button) => button.text() === "生成脚本草稿")
    expect(generate?.attributes("disabled")).toBeDefined()
    vi.unstubAllGlobals()
  })

  it("shows the saved draft only after the generate API succeeds", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes("/ai/status")) return json({ configured: true, provider: "local-stub", model: "stub-model" })
      if (url.includes("/scripts/generate")) {
        expect(init?.method).toBe("POST")
        return json({
          id: "script-1",
          content_idea_id: "idea-1",
          version: 1,
          artifact_type: "script",
          artifact_key: "generated-script",
          title: "晨雾码头 脚本",
          body: "# 晨雾码头",
          status: "draft",
        }, 201)
      }
      if (url.includes("/projects") && !url.includes("content-ideas")) {
        return json({ items: [project], total: 1, page: 1, page_size: 100 })
      }
      if (url.includes("/content-ideas/idea-1")) return json(idea)
      if (url.includes("/content-ideas")) return json({ items: [idea], total: 1, page: 1, page_size: 20 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    const wrapper = await openIdeas(fetchMock as typeof fetch)
    const generate = wrapper.findAll("form").find((form) => form.text().includes("生成脚本草稿"))
    expect(generate).toBeTruthy()
    await generate!.trigger("submit")
    await flushPromises()
    expect(wrapper.text()).toContain("已保存脚本草稿 v1")
    expect(wrapper.text()).toContain("不会自动通过")
    expect(wrapper.text()).toContain("查看刚生成的脚本")
    vi.unstubAllGlobals()
  })
})
