<script setup lang="ts">
defineProps<{ label?: string }>()
</script>

<template>
  <p class="notice info" role="status">{{ label || "正在读取服务器数据。" }}</p>
</template>
