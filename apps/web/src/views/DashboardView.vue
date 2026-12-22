<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRouter } from "vue-router"
import { ApiError } from "../api/client"
import { createProject, listAllProjects, listAssets, type Project } from "../api/resources"
import {
  listReviewQueue,
  listWorkflowInstances,
  type ReviewQueueItem,
  type WorkspaceInstanceItem,
} from "../api/workflows"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import Modal from "../components/ui/Modal.vue"
import StatCard from "../components/ui/StatCard.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { instanceStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

type CardState = "ready" | "loading" | "error" | "empty"

interface ActivityItem {
  id: string
  title: string
  detail: string
  at: string
  status: string
  statusLabel: string
  to: string
}

const router = useRouter()
const { projects, projectTotal, projectId, projectsError, ensure, choose } = useProjects()

const workflowCard = ref<{ state: CardState; value: string; detail: string; message: string }>({
  state: "loading",
  value: "",
  detail: "口径：工作流实例 status=succeeded 的列表总数",
  message: "",
})
const pendingCard = ref<{ state: CardState; value: string; detail: string; message: string }>({
  state: "loading",
  value: "",
  detail: "口径：全工作区成果 status=submitted 的队列总数",
  message: "",
})
const filmCard = ref<{ state: CardState; value: string; detail: string; message: string }>({
  state: "loading",
  value: "",
  detail: "口径：各项目素材 kind=video 且 status=active 的登记总数",
  message: "",
})

const queue = ref<ReviewQueueItem[]>([])
const queueTotal = ref(0)
const queueState = ref<CardState>("loading")
const queueError = ref("")

const activity = ref<ActivityItem[]>([])
const activityState = ref<CardState>("loading")
const activityError = ref("")

const projectRows = ref<Project[]>([])
const projectState = ref<CardState>("loading")
const projectError = ref("")

const createOpen = ref(false)
const slug = ref("")
const title = ref("")
const summary = ref("")
const notice = ref("")
const busy = ref(false)

const workflowGuard = createRequestGuard()
const pendingGuard = createRequestGuard()
const filmGuard = createRequestGuard()
const queueGuard = createRequestGuard()
const activityGuard = createRequestGuard()
const projectGuard = createRequestGuard()
const createGuard = createRequestGuard()

const currentProject = computed(() => projects.value.find((item) => item.id === projectId.value) || null)

function explain(caught: unknown) {
  if (caught instanceof ApiError) return caught.message
  return "网络异常，没有得到服务器数据。"
}

function instanceTime(item: WorkspaceInstanceItem) {
  return item.finished_at || item.updated_at || item.started_at || item.created_at
}

function formatTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString("zh-CN", { hour12: false })
}

async function loadWorkflowCard() {
  const token = workflowGuard.next()
  workflowCard.value = { ...workflowCard.value, state: "loading", value: "", message: "" }
  try {
    const page = await listWorkflowInstances(1, 1, "succeeded")
    if (!workflowGuard.active(token)) return
    if (page.total === 0) {
      workflowCard.value = {
        state: "empty",
        value: "",
        detail: "口径：工作流实例 status=succeeded 的列表总数",
        message: "暂无已完成工作流",
      }
      return
    }
    workflowCard.value = {
      state: "ready",
      value: String(page.total),
      detail: "口径：工作流实例 status=succeeded 的列表总数",
      message: "",
    }
  } catch (caught) {
    if (!workflowGuard.active(token)) return
    workflowCard.value = {
      state: "error",
      value: "",
      detail: "口径：工作流实例 status=succeeded 的列表总数",
      message: explain(caught),
    }
  }
}

async function loadPendingCard() {
  const token = pendingGuard.next()
  pendingCard.value = { ...pendingCard.value, state: "loading", value: "", message: "" }
  try {
    const page = await listReviewQueue(1, 1)
    if (!pendingGuard.active(token)) return
    if (page.total === 0) {
      pendingCard.value = {
        state: "empty",
        value: "",
        detail: "口径：全工作区成果 status=submitted 的队列总数",
        message: "暂无待审核内容",
      }
      return
    }
    pendingCard.value = {
      state: "ready",
      value: String(page.total),
      detail: "口径：全工作区成果 status=submitted 的队列总数",
      message: "",
    }
  } catch (caught) {
    if (!pendingGuard.active(token)) return
    pendingCard.value = {
      state: "error",
      value: "",
      detail: "口径：全工作区成果 status=submitted 的队列总数",
      message: explain(caught),
    }
  }
}

