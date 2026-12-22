<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="notice alert" role="alert">
    <p>{{ message }}</p>
    <button type="button" class="primary" @click="$emit('retry')">重新读取</button>
  </div>
</template>
