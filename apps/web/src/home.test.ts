import { mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"
import HomeView from "./views/HomeView.vue"
import { apiBaseUrl } from "./api/client"
import { studioSnapshot } from "./data/mockStudio"

describe("studio home", () => {
  it("uses explicitly marked sample data", () => {
    const wrapper = mount(HomeView)
    expect(studioSnapshot.source).toBe("mock")
    expect(wrapper.text()).toContain("模拟数据")
    expect(wrapper.text()).toContain("没有连接数据库或 API")
    expect(wrapper.text()).toContain("AI自媒体工作室")
    expect(wrapper.text()).toContain("SAMPLE-01")
  })

  it("keeps the API client pointed at the local backend by default", () => {
    expect(apiBaseUrl()).toBe("http://127.0.0.1:8000")
  })
})
