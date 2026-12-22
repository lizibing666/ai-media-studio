<script setup lang="ts">
import Modal from "./Modal.vue"

defineProps<{ open: boolean; title: string; message: string; confirmLabel?: string }>()
defineEmits<{ confirm: []; cancel: [] }>()
</script>

<template>
  <Modal :open="open" :title="title" @close="$emit('cancel')">
    <p>{{ message }}</p>
    <template #actions>
      <button type="button" @click="$emit('cancel')">取消</button>
      <button type="button" class="danger" @click="$emit('confirm')">{{ confirmLabel || "确认" }}</button>
    </template>
  </Modal>
</template>
