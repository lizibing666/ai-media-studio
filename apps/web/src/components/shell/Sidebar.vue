<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router"

const route = useRoute()

const production = [
  { to: "/", label: "工作台", exact: true },
  { to: "/ideas", label: "选题中心" },
  { to: "/workflows", label: "工作流中心" },
  { to: "/artifacts", label: "内容成果" },
  { to: "/shots", label: "镜头管理" },
  { to: "/productions", label: "视频生产" },
  { to: "/voice-auditions", label: "配音试听" },
]

const operations = [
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
    <div class="brand-block">
      <div class="mark">AMS</div>
      <p class="rail-title">AI自媒体工作室</p>
      <p class="rail-en">AI Media Studio</p>
    </div>
    <nav class="nav" aria-label="工作室导航">
      <p class="nav-section">生产</p>
      <RouterLink
        v-for="item in production"
        :key="item.to"
        class="nav-link"
        :class="{ active: active(item) }"
        :to="item.to"
      >
        <span class="nav-dot" aria-hidden="true" />
        {{ item.label }}
      </RouterLink>
      <p class="nav-section">运营</p>
      <RouterLink
        v-for="item in operations"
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
