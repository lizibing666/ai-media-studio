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
  it("shows only the cockpit entry, no topic/publish or advanced menu", async () => {
    const wrapper = await open("/ops")
    const labels = wrapper.findAll(".nav-link").map((l) => l.text().replace(/\s+/g, ""))
    expect(labels).toEqual(["运营驾驶舱"])
    expect(wrapper.text()).not.toContain("高级")
    expect(wrapper.text()).not.toContain("审核中心")
  })

  it("advanced routes still exist for direct access", () => {
    const paths = routes.map((r) => r.path)
    for (const to of ["/ideas", "/productions", "/dashboard", "/artifacts", "/shots", "/workflows", "/reviews", "/assets", "/settings"]) {
      expect(paths).toContain(to)
    }
  })
})
