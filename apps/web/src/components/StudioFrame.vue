<script setup lang="ts">
import HeaderBar from "./shell/Header.vue"
import Sidebar from "./shell/Sidebar.vue"
</script>

<template>
  <div class="frame">
    <Sidebar />
    <div class="workspace">
      <HeaderBar />
      <main class="canvas">
        <slot />
      </main>
    </div>
  </div>
</template>
