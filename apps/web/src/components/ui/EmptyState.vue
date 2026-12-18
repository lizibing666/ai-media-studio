<script setup lang="ts">
defineProps<{ title: string; detail: string }>()
</script>

<template>
  <div class="state-card" role="status">
    <strong>{{ title }}</strong>
    <p>{{ detail }}</p>
  </div>
</template>
