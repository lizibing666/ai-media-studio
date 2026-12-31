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
      speaker: "multi_male_taocheng_v3_uranus_bigtts",
      speaker_name: "小天 3.0",
      speed: 1,
      reason: "默认音色为官方文档确认的小天 3.0。",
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
    expect(wrapper.text()).toContain("供应商 火山引擎 seed-tts-2.0")
    expect(wrapper.text()).toContain("模型 seed-tts-2.0")
    expect(wrapper.text()).toContain("音色 小天 3.0（multi_male_taocheng_v3_uranus_bigtts）")
    expect(wrapper.text()).toContain("未试听")
    expect(wrapper.text()).toContain("同一段旁白对比试听")
    expect(wrapper.text()).not.toContain("测试音频已生成")
    expect(wrapper.find("audio").exists()).toBe(false)
  })

  it("plays only real provider audio and can switch vendors on the same narration", async () => {
    const latest = {
      id: "11111111-1111-1111-1111-111111111111",
      created_at: "2026-12-31T00:00:00Z",
      content_kind: "knowledge",
      text: statusPayload.text,
      character_count: 24,
      source: "p01-voiceover",
      notes: "",
      scores: {},
      clips: [
        {
          provider: "aliyun-cosyvoice",
          model: "cosyvoice-v3.5-flash",
          speaker: "",
          speed: 1,
          generated_at: null,
          elapsed_ms: null,
          duration_ms: null,
          byte_size: null,
          cost_cny: null,
          cost_note: "",
          quota_reason: "skip aliyun",
          remaining_quota: null,
          status: "skipped",
          skip_reason: "阿里云无法确认免费额度",
          real_provider_audio: false,
          audio_path: null,
        },
        {
          provider: "volcengine",
          model: "seed-tts-2.0",
          speaker: "zh_male_taocheng_uranus_bigtts",
          speaker_name: "小天 2.0",
          speed: 1,
          generated_at: "2026-12-31T00:00:00Z",
          elapsed_ms: 1200,
          duration_ms: 45000,
          byte_size: 2048,
          cost_cny: 0,
          cost_note: "free",
          quota_reason: "free",
          remaining_quota: 1000,
          status: "generated",
          skip_reason: "",
          real_provider_audio: true,
          audio_path: "/api/v1/voice-auditions/11111111-1111-1111-1111-111111111111/clips/volcengine",
        },
        {
          provider: "elevenlabs",
          model: "eleven_v4",
          speaker: "",
          speed: 1,
          generated_at: null,
          elapsed_ms: null,
          duration_ms: null,
          byte_size: null,
          cost_cny: null,
          cost_note: "",
          quota_reason: "skip eleven",
          remaining_quota: null,
          status: "generated",
          skip_reason: "模拟音频不得播放",
          real_provider_audio: false,
          audio_path: "/api/v1/voice-auditions/11111111-1111-1111-1111-111111111111/clips/elevenlabs",
        },
      ],
    }
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes("/voice-auditions/status")) return json(statusPayload)
        if (url.includes("/voice-auditions/catalog")) return json(catalogPayload)
        if (url.includes("/voice-auditions/latest")) return json(latest)
        if (url.includes("/projects")) return json({ items: [], total: 0, page: 1, page_size: 100 })
        return json({ items: [], total: 0, page: 1, page_size: 20 })
      }),
    )
    const wrapper = await open()
    expect(wrapper.text()).toContain("真实音频")
    expect(wrapper.text()).toContain("生成状态 已生成")
    expect(wrapper.text()).toContain("音色 小天 2.0（zh_male_taocheng_uranus_bigtts）")
    expect(wrapper.findAll("audio")).toHaveLength(2)
    const switcher = wrapper.findAll("button").find((item) => item.text().includes("阿里云 CosyVoice"))
    expect(switcher).toBeTruthy()
    await switcher!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("未试听：阿里云无法确认免费额度")
    const eleven = wrapper.findAll("button").find((item) => item.text().includes("ElevenLabs"))
    await eleven!.trigger("click")
    await flushPromises()
    expect(wrapper.text()).toContain("未试听：模拟音频不得播放")
    expect(wrapper.findAll("audio")).toHaveLength(1)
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
                ? {
                    ...item,
                    speaker: "multi_male_taocheng_v3_uranus_bigtts",
                    speaker_name: "小天 3.0",
                    speed: 0.95,
                    reason: "默认音色为官方文档确认的小天 3.0。",
                  }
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
    expect(wrapper.text()).toContain("小天 3.0")
    const speakers = wrapper.findAll("input[type='text']").map((item) => (item.element as HTMLInputElement).value)
    expect(speakers).toContain("multi_male_taocheng_v3_uranus_bigtts")
  })
})
