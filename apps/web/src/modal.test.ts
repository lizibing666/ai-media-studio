import { mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"
import ConfirmDialog from "./components/ui/ConfirmDialog.vue"
import Modal from "./components/ui/Modal.vue"
import UiButton from "./components/ui/UiButton.vue"

describe("Modal and ConfirmDialog", () => {
  it("hides modal when closed", () => {
    const wrapper = mount(Modal, {
      props: { open: false, title: "示例" },
      slots: { default: "<p>内容</p>" },
    })
    expect(wrapper.find(".modal-backdrop").exists()).toBe(false)
  })

  it("shows modal content and emits close on backdrop", async () => {
    const wrapper = mount(Modal, {
      props: { open: true, title: "示例弹窗" },
      slots: {
        default: "<p>正文</p>",
        actions: "<button type='button'>确定</button>",
      },
    })
    expect(wrapper.text()).toContain("示例弹窗")
    expect(wrapper.text()).toContain("正文")
    await wrapper.find(".modal-backdrop").trigger("click")
    expect(wrapper.emitted("close")).toBeTruthy()
  })

  it("keeps confirm dialog reusable through Modal", async () => {
    const wrapper = mount(ConfirmDialog, {
      props: { open: true, title: "归档项目", message: "确定归档？", confirmLabel: "归档" },
    })
    expect(wrapper.text()).toContain("归档项目")
    expect(wrapper.text()).toContain("确定归档？")
    await wrapper.get("button.danger").trigger("click")
    expect(wrapper.emitted("confirm")).toBeTruthy()
  })
})

describe("UiButton", () => {
  it("applies primary and danger variants", () => {
    const primary = mount(UiButton, { props: { variant: "primary" }, slots: { default: "保存" } })
    const danger = mount(UiButton, { props: { variant: "danger" }, slots: { default: "删除" } })
    expect(primary.classes()).toContain("primary")
    expect(danger.classes()).toContain("danger")
    expect(primary.text()).toBe("保存")
  })
})
