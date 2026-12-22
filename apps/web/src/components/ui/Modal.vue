<script setup lang="ts">
withDefaults(
  defineProps<{
    open: boolean
    title: string
    size?: "sm" | "md" | "lg"
    closeOnBackdrop?: boolean
  }>(),
  {
    size: "sm",
    closeOnBackdrop: true,
  },
)

const emit = defineEmits<{ close: [] }>()

function onBackdrop() {
  emit("close")
}
</script>

<template>
  <div
    v-if="open"
    class="modal-backdrop dialog-backdrop"
    @click.self="closeOnBackdrop && onBackdrop()"
  >
    <div
      class="modal dialog"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
      :data-size="size"
    >
      <h2 class="modal-title">{{ title }}</h2>
      <div class="modal-body">
        <slot />
      </div>
      <div v-if="$slots.actions" class="modal-actions">
        <slot name="actions" />
      </div>
    </div>
  </div>
</template>
