<script setup lang="ts">
defineProps<{ eyebrow: string; title: string; summary?: string }>()
</script>

<template>
  <header class="page-header">
    <div>
      <p class="eyebrow">{{ eyebrow }}</p>
      <h2>{{ title }}</h2>
      <p v-if="summary" class="summary">{{ summary }}</p>
    </div>
    <div class="page-actions">
      <slot />
    </div>
  </header>
</template>
