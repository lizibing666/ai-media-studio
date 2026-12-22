<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: "default" | "primary" | "danger" | "ghost"
    type?: "button" | "submit" | "reset"
    disabled?: boolean
  }>(),
  {
    variant: "default",
    type: "button",
    disabled: false,
  },
)
</script>

<template>
  <button
    :type="type"
    :disabled="disabled"
    :class="{
      primary: variant === 'primary',
      danger: variant === 'danger',
      ghost: variant === 'ghost',
    }"
  >
    <slot />
  </button>
</template>
