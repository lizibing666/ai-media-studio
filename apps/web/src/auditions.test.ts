import { flushPromises, mount } from "@vue/test-utils"
import { afterEach, describe, expect, it, vi } from "vitest"
import { createMemoryHistory, createRouter } from "vue-router"
import App from "./App.vue"
import { routes } from "./router"

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  })
}

const statusPayload = {
  text: "个人工作室做内容，最怕的不是没灵感，是流程不清楚。",
  character_count: 24,
  paid_calls_allowed: false,
  providers: [
    {
      provider: "aliyun-cosyvoice",
      configured: false,
      allowed: false,
      remaining: null,
      unit: "characters",
      reason: "阿里云 CosyVoice 未配置完整。",
      billing_mode: "unknown",
    },
    {
      provider: "volcengine",
      configured: false,
      allowed: false,
      remaining: null,
      unit: "characters",
      reason: "火山引擎语音 API Key 未配置。",
      billing_mode: "unknown",
    },
    {
      provider: "elevenlabs",
      configured: false,
      allowed: false,
      remaining: null,
      unit: "characters",
      reason: "ElevenLabs API Key 未配置。",
      billing_mode: "unknown",
    },
  ],
}

const catalogPayload = {
  content_kind: "knowledge",
  text: statusPayload.text,
  character_count: 24,
  manual_override: true,
  recommendations: [
    {
      provider: "aliyun-cosyvoice",
      model: "cosyvoice-v3.5-flash",
      speaker: "",
      speed: 1,
      reason: "需要定制音色",
    },
    {
      provider: "volcengine",
      model: "seed-tts-2.0",
      speaker: "zh_male_yuanboxiaoshu_uranus_bigtts",
      speed: 1,
      reason: "渊博小叔",
    },
    {
      provider: "elevenlabs",
      model: "eleven_v4",
      speaker: "",
      speed: 1,
      reason: "账号男声",
    },
  ],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

async function open() {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push("/voice-auditions")
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  for (let i = 0; i < 12; i += 1) await flushPromises()
  return wrapper
}

describe("voice auditions", () => {
  it("shows skip reasons and does not invent vendor audio", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes("/voice-auditions/status")) return json(statusPayload)
        if (url.includes("/voice-auditions/catalog")) return json(catalogPayload)
        if (url.includes("/voice-auditions/latest")) {
          return json({ detail: { code: "voice_audition_not_found", message: "none" } }, 404)
        }
        if (url.includes("/projects")) return json({ items: [], total: 0, page: 1, page_size: 100 })
        return json({ items: [], total: 0, page: 1, page_size: 20 })
      }),
    )
    const wrapper = await open()
    expect(wrapper.text()).toContain("同一段 P-01 中文旁白")
    expect(wrapper.text()).toContain("阿里云 CosyVoice 未配置完整")
    expect(wrapper.text()).toContain("未试听")
    expect(wrapper.text()).not.toContain("测试音频已生成")
    expect(wrapper.find("audio").exists()).toBe(false)
  })

  it("reloads director voices when the content kind changes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes("/voice-auditions/status")) return json(statusPayload)
        if (url.includes("content_kind=documentary")) {
          return json({
            ...catalogPayload,
            content_kind: "documentary",
            recommendations: catalogPayload.recommendations.map((item) =>
              item.provider === "volcengine"
                ? { ...item, speaker: "zh_male_ruyayichen_uranus_bigtts", speed: 0.95, reason: "儒雅逸辰" }
                : item,
            ),
          })
        }
        if (url.includes("/voice-auditions/catalog")) return json(catalogPayload)
        if (url.includes("/voice-auditions/latest")) {
          return json({ detail: { code: "voice_audition_not_found", message: "none" } }, 404)
        }
        if (url.includes("/projects")) return json({ items: [], total: 0, page: 1, page_size: 100 })
        return json({ items: [], total: 0, page: 1, page_size: 20 })
      }),
    )
    const wrapper = await open()
    const select = wrapper.findAll("select").find((item) => item.text().includes("纪录片"))
    expect(select).toBeTruthy()
    await select!.setValue("documentary")
    await flushPromises()
    for (let i = 0; i < 8; i += 1) await flushPromises()
    expect(wrapper.text()).toContain("儒雅逸辰")
    const speakers = wrapper.findAll("input[type='text']").map((item) => (item.element as HTMLInputElement).value)
    expect(speakers).toContain("zh_male_ruyayichen_uranus_bigtts")
  })
})
