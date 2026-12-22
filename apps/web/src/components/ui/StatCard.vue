<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string
    value?: string
    detail?: string
    state?: "ready" | "loading" | "error" | "empty"
    message?: string
  }>(),
  {
    value: "",
    detail: "",
    state: "ready",
    message: "",
  },
)
</script>

<template>
  <article class="metric" :data-state="state" :aria-busy="state === 'loading' ? 'true' : undefined">
    <p>{{ label }}</p>
    <template v-if="state === 'loading'">
      <div class="metric-skeleton" aria-hidden="true" />
      <span class="metric-state">{{ message || "正在读取…" }}</span>
    </template>
    <template v-else-if="state === 'error'">
      <p class="metric-state" role="alert">{{ message || "读取失败" }}</p>
    </template>
    <template v-else-if="state === 'empty'">
      <p class="metric-state">{{ message || "暂无数据" }}</p>
      <span v-if="detail">{{ detail }}</span>
    </template>
    <template v-else>
      <strong>{{ value }}</strong>
      <span v-if="detail">{{ detail }}</span>
    </template>
  </article>
</template>
