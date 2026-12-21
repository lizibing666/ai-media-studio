<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { RouterLink } from "vue-router"
import { ApiError } from "../api/client"
import { archiveProject, createProject, listIdeas } from "../api/resources"
import { listArtifacts, listWorkflowInstances, type ArtifactVersion, type WorkspaceInstanceItem } from "../api/workflows"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatCard from "../components/ui/StatCard.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { artifactStatusLabel, instanceStatusLabel, projectStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

interface RecentArtifact extends ArtifactVersion {
  ideaTitle: string
}

const { projects, projectTotal, projectId, projectsError, ensure, choose } = useProjects()
const loading = ref(true)
const error = ref("")
const notice = ref("")
const instances = ref<WorkspaceInstanceItem[]>([])
const instanceTotal = ref(0)
const pendingCount = ref<number | null>(null)
const pendingPartial = ref(false)
const recentArtifacts = ref<RecentArtifact[]>([])
const slug = ref("")
const title = ref("")
const summary = ref("")
const busy = ref(false)
const archiveTarget = ref("")
const pageGuard = createRequestGuard()

const recentInstances = () => instances.value.slice(0, 5)

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

async function scanProject(id: string) {
  if (!id) return { pending: null as number | null, partial: false, recent: [] as RecentArtifact[] }
  const ideas = await listIdeas(id, 1, 20)
  const collected: RecentArtifact[] = []
  let pending = 0
  let partial = ideas.total > ideas.items.length
  for (const idea of ideas.items) {
    const page = await listArtifacts(idea.id)
    if ((page.total ?? page.items.length) > page.items.length) partial = true
    for (const item of page.items) {
      if (item.status === "submitted") pending += 1
      collected.push({ ...item, ideaTitle: idea.title })
    }
  }
  return {
    pending,
    partial,
    recent: collected.sort((left, right) => right.version - left.version).slice(0, 5),
  }
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    const page = await listWorkflowInstances()
    if (!pageGuard.active(token)) return
    const scopedProject = projectId.value
    const scanned = await scanProject(scopedProject)
    if (!pageGuard.active(token) || scopedProject !== projectId.value) return
    instances.value = page.items
    instanceTotal.value = page.total
    pendingCount.value = scanned.pending
    pendingPartial.value = scanned.partial
    recentArtifacts.value = scanned.recent
  } catch (caught) {
    if (!pageGuard.active(token)) return
    instances.value = []
    instanceTotal.value = 0
    pendingCount.value = null
    pendingPartial.value = false
    recentArtifacts.value = []
    error.value = explain(caught)
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function addProject() {
  if (!slug.value.trim() || !title.value.trim()) {
    notice.value = "请填写项目标识和标题。"
    return
  }
  busy.value = true
  notice.value = ""
  try {
    const created = await createProject({
      slug: slug.value.trim(),
      title: title.value.trim(),
      summary: summary.value.trim(),
    })
    slug.value = ""
    title.value = ""
    summary.value = ""
    choose(created.id)
    if (!pageGuard.mounted) return
    await load()
  } catch (caught) {
    if (!pageGuard.mounted) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (pageGuard.mounted) busy.value = false
  }
}

async function confirmArchive() {
  const id = archiveTarget.value
  archiveTarget.value = ""
  if (!id || !pageGuard.mounted) return
  busy.value = true
  try {
    await archiveProject(id)
    if (!pageGuard.mounted) return
    await load()
  } catch (caught) {
    if (!pageGuard.mounted) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (pageGuard.mounted) busy.value = false
  }
}

onMounted(load)
watch(projectId, () => {
  void load()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p v-if="notice || projectsError" class="notice" role="status">{{ notice || projectsError }}</p>
      <div class="metrics">
        <StatCard label="项目" :value="String(projectTotal)" detail="来自项目列表总数" />
        <StatCard label="工作流实例" :value="String(instanceTotal)" detail="来自实例列表总数" />
        <StatCard
          label="待审核成果"
          :value="pendingCount === null ? '暂无' : String(pendingCount)"
          :detail="pendingCount === null ? '当前没有可选项目' : pendingPartial ? '只统计已加载的选题和成果，不是全库总数' : '统计当前项目已加载的成果'"
        />
      </div>

      <div class="split">
        <section class="panel">
          <header class="panel-head">
            <h2>项目</h2>
            <span v-if="projectTotal > projects.length">已显示 {{ projects.length }} / {{ projectTotal }}</span>
          </header>
          <EmptyState v-if="projects.length === 0" title="还没有项目" detail="创建一个项目后，才能建立选题、工作流和成果。" />
          <DataTable v-else>
            <template #head>
              <th>标题</th>
              <th>标识</th>
              <th>状态</th>
              <th></th>
            </template>
            <tr v-for="project in projects" :key="project.id">
              <td>{{ project.title }}</td>
              <td>{{ project.slug }}</td>
              <td><StatusBadge :status="project.status" :label="projectStatusLabel[project.status] || project.status" /></td>
              <td>
                <button v-if="project.status !== 'archived'" type="button" :disabled="busy" @click="archiveTarget = project.id">归档</button>
              </td>
            </tr>
          </DataTable>
          <form class="stack-form" @submit.prevent="addProject">
            <h3>新建项目</h3>
            <label>标识<input v-model="slug" maxlength="80" placeholder="studio-notes" :disabled="busy" /></label>
            <label>标题<input v-model="title" maxlength="200" :disabled="busy" /></label>
            <label>简介<textarea v-model="summary" rows="2" :disabled="busy" /></label>
            <button type="submit" class="primary" :disabled="busy">创建项目</button>
          </form>
        </section>

        <section class="panel">
          <header class="panel-head"><h2>最近生产任务</h2></header>
          <EmptyState v-if="recentInstances().length === 0" title="暂无工作流实例" detail="实例来自工作流接口，这里不会补示例任务。" />
          <ul v-else class="plain-list">
            <li v-for="item in recentInstances()" :key="item.id">
              <div>
                <strong>{{ item.idea_title }}</strong>
                <span>{{ item.project_title }} · {{ item.definition_title }}</span>
              </div>
              <StatusBadge :status="item.status" :label="instanceStatusLabel[item.status]" />
            </li>
          </ul>
          <RouterLink class="text-button" to="/workflows">打开工作流中心</RouterLink>
        </section>
      </div>

      <section class="panel">
          <header class="panel-head"><h2>已加载成果</h2></header>
        <p class="fine-print">成果接口没有时间字段，这里按版本号排列，不能当作时间上的最近记录。</p>
        <EmptyState v-if="recentArtifacts.length === 0" title="暂无成果" detail="当前项目已加载的选题下没有成果记录。" />
        <ul v-else class="plain-list">
          <li v-for="item in recentArtifacts" :key="item.id">
            <div>
              <strong>{{ item.title }} · v{{ item.version }}</strong>
              <span>{{ item.ideaTitle }} · {{ item.artifact_key }}</span>
            </div>
            <StatusBadge :status="item.status" :label="artifactStatusLabel[item.status]" />
          </li>
        </ul>
        <div class="shortcut-row">
          <RouterLink class="text-button" to="/ideas">选题中心</RouterLink>
          <RouterLink class="text-button" to="/artifacts">内容成果</RouterLink>
          <RouterLink class="text-button" to="/reviews">审核中心</RouterLink>
        </div>
      </section>
    </template>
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
