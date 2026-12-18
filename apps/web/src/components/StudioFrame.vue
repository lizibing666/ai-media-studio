<script setup lang="ts">
import { RouterLink, useRoute } from "vue-router"

const route = useRoute()
const upcoming = ["项目", "任务", "素材"]
</script>

<template>
  <div class="frame">
    <aside class="rail">
      <div class="mark">AMS</div>
      <p class="rail-title">AI自媒体工作室</p>
      <p class="rail-en">AI Media Studio</p>
      <nav class="nav" aria-label="工作室导航">
        <RouterLink class="nav-link" :class="{ active: route.path === '/' }" to="/">总览</RouterLink>
        <RouterLink
          class="nav-link"
          :class="{ active: route.path === '/workflows' || route.path.startsWith('/workflows/') }"
          to="/workflows"
        >
          工作流
        </RouterLink>
        <span v-for="item in upcoming" :key="item" class="nav-link disabled">
          {{ item }}
          <small>未建设</small>
        </span>
      </nav>
    </aside>
    <div class="workspace">
      <slot />
    </div>
  </div>
</template>
