<script setup lang="ts">
import { RouterLink } from "vue-router"

const upcoming = ["项目", "任务", "素材"]
</script>

<template>
  <div class="frame">
    <aside class="rail">
      <div class="mark">AMS</div>
      <p class="rail-title">AI自媒体工作室</p>
      <p class="rail-en">AI Media Studio</p>
      <nav class="nav" aria-label="工作室导航">
        <RouterLink class="nav-link active" to="/">总览</RouterLink>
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
