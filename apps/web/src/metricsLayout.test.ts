import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"
import { resetProjectSelection } from "./state/projects"
import "./style.css"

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

describe("metrics layout", () => {
  it("sizes the metrics grid from the cards on the page", () => {
    const css = Array.from(document.styleSheets)
      .flatMap((sheet) => Array.from(sheet.cssRules).map((rule) => rule.cssText))
      .join("\n")
    expect(css).toContain("repeat(auto-fit, minmax(min(100%, 14rem), 1fr))")
    expect(css).not.toContain("repeat(4, minmax(0, 1fr))")
  })

  it("keeps four dashboard cards and three console cards in the shared metrics grid", async () => {
    resetProjectSelection()
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes("/api/v1/projects") && !url.includes("/content-ideas") && !url.includes("/assets")) {
        return json({
          items: [{
            id: "project-1",
            workspace_id: "ws-1",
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
      if (url.includes("/execution")) {
        return json({
          instance_id: "11111111-1111-1111-1111-111111111111",
          instance_status: "running",
          project_id: "project-1",
          project_title: "真实项目",
          idea_title: "选题甲",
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
        })
      }
      if (url.includes("/workflow-instances")) return json({ items: [], total: 0, page: 1, page_size: 100 })
      if (url.includes("/artifact-versions")) return json({ items: [], total: 0, page: 1, page_size: 20 })
      if (url.includes("/assets")) return json({ items: [], total: 0, page: 1, page_size: 1 })
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    }))
    const dashboard = await open("/dashboard")
    expect(dashboard.findAll(".metrics .metric")).toHaveLength(4)
    dashboard.unmount()

    const consolePage = await open("/workflows/11111111-1111-1111-1111-111111111111")
    await flushPromises()
    expect(consolePage.findAll(".metrics .metric")).toHaveLength(3)
    expect(consolePage.text()).toContain("实例状态")
    consolePage.unmount()
    vi.unstubAllGlobals()
  })
})