async function loadFilmCard() {
  const token = filmGuard.next()
  filmCard.value = { ...filmCard.value, state: "loading", value: "", message: "" }
  try {
    const listed = await listAllProjects()
    if (!filmGuard.active(token)) return
    let total = 0
    for (const project of listed) {
      const assets = await listAssets(project.id, 1, 1, "video", "active")
      if (!filmGuard.active(token)) return
      total += assets.total
    }
    if (!filmGuard.active(token)) return
    if (total === 0) {
      filmCard.value = {
        state: "empty",
        value: "",
        detail: "口径：各项目素材 kind=video 且 status=active 的登记总数",
        message: "暂无已登记成片",
      }
      return
    }
    filmCard.value = {
      state: "ready",
      value: String(total),
      detail: "口径：各项目素材 kind=video 且 status=active 的登记总数",
      message: "",
    }
  } catch (caught) {
    if (!filmGuard.active(token)) return
    filmCard.value = {
      state: "error",
      value: "",
      detail: "口径：各项目素材 kind=video 且 status=active 的登记总数",
      message: caught instanceof Error && !(caught instanceof ApiError)
        ? caught.message
        : explain(caught),
    }
  }
}

async function loadQueue() {
  const token = queueGuard.next()
  queueState.value = "loading"
  queueError.value = ""
  try {
    const page = await listReviewQueue(1, 8)
    if (!queueGuard.active(token)) return
    queue.value = page.items
    queueTotal.value = page.total
    queueState.value = page.items.length === 0 ? "empty" : "ready"
  } catch (caught) {
    if (!queueGuard.active(token)) return
    queue.value = []
    queueTotal.value = 0
    queueState.value = "error"
    queueError.value = explain(caught)
  }
}

async function loadActivity() {
  const token = activityGuard.next()
  activityState.value = "loading"
  activityError.value = ""
  try {
    const [instances, reviews] = await Promise.all([
      listWorkflowInstances(1, 20),
      listReviewQueue(1, 20),
    ])
    if (!activityGuard.active(token)) return
    const merged: ActivityItem[] = [
      ...instances.items.map((item) => ({
        id: `wf-${item.id}`,
        title: item.idea_title,
        detail: `${item.project_title} · ${item.definition_title}`,
        at: instanceTime(item),
        status: item.status,
        statusLabel: instanceStatusLabel[item.status] || item.status,
        to: `/workflows/${item.id}`,
      })),
      ...reviews.items.map((item) => ({
        id: `rv-${item.id}`,
        title: `${item.title} · v${item.version}`,
        detail: `${item.project_title} · ${item.idea_title}`,
        at: item.updated_at || item.created_at,
        status: item.status,
        statusLabel: "待审核",
        to: `/reviews?project=${item.project_id}&artifact=${item.id}`,
      })),
    ]
    merged.sort((left, right) => new Date(right.at).getTime() - new Date(left.at).getTime())
    activity.value = merged.slice(0, 8)
    activityState.value = activity.value.length === 0 ? "empty" : "ready"
  } catch (caught) {
    if (!activityGuard.active(token)) return
    activity.value = []
    activityState.value = "error"
    activityError.value = explain(caught)
  }
}

async function loadProjects() {
  const token = projectGuard.next()
  projectState.value = "loading"
  projectError.value = ""
  try {
    await ensure()
    if (!projectGuard.active(token)) return
    projectRows.value = projects.value
    projectState.value = projects.value.length === 0 ? "empty" : "ready"
  } catch (caught) {
    if (!projectGuard.active(token)) return
    projectRows.value = []
    projectState.value = "error"
    projectError.value = projectsError.value || explain(caught)
  }
}

function reloadAll() {
  notice.value = ""
  void loadWorkflowCard()
  void loadPendingCard()
  void loadFilmCard()
  void loadQueue()
  void loadActivity()
  void loadProjects()
}

function openCreate() {
  createOpen.value = true
  notice.value = ""
}

async function addProject() {
  if (!slug.value.trim() || !title.value.trim()) {
    notice.value = "请填写项目标识和标题。"
    return
  }
  const token = createGuard.next()
  busy.value = true
  notice.value = ""
  try {
    const created = await createProject({
      slug: slug.value.trim(),
      title: title.value.trim(),
      summary: summary.value.trim(),
    })
    if (!createGuard.active(token)) return
    slug.value = ""
    title.value = ""
    summary.value = ""
    createOpen.value = false
    choose(created.id)
    reloadAll()
  } catch (caught) {
    if (!createGuard.active(token)) return
    notice.value = explain(caught)
  } finally {
    if (createGuard.active(token)) busy.value = false
  }
}

async function openReview(item: ReviewQueueItem) {
  choose(item.project_id)
  await router.push({ path: "/reviews", query: { project: item.project_id, artifact: item.id } })
}

onMounted(reloadAll)
watch(projectId, (next, previous) => {
  if (!previous || next === previous) return
  reloadAll()
})
</script>

