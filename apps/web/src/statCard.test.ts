import { mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"
import StatCard from "./components/ui/StatCard.vue"

describe("StatCard", () => {
  it("renders ready data", () => {
    const wrapper = mount(StatCard, {
      props: { label: "项目", value: "3", detail: "来自列表总数", state: "ready" },
    })
    expect(wrapper.text()).toContain("项目")
    expect(wrapper.text()).toContain("3")
    expect(wrapper.text()).toContain("来自列表总数")
    expect(wrapper.attributes("data-state")).toBe("ready")
  })

  it("renders loading state", () => {
    const wrapper = mount(StatCard, {
      props: { label: "项目", state: "loading", message: "正在读取…" },
    })
    expect(wrapper.attributes("data-state")).toBe("loading")
    expect(wrapper.attributes("aria-busy")).toBe("true")
    expect(wrapper.text()).toContain("正在读取…")
    expect(wrapper.find(".metric-skeleton").exists()).toBe(true)
    expect(wrapper.find("strong").exists()).toBe(false)
  })

  it("renders error state", () => {
    const wrapper = mount(StatCard, {
      props: { label: "项目", state: "error", message: "读取失败" },
    })
    expect(wrapper.attributes("data-state")).toBe("error")
    expect(wrapper.find("[role='alert']").text()).toContain("读取失败")
    expect(wrapper.find("strong").exists()).toBe(false)
  })

  it("renders empty state", () => {
    const wrapper = mount(StatCard, {
      props: {
        label: "待审核成果",
        state: "empty",
        message: "暂无",
        detail: "当前没有可选项目",
      },
    })
    expect(wrapper.attributes("data-state")).toBe("empty")
    expect(wrapper.text()).toContain("暂无")
    expect(wrapper.text()).toContain("当前没有可选项目")
    expect(wrapper.find("strong").exists()).toBe(false)
  })
})
