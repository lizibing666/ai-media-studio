<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router"

const route = useRoute()

const items = [
  { to: "/", label: "工作台", exact: true },
  { to: "/ideas", label: "选题中心" },
  { to: "/workflows", label: "工作流中心" },
  { to: "/artifacts", label: "内容成果" },
  { to: "/reviews", label: "审核中心" },
  { to: "/assets", label: "素材管理" },
  { to: "/settings", label: "系统设置" },
]

function active(item: { to: string; exact?: boolean }) {
  if (item.exact) return route.path === item.to
  return route.path === item.to || route.path.startsWith(`${item.to}/`)
}
</script>

<template>
  <aside class="rail">
    <div class="mark">AMS</div>
    <p class="rail-title">AI自媒体工作室</p>
    <p class="rail-en">AI Media Studio</p>
    <nav class="nav" aria-label="工作室导航">
      <RouterLink
        v-for="item in items"
        :key="item.to"
        class="nav-link"
        :class="{ active: active(item) }"
        :to="item.to"
      >
        {{ item.label }}
      </RouterLink>
    </nav>
  </aside>
</template>