<template>
  <section class="home">
    <div class="page-header">
      <div>
        <p class="eyebrow">工作台</p>
        <h2>生产总览</h2>
        <p class="summary">
          当前项目：{{ currentProject ? currentProject.title : "尚未选择项目" }}。统计按卡片口径独立读取，一项失败不会清空整页。
        </p>
      </div>
      <div class="page-actions">
        <button type="button" class="primary" @click="openCreate">新建项目</button>
        <RouterLink class="text-button" to="/workflows">工作流中心</RouterLink>
        <RouterLink class="text-button" to="/reviews">审核中心</RouterLink>
      </div>
    </div>

    <p v-if="notice" class="notice" role="status">{{ notice }}</p>

    <div class="metrics">
      <StatCard
        label="工作流完成数"
        :state="workflowCard.state"
        :value="workflowCard.value"
        :detail="workflowCard.detail"
        :message="workflowCard.message"
      />
      <StatCard
        label="待审核数量"
        :state="pendingCard.state"
        :value="pendingCard.value"
        :detail="pendingCard.detail"
        :message="pendingCard.message"
      />
      <StatCard
        label="实际成片数量"
        :state="filmCard.state"
        :value="filmCard.value"
        :detail="filmCard.detail"
        :message="filmCard.message"
      />
      <StatCard
        label="视频生产数量"
        state="empty"
        message="未接入"
        detail="视频任务成功数尚未接入。这里不会用工作流完成数代替。"
      />
    </div>

    <div class="quick-actions">
      <button type="button" class="primary" @click="openCreate">新建项目</button>
      <RouterLink class="text-button" to="/ideas">选题中心</RouterLink>
      <RouterLink class="text-button" to="/artifacts">内容成果</RouterLink>
      <RouterLink class="text-button" to="/assets">素材管理</RouterLink>
      <RouterLink class="text-button" to="/settings">项目归档在系统设置</RouterLink>
    </div>

    <div class="split">
      <section class="panel">
        <header class="panel-head">
          <h2>全工作区待审核</h2>
          <span v-if="queueTotal > queue.length">已显示 {{ queue.length }} / {{ queueTotal }}</span>
        </header>
        <LoadingState v-if="queueState === 'loading'" />
        <ErrorState v-else-if="queueState === 'error'" :message="queueError" @retry="loadQueue" />
        <EmptyState v-else-if="queueState === 'empty'" title="没有待审核内容" detail="全工作区没有 status=submitted 的成果。" />
        <ul v-else class="plain-list">
          <li v-for="item in queue" :key="item.id">
            <button type="button" class="linkish" @click="openReview(item)">
              <strong>{{ item.title }} · v{{ item.version }}</strong>
              <span>{{ item.project_title }} · {{ item.idea_title }} · {{ formatTime(item.updated_at) }}</span>
            </button>
            <StatusBadge status="submitted" label="待审核" />
          </li>
        </ul>
      </section>

      <section class="panel">
        <header class="panel-head">
          <h2>最近生产活动</h2>
        </header>
        <p class="fine-print">按工作流完成/更新时间和待审核成果更新时间排序，不使用版本号代替时间。</p>
        <LoadingState v-if="activityState === 'loading'" />
        <ErrorState v-else-if="activityState === 'error'" :message="activityError" @retry="loadActivity" />
        <EmptyState v-else-if="activityState === 'empty'" title="暂无生产活动" detail="还没有工作流实例或待审核成果。" />
        <ul v-else class="plain-list">
          <li v-for="item in activity" :key="item.id">
            <RouterLink class="text-button" :to="item.to">
              <strong>{{ item.title }}</strong>
              <span>{{ item.detail }} · {{ formatTime(item.at) }}</span>
            </RouterLink>
            <StatusBadge :status="item.status" :label="item.statusLabel" />
          </li>
        </ul>
      </section>
    </div>

    <section class="panel">
      <header class="panel-head">
        <h2>项目情况</h2>
        <span v-if="projectTotal > projectRows.length">已显示 {{ projectRows.length }} / {{ projectTotal }}</span>
      </header>
      <LoadingState v-if="projectState === 'loading'" />
      <ErrorState v-else-if="projectState === 'error'" :message="projectError" @retry="loadProjects" />
      <EmptyState v-else-if="projectState === 'empty'" title="还没有项目" detail="使用快捷操作新建项目后，才能建立选题、工作流和成果。" />
      <ul v-else class="plain-list">
        <li v-for="project in projectRows" :key="project.id">
          <div>
            <strong>{{ project.title }}</strong>
            <span>{{ project.slug }}</span>
          </div>
          <StatusBadge :status="project.status" :label="project.status === 'active' ? '进行中' : project.status" />
        </li>
      </ul>
    </section>

    <Modal :open="createOpen" title="新建项目" size="md" @close="createOpen = false">
      <form class="stack-form" @submit.prevent="addProject">
        <label>标识<input v-model="slug" maxlength="80" placeholder="studio-notes" :disabled="busy" /></label>
        <label>标题<input v-model="title" maxlength="200" :disabled="busy" /></label>
        <label>简介<textarea v-model="summary" rows="2" :disabled="busy" /></label>
      </form>
      <template #actions>
        <button type="button" :disabled="busy" @click="createOpen = false">取消</button>
        <button type="button" class="primary" :disabled="busy" @click="addProject">创建项目</button>
      </template>
    </Modal>
  </section>
</template>
