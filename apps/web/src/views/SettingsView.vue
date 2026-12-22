<script setup lang="ts">
import { onMounted, ref } from "vue"
import { ApiError, apiBaseUrl } from "../api/client"
import { archiveProject, listProjects, readHealth, type Project } from "../api/resources"
import { readReaperStatus } from "../api/workflows"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { projectStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const checking = ref(false)
const health = ref("")
const error = ref("")
const reaper = ref("")
const healthGuard = createRequestGuard()

const { ensure } = useProjects()
const projects = ref<Project[]>([])
const projectTotal = ref(0)
const projectLoading = ref(true)
const projectError = ref("")
const notice = ref("")
const busy = ref(false)
const archiveTarget = ref("")
const projectGuard = createRequestGuard()
const archiveGuard = createRequestGuard()

async function check() {
  const token = healthGuard.next()
  checking.value = true
  error.value = ""
  health.value = ""
  try {
    const result = await readHealth()
    if (!healthGuard.active(token)) return
    health.value = `${result.service}：${result.status}`
    const status = await readReaperStatus()
    if (!healthGuard.active(token)) return
    reaper.value = status.alert
      ? `回收器异常：${status.state}`
      : `回收器：${status.state}，最近回收 ${status.last_reclaimed_count}`
  } catch (caught) {
    if (!healthGuard.active(token)) return
    health.value = ""
    error.value = caught instanceof ApiError ? caught.message : "网络异常，没有得到健康检查结果。"
  } finally {
    if (healthGuard.active(token)) checking.value = false
  }
}

async function loadProjects() {
  const token = projectGuard.next()
  projectLoading.value = true
  projectError.value = ""
  try {
    const page = await listProjects(1, 100)
    if (!projectGuard.active(token)) return
    projects.value = page.items
    projectTotal.value = page.total
  } catch (caught) {
    if (!projectGuard.active(token)) return
    projects.value = []
    projectTotal.value = 0
    projectError.value = caught instanceof ApiError ? caught.message : "网络异常，项目列表已清空。"
  } finally {
    if (projectGuard.active(token)) projectLoading.value = false
  }
}

async function confirmArchive() {
  const id = archiveTarget.value
  archiveTarget.value = ""
  if (!id) return
  const token = archiveGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await archiveProject(id)
    if (!archiveGuard.active(token)) return
    await loadProjects()
    await ensure().catch(() => undefined)
  } catch (caught) {
    if (!archiveGuard.active(token)) return
    notice.value = caught instanceof ApiError ? caught.message : "归档失败，已重新读取项目列表。"
    await loadProjects()
  } finally {
    if (archiveGuard.active(token)) busy.value = false
  }
}

onMounted(() => {
  void loadProjects()
})
</script>

<template>
  <section class="home">
    <article class="panel">
      <h2>本地工作区</h2>
      <p>当前产品是个人工作室。工作区由服务端决定，这个页面不能切换工作区，也没有用户账号接口。</p>
      <p class="fine-print">接口地址 {{ apiBaseUrl() }}</p>
      <button type="button" class="primary" :disabled="checking" @click="check">检查服务</button>
      <p v-if="health" class="notice info" role="status">{{ health }}</p>
      <p v-if="reaper" class="notice info" role="status">{{ reaper }}</p>
      <p v-if="error" class="notice alert" role="alert">{{ error }}</p>
    </article>
    <article class="panel">
      <header class="panel-head">
        <h2>项目归档</h2>
        <span v-if="projectTotal > projects.length">已显示 {{ projects.length }} / {{ projectTotal }}</span>
      </header>
      <p class="fine-print">归档入口从工作台移到这里。归档后，这个项目不能再写入选题和成果。</p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <LoadingState v-if="projectLoading" />
      <ErrorState v-else-if="projectError" :message="projectError" @retry="loadProjects" />
      <EmptyState v-else-if="projects.length === 0" title="没有可归档项目" detail="当前工作区没有未归档项目。" />
      <ul v-else class="plain-list">
        <li v-for="project in projects" :key="project.id">
          <div>
            <strong>{{ project.title }}</strong>
            <span>{{ project.slug }}</span>
          </div>
          <div class="row-actions">
            <StatusBadge :status="project.status" :label="projectStatusLabel[project.status] || project.status" />
            <button
              v-if="project.status !== 'archived'"
              type="button"
              :disabled="busy"
              @click="archiveTarget = project.id"
            >
              归档
            </button>
          </div>
        </li>
      </ul>
    </article>
    <article class="panel">
      <h2>尚未建设</h2>
      <ul class="plain-list">
        <li><span>模型供应商、密钥和调用配置还没有对应的管理接口。</span></li>
        <li><span>自动化编排和自动发布不在这个控制台里配置。</span></li>
        <li><span>这里不会展示虚构的模型、账号或任务。</span></li>
      </ul>
    </article>
    <ConfirmDialog
      :open="archiveTarget !== ''"
      title="归档项目"
      message="归档后，这个项目不能再写入选题和成果。确定归档？"
      confirm-label="归档"
      @cancel="archiveTarget = ''"
      @confirm="confirmArchive"
    />
  </section>
</template>
