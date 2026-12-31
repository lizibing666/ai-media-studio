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

async function openSettings() {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push("/settings")
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe("settings voice status", () => {
  it("shows local macOS speech without asking for a key", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes("/ai/voice-status")) {
          return json({ configured: true, provider: "macos-say", model: "say", speaker: "Tingting" })
        }
        if (url.includes("/projects")) {
          return json({ items: [], total: 0, page: 1, page_size: 100 })
        }
        return json({ items: [], total: 0, page: 1, page_size: 20 })
      }),
    )
    const wrapper = await openSettings()
    expect(wrapper.text()).toContain("配音已配置")
    expect(wrapper.text()).toContain("macos-say")
    expect(wrapper.text()).toContain("Tingting")
    expect(wrapper.text()).toContain("本机系统语音")
    expect(wrapper.text()).not.toContain("TTS_API_KEY")
    expect(wrapper.find("input[type='password']").exists()).toBe(false)
    vi.unstubAllGlobals()
  })
})
