<script setup lang="ts">
import { onMounted, ref } from "vue"
import { RouterLink } from "vue-router"
import { ApiError } from "../api/client"
import { listWorkflowInstances, type WorkspaceInstanceItem } from "../api/workflows"

const items = ref<WorkspaceInstanceItem[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref("")

const statusLabel: Record<WorkspaceInstanceItem["status"], string> = {
  draft: "未开始",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
}

async function load() {
  loading.value = true
  error.value = ""
  try {
    const page = await listWorkflowInstances()
    items.value = page.items
    total.value = page.total
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : "工作流列表加载失败。"
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="home">
    <header class="topbar">
      <div>
        <p class="eyebrow">工作流</p>
        <h1>实例中心</h1>
      </div>
    </header>
    <p v-if="loading" class="notice" role="status">正在加载工作流实例。</p>
    <p v-else-if="error" class="notice" role="alert">{{ error }}</p>
    <p v-else-if="total === 0" class="notice" role="status">当前工作区还没有工作流实例。</p>
    <template v-else>
    <p v-if="total > items.length" class="notice" role="status">
      共 {{ total }} 条，当前显示前 {{ items.length }} 条。
    </p>
    <section class="tasks">
      <div class="tasks-head">
        <h2>实例</h2>
        <span>{{ total }} 条</span>
      </div>
      <ul>
        <li v-for="item in items" :key="item.id">
          <div>
            <strong>{{ item.idea_title }}</strong>
            <span>
              {{ item.project_title }} · {{ item.definition_title }} v{{ item.definition_version }}
            </span>
          </div>
          <div class="row-actions">
            <em :data-state="statusLabel[item.status]">{{ statusLabel[item.status] }}</em>
            <RouterLink class="text-button" :to="`/workflows/${item.id}`">进入执行</RouterLink>
          </div>
        </li>
      </ul>
    </section>
    </template>
  </section>
</template>
