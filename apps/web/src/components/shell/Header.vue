<script setup lang="ts">
import { computed, onMounted } from "vue"
import { useRoute } from "vue-router"
import { useProjects } from "../../state/projects"

const route = useRoute()
const { projects, projectId, projectsError, choose, ensure } = useProjects()

const title = computed(() => String(route.meta.title || "工作台"))
const section = computed(() => String(route.meta.section || title.value))
const current = computed(() => projects.value.find((item) => item.id === projectId.value) || null)

onMounted(() => {
  void ensure().catch(() => undefined)
})
</script>

<template>
  <header class="studio-header">
    <div>
      <p class="crumb">工作室 / {{ section }}</p>
      <h1>{{ title }}</h1>
    </div>
    <div class="header-tools">
      <label class="workspace-chip">
        <span>工作区</span>
        <strong>个人工作室</strong>
        <small>由服务端固定，不能切换</small>
      </label>
      <label class="project-select">
        当前项目
        <select
          :value="projectId"
          :disabled="projects.length === 0"
          aria-label="当前项目"
          @change="choose(($event.target as HTMLSelectElement).value)"
        >
          <option v-if="projects.length === 0" value="">暂无项目</option>
          <option v-for="project in projects" :key="project.id" :value="project.id">
            {{ project.title }}
          </option>
        </select>
      </label>
      <p v-if="projectsError" class="header-error">{{ projectsError }}</p>
      <p v-else-if="current" class="header-meta">{{ current.slug }}</p>
      <p class="user-chip">本地使用</p>
    </div>
  </header>
</template>
