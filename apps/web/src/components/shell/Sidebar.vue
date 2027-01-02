<script setup lang="ts">
import { ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"

const route = useRoute()

// 主人日常只管选题审批+发布确认，双平台数据并入驾驶舱（调研方案）。
// 左菜单只留三项，其余收进底部「高级/更多」折叠组，路由保留、功能不删。
const primary = [
  { to: "/ops", label: "运营驾驶舱", exact: true },
  { to: "/ideas", label: "选题" },
  { to: "/productions", label: "发布" },
]

const advanced = [
  { to: "/dashboard", label: "工作台" },
  { to: "/artifacts", label: "内容成果" },
  { to: "/shots", label: "镜头管理" },
  { to: "/workflows", label: "工作流中心" },
  { to: "/reviews", label: "审核中心" },
  { to: "/assets", label: "素材管理" },
  { to: "/settings", label: "系统设置" },
]

const advancedOpen = ref(false)

// 当前就在高级页里时自动展开，免得找不到自己在哪。
watch(
  () => route.path,
  (path) => {
    if (advanced.some((item) => path === item.to || path.startsWith(`${item.to}/`))) {
      advancedOpen.value = true
    }
  },
  { immediate: true },
)

function active(item: { to: string; exact?: boolean }) {
  const [path, hash] = item.to.split("#")
  if (hash) return route.path === path && route.hash === `#${hash}`
  if (item.exact) return route.path === path && !route.hash
  return route.path === path || route.path.startsWith(`${path}/`)
}
</script>

<template>
  <aside class="rail">
    <div class="brand-block">
      <div class="mark">AMS</div>
      <p class="rail-title">AI自媒体工作室</p>
      <p class="rail-en">AI Media Studio</p>
    </div>
    <nav class="nav" aria-label="工作室导航">
      <RouterLink
        v-for="item in primary"
        :key="item.to"
        class="nav-link"
        :class="{ active: active(item) }"
        :to="item.to"
      >
        <span class="nav-dot" aria-hidden="true" />
        {{ item.label }}
      </RouterLink>
      <button
        type="button"
        class="nav-link nav-toggle"
        :aria-expanded="advancedOpen"
        @click="advancedOpen = !advancedOpen"
      >
        <span class="nav-dot" aria-hidden="true" />
        高级/更多
        <span class="nav-caret" :class="{ open: advancedOpen }" aria-hidden="true">▸</span>
      </button>
      <template v-if="advancedOpen">
        <RouterLink
          v-for="item in advanced"
          :key="item.to"
          class="nav-link nav-link-sub"
          :class="{ active: active(item) }"
          :to="item.to"
        >
          <span class="nav-dot" aria-hidden="true" />
          {{ item.label }}
        </RouterLink>
      </template>
    </nav>
    <p class="rail-foot">本地生产控制台</p>
  </aside>
</template>
