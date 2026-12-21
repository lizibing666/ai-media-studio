<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { ApiError } from "../api/client"
import { listIdeas, type ContentIdea } from "../api/resources"
import {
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

const { projects, projectId, ensure, choose } = useProjects()
const ideas = ref<ContentIdea[]>([])
const pending = ref<PendingItem[]>([])
const selected = ref<PendingItem | null>(null)
const reviews = ref<ReviewRecord[]>([])
const comment = ref("")
const partial = ref(false)
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const pageGuard = createRequestGuard()
const reviewGuard = createRequestGuard()
const actionGuard = createRequestGuard()

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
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

async function openItem(item: PendingItem) {
  const token = reviewGuard.next()
  const project = projectId.value
  selected.value = item
  comment.value = ""
  reviews.value = []
  try {
    const result = await listReviews(item.id)
    if (!reviewGuard.active(token) || project !== projectId.value || selected.value?.id !== item.id) return
    reviews.value = result.items
  } catch (caught) {
    if (!reviewGuard.active(token)) return
    reviews.value = []
    notice.value = explain(caught)
  }
}

async function load() {
  const token = pageGuard.next()
  reviewGuard.invalidate()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    if (!projectId.value) {
      ideas.value = []
      pending.value = []
      selected.value = null
      reviews.value = []
      return
    }
    const scoped = projectId.value
    const ideaPage = await listIdeas(scoped, 1, 100)
    if (!pageGuard.active(token) || scoped !== projectId.value) return
    ideas.value = ideaPage.items
    partial.value = ideaPage.total > ideaPage.items.length
    const queue: PendingItem[] = []
    for (const idea of ideaPage.items) {
      const page = await listArtifacts(idea.id)
      if (!pageGuard.active(token) || scoped !== projectId.value) return
      if ((page.total ?? page.items.length) > page.items.length) partial.value = true
      for (const item of page.items) {
        if (item.status === "submitted") queue.push({ ...item, ideaTitle: idea.title })
      }
    }
    if (!pageGuard.active(token) || scoped !== projectId.value) return
    pending.value = queue
    if (queue[0]) await openItem(queue[0])
    else {
      selected.value = null
      reviews.value = []
    }
  } catch (caught) {
    if (!pageGuard.active(token)) return
    pending.value = []
    selected.value = null
    reviews.value = []
    error.value = explain(caught)
  } finally {
    if (pageGuard.active(token)) loading.value = false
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
    if (!sameReview(token, project, item.id)) return
    await load()
  } catch (caught) {
    if (!sameReview(token, project, item.id)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

onMounted(load)
watch(projectId, () => {
  actionGuard.invalidate()
  busy.value = false
  selected.value = null
  reviews.value = []
  pending.value = []
  comment.value = ""
  void load()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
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
        待审核列表来自当前项目已加载选题的成果。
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
          <p class="body-text">{{ selected.body || "这条成果没有正文。" }}</p>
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
