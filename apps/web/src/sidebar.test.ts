import { flushPromises, mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import Sidebar from "./components/shell/Sidebar.vue"
import { routes } from "./router"

async function open(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(Sidebar, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe("sidebar", () => {
  it("shows only the four daily entries by default", async () => {
    const wrapper = await open("/ops")
    const labels = wrapper.findAll(".nav-link").map((l) => l.text().replace(/\s+/g, ""))
    expect(labels).toEqual([
      "运营驾驶舱",
      "选题中心",
      "视频生产（发布）",
      "数据（双平台）",
      "高级/更多▸",
    ])
    expect(wrapper.text()).not.toContain("审核中心")
  })

  it("expands advanced entries on toggle, routes kept", async () => {
    const wrapper = await open("/ops")
    await wrapper.find(".nav-toggle").trigger("click")
    const hrefs = wrapper.findAll("a.nav-link").map((l) => l.attributes("href"))
    for (const to of ["/dashboard", "/artifacts", "/shots", "/workflows", "/reviews", "/assets", "/settings"]) {
      expect(hrefs).toContain(to)
    }
  })

  it("auto-expands when already on an advanced page", async () => {
    const wrapper = await open("/reviews")
    expect(wrapper.text()).toContain("审核中心")
    expect(wrapper.find(".nav-toggle").attributes("aria-expanded")).toBe("true")
  })
})
