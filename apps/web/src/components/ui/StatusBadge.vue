<script setup lang="ts">
import { statusTone } from "../../labels"

defineProps<{ status: string; label: string }>()
</script>

<template>
  <em class="badge" :data-tone="statusTone(status)">{{ label }}</em>
</template>
