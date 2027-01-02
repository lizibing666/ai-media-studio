<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router"

const route = useRoute()

// 主人日常只管选题审批+发布确认，双平台数据并入驾驶舱（调研方案）。
// 左菜单只留三项，高级页面路由保留直达、功能不删，只是不在菜单显示。
const primary = [
  { to: "/ops", label: "运营驾驶舱", exact: true },
  { to: "/ideas", label: "选题" },
  { to: "/productions", label: "发布" },
]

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
    </nav>
    <p class="rail-foot">本地生产控制台</p>
  </aside>
</template>
