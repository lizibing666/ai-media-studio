<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute, useRouter, type LocationQueryRaw } from "vue-router"
import { ApiError } from "../api/client"
import { assetFileUrl, getIdea, getProject, listIdeas, type ContentIdea } from "../api/resources"
import {
  getArtifact,
  listAllArtifacts,
  listArtifacts,
  listReviews,
  reviewArtifact,
  type ArtifactVersion,
  type ReviewRecord,
} from "../api/workflows"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { artifactStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

interface PendingItem extends ArtifactVersion {
  ideaTitle: string
}

interface QueueLoad {
  ideas: ContentIdea[]
  pending: PendingItem[]
  partial: boolean
}

const route = useRoute()
const router = useRouter()
const { projects, projectId, ensure, choose } = useProjects()
const ideas = ref<ContentIdea[]>([])
const pending = ref<PendingItem[]>([])
const selected = ref<PendingItem | null>(null)
const reviews = ref<ReviewRecord[]>([])
const comment = ref("")
const partial = ref(false)
const loading = ref(true)
const error = ref("")
const locateError = ref("")
const notice = ref("")
const busy = ref(false)
const pageGuard = createRequestGuard()
const reviewGuard = createRequestGuard()
const actionGuard = createRequestGuard()
const queueGuard = createRequestGuard()
let suppressActionInvalidate = false
let queueStale = false
let pageEpoch = 0

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

function locateMessage(caught: unknown, fallback: string) {
  if (caught instanceof ApiError) return caught.message
  return fallback
}

function queryValue(name: "project" | "artifact") {
  return String(route.query[name] || "")
}

function stillCurrent(token: number) {
  return pageGuard.active(token)
}

function sameReview(token: number, project: string, artifactId: string) {
  return actionGuard.active(token)
    && projectId.value === project
    && selected.value?.id === artifactId
    && pending.value.some((row) => row.id === artifactId)
}

function chooseItem(item: PendingItem) {
  if (selected.value?.id !== item.id) {
    actionGuard.invalidate()
    busy.value = false
    notice.value = ""
  }
  return openItem(item)
}

function sameOpenItem(token: number, project: string, artifactId: string) {
  return reviewGuard.active(token)
    && project === projectId.value
    && selected.value?.id === artifactId
}

async function openItem(item: PendingItem) {
  const token = reviewGuard.next()
  const project = projectId.value
  selected.value = item
  comment.value = ""
  reviews.value = []
  try {
    const result = await listReviews(item.id)
    if (!sameOpenItem(token, project, item.id)) return
    reviews.value = result.items
  } catch (caught) {
    if (!sameOpenItem(token, project, item.id)) return
    reviews.value = []
    notice.value = explain(caught)
  }
}

async function loadProjectQueue(
  project: string,
  complete: boolean,
  token: number,
  active: (token: number) => boolean = stillCurrent,
): Promise<QueueLoad | null> {
  const firstIdeas = await listIdeas(project, 1, 100)
  if (!active(token)) return null
  const ideaRows = complete ? await listAllIdeasFrom(project, firstIdeas, token, active) : firstIdeas.items
  if (!ideaRows || !active(token)) return null
  const nextPartial = !complete && firstIdeas.total > firstIdeas.items.length
  const queue: PendingItem[] = []
  let partialFlag = nextPartial
  for (const idea of ideaRows) {
    if (complete) {
      const artifacts = await listAllArtifacts(idea.id)
      if (!active(token)) return null
      for (const item of artifacts) {
        if (item.status === "submitted") queue.push({ ...item, ideaTitle: idea.title })
      }
      continue
    }
    const page = await listArtifacts(idea.id)
    if (!active(token)) return null
    if ((page.total ?? page.items.length) > page.items.length) partialFlag = true
    for (const item of page.items) {
      if (item.status === "submitted") queue.push({ ...item, ideaTitle: idea.title })
    }
  }
  return { ideas: ideaRows, pending: queue, partial: partialFlag }
}

async function listAllIdeasFrom(
  project: string,
  first: { items: ContentIdea[]; total: number; page_size: number },
  token: number,
  active: (token: number) => boolean = stillCurrent,
): Promise<ContentIdea[] | null> {
  const items = [...first.items]
  const size = first.page_size || 100
  const total = first.total ?? items.length
  const pages = Math.max(1, Math.ceil(total / size))
  for (let page = 2; page <= pages; page += 1) {
    const next = await listIdeas(project, page, 100)
    if (!active(token)) return null
    items.push(...next.items)
  }
  return items
}

function requestQueueRefresh() {
  queueStale = true
  if (!loading.value) void refreshQueueQuietly()
}

async function refreshQueueQuietly() {
  const project = projectId.value
  if (!project || loading.value || !queueStale) return
  const token = queueGuard.next()
  const epoch = pageEpoch
  const loaded = await loadProjectQueue(project, Boolean(queryValue("artifact")), token, (value) => queueGuard.active(value))
  if (!loaded || !queueGuard.active(token)) return
  if (loading.value || pageEpoch !== epoch || projectId.value !== project) return
  ideas.value = loaded.ideas
  partial.value = loaded.partial
  pending.value = loaded.pending
  queueStale = false
}

function failLocate(token: number, message: string) {
  if (!stillCurrent(token)) return
  locateError.value = message
  pending.value = []
  selected.value = null
  reviews.value = []
  ideas.value = []
  partial.value = false
}

function preservedQuery(project: string): LocationQueryRaw {
  const next: LocationQueryRaw = {}
  for (const [key, value] of Object.entries(route.query)) {
    if (key === "artifact" || key === "project") continue
    next[key] = Array.isArray(value) ? [...value] : value
  }
  if (project) next.project = project
  return next
}

async function syncQueryToCurrentProject() {
  const currentProject = queryValue("project")
  const currentArtifact = queryValue("artifact")
  if (!projectId.value) return
  if (currentProject === projectId.value && !currentArtifact) return
  if (currentProject === projectId.value && currentArtifact) return
  await router.push({ path: "/reviews", query: { project: projectId.value } })
}

async function consumeReviewedArtifact(token: number, project: string, artifactId: string) {
  if (!actionGuard.active(token) || projectId.value !== project) return false
  const currentProject = queryValue("project")
  const currentArtifact = queryValue("artifact")
  if (currentProject && currentProject !== project) return false
  if (currentArtifact && currentArtifact !== artifactId) return false
  if (currentArtifact !== artifactId) return true
  suppressActionInvalidate = true
  try {
    await router.replace({ path: "/reviews", query: preservedQuery(project) })
    await nextTick()
  } finally {
    suppressActionInvalidate = false
  }
  if (!actionGuard.active(token) || projectId.value !== project) {
    const nowProject = projectId.value
    if (
      nowProject
      && nowProject !== project
      && queryValue("project") === project
      && (!queryValue("artifact") || queryValue("artifact") === artifactId)
    ) {
      await router.replace({ path: "/reviews", query: preservedQuery(nowProject) })
    }
    return false
  }
  if (queryValue("project") && queryValue("project") !== project) return false
  return queryValue("artifact") !== artifactId
}

async function load(honorQuery: boolean) {
  const token = pageGuard.next()
  pageEpoch = token
  queueGuard.invalidate()
  reviewGuard.invalidate()
  loading.value = true
  error.value = ""
  locateError.value = ""
  try {
    const queryProject = honorQuery ? queryValue("project") : ""
    const wanted = honorQuery ? queryValue("artifact") : ""
    if (queryProject) {
      try {
        const project = await getProject(queryProject)
        if (!stillCurrent(token)) return
        choose(project.id)
      } catch (caught) {
        if (!stillCurrent(token)) return
        failLocate(token, locateMessage(caught, "找不到指定项目，无法打开审核目标。"))
        return
      }
    }
    await ensure()
    if (!stillCurrent(token)) return
    if (queryProject && projectId.value !== queryProject) {
      failLocate(token, "指定项目不在当前工作区，或当前账号无法访问。")
      return
    }
    if (!projectId.value) {
      ideas.value = []
      pending.value = []
      selected.value = null
      reviews.value = []
      partial.value = false
      return
    }
    const scoped = projectId.value
    let target: PendingItem | null = null
    if (wanted) {
      try {
        const artifact = await getArtifact(wanted)
        if (!stillCurrent(token) || scoped !== projectId.value) return
        if (artifact.project_id && artifact.project_id !== scoped) {
          failLocate(token, "指定成果不属于当前项目，没有打开其他成果。")
          return
        }
        if (artifact.status !== "submitted") {
          failLocate(token, "指定成果当前不是待审核状态，没有打开其他成果。")
          return
        }
        let ideaTitle = "指定选题"
        if (artifact.content_idea_id) {
          const idea = await getIdea(artifact.content_idea_id)
          if (!stillCurrent(token) || scoped !== projectId.value) return
          if (idea.project_id !== scoped) {
            failLocate(token, "指定成果所属选题不在目标项目中，没有打开其他成果。")
            return
          }
          ideaTitle = idea.title
        }
        target = { ...artifact, ideaTitle }
      } catch (caught) {
        if (!stillCurrent(token)) return
        failLocate(token, locateMessage(caught, "找不到指定成果，没有打开其他成果。"))
        return
      }
    }
    const loaded = await loadProjectQueue(scoped, Boolean(wanted), token)
    if (!loaded || !stillCurrent(token) || scoped !== projectId.value) return
    ideas.value = loaded.ideas
    partial.value = loaded.partial
    const queue = loaded.pending
    if (target && !queue.some((item) => item.id === target.id)) {
      queue.unshift(target)
    }
    pending.value = queue
    if (wanted) {
      const focus = queue.find((item) => item.id === wanted) || null
      if (!focus) {
        failLocate(token, "找不到指定成果，没有打开其他成果。")
        return
      }
      await openItem(focus)
      return
    }
    const focus = queue[0]
    if (focus) await openItem(focus)
    else {
      selected.value = null
      reviews.value = []
    }
  } catch (caught) {
    if (!stillCurrent(token)) return
    pending.value = []
    selected.value = null
    reviews.value = []
    partial.value = false
    error.value = explain(caught)
  } finally {
    if (stillCurrent(token)) {
      loading.value = false
      if (queueStale) void refreshQueueQuietly()
    }
  }
}

async function decide(decision: "approve" | "request_changes") {
  const item = selected.value
  const project = projectId.value
  if (!item || !pending.value.some((row) => row.id === item.id)) return
  if (decision === "request_changes" && !comment.value.trim()) {
    notice.value = "要求修改时必须填写意见。"
    return
  }
  const note = comment.value.trim()
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await reviewArtifact(item.id, decision, note)
    if (!sameReview(token, project, item.id)) {
      if (projectId.value === project) requestQueueRefresh()
      return
    }
    await consumeReviewedArtifact(token, project, item.id)
    if (!actionGuard.active(token) || projectId.value !== project) {
      if (projectId.value === project) requestQueueRefresh()
      return
    }
    await load(!queryValue("artifact"))
  } catch (caught) {
    if (!sameReview(token, project, item.id)) return
    notice.value = explain(caught)
    if (!queryValue("artifact") || queryValue("artifact") === item.id) {
      await load(true)
    }
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

onMounted(() => {
  void load(true)
})
watch(projectId, (next, previous) => {
  if (!previous || next === previous) return
  actionGuard.invalidate()
  reviewGuard.invalidate()
  busy.value = false
  selected.value = null
  reviews.value = []
  pending.value = []
  comment.value = ""
  notice.value = ""
  if (queryValue("project") === next) {
    void load(true)
    return
  }
  void syncQueryToCurrentProject()
})
watch(
  () => `${queryValue("project")}|${queryValue("artifact")}`,
  (next, previous) => {
    if (previous === undefined || next === previous) return
    if (!suppressActionInvalidate) {
      actionGuard.invalidate()
      busy.value = false
      notice.value = ""
    }
    void load(true)
  },
)
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="() => load(true)" />
    <template v-else-if="locateError">
      <div class="notice alert" role="alert">
        <p>{{ locateError }}</p>
        <div class="dialog-actions">
          <RouterLink class="text-button" to="/dashboard">返回工作台</RouterLink>
          <RouterLink class="text-button" to="/reviews">返回审核中心</RouterLink>
        </div>
      </div>
    </template>
    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <div class="toolbar">
        <label>
          项目
          <select :value="projectId" @change="choose(($event.target as HTMLSelectElement).value)">
            <option v-if="projects.length === 0" value="">暂无项目</option>
            <option v-for="project in projects" :key="project.id" :value="project.id">{{ project.title }}</option>
          </select>
        </label>
      </div>
      <p class="fine-print">
        待审核列表来自当前项目已加载选题的成果。工作台首页提供全工作区队列。
        <template v-if="partial">还有未加载的数据，这里不是全库清单。</template>
      </p>
      <EmptyState v-if="pending.length === 0" title="没有待审核成果" detail="只有状态为待审核的成果会出现在这里。" />
      <div v-else class="split">
        <ul class="plain-list panel">
          <li v-for="item in pending" :key="item.id">
            <button type="button" class="linkish" @click="chooseItem(item)">
              <strong>{{ item.title }} · v{{ item.version }}</strong>
              <span>{{ item.ideaTitle }}</span>
            </button>
            <StatusBadge :status="item.status" :label="artifactStatusLabel[item.status]" />
          </li>
        </ul>
        <article v-if="selected" class="panel">
          <header class="panel-head">
            <h2>{{ selected.title }}</h2>
            <StatusBadge :status="selected.status" :label="artifactStatusLabel[selected.status]" />
          </header>
          <img
            v-if="selected.asset_id"
            class="asset-preview"
            :src="assetFileUrl(selected.asset_id, selected.updated_at)"
            :alt="selected.title"
          />
          <p v-else class="body-text">{{ selected.body || "这条成果没有正文。" }}</p>
          <label>
            审核意见
            <textarea v-model="comment" rows="4" :disabled="busy" />
          </label>
          <div class="dialog-actions">
            <button type="button" class="primary" :disabled="busy" @click="decide('approve')">通过</button>
            <button type="button" :disabled="busy" @click="decide('request_changes')">要求修改</button>
          </div>
          <h3>审核历史</h3>
          <EmptyState v-if="reviews.length === 0" title="还没有历史决定" detail="通过或要求修改后，记录会留在这个版本上。" />
          <ul v-else class="plain-list">
            <li v-for="review in reviews" :key="review.id">
              <strong>{{ review.decision === "approve" ? "通过" : "要求修改" }}</strong>
              <span>{{ review.comment || "没有意见" }}</span>
            </li>
          </ul>
        </article>
      </div>
    </template>
  </section>
</template>
