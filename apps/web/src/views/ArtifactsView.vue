<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute, useRouter } from "vue-router"
import { ApiError } from "../api/client"
import { assetFileUrl, listIdeas, type ContentIdea } from "../api/resources"
import {
  listArtifacts,
  listReviews,
  submitArtifact,
  type ArtifactVersion,
  type ReviewRecord,
} from "../api/workflows"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { artifactStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const route = useRoute()
const router = useRouter()
const { projects, projectId, ensure, choose } = useProjects()
const ideas = ref<ContentIdea[]>([])
const ideaId = ref("")
const items = ref<ArtifactVersion[]>([])
const total = ref(0)
const page = ref(1)
const selected = ref<ArtifactVersion | null>(null)
const reviews = ref<ReviewRecord[]>([])
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const typeFilter = ref("")
const keyFilter = ref("")
const shownId = ref("")
const pageGuard = createRequestGuard()
const artifactGuard = createRequestGuard()
const reviewGuard = createRequestGuard()
const actionGuard = createRequestGuard()

const history = computed(() => {
  if (!selected.value) return []
  return items.value
    .filter((item) => item.artifact_type === selected.value?.artifact_type && item.artifact_key === selected.value?.artifact_key)
    .sort((left, right) => left.version - right.version)
})

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

function clearArtifactSelection() {
  selected.value = null
  shownId.value = ""
  reviews.value = []
}

function releaseAction() {
  actionGuard.invalidate()
  busy.value = false
}

function sameArtifact(token: number, project: string, idea: string, artifactId: string) {
  return actionGuard.active(token)
    && projectId.value === project
    && ideaId.value === idea
    && selected.value?.id === artifactId
    && shownId.value === artifactId
}

async function changeIdea() {
  releaseAction()
  const token = artifactGuard.next()
  reviewGuard.invalidate()
  page.value = 1
  notice.value = ""
  items.value = []
  total.value = 0
  clearArtifactSelection()
  try {
    await loadArtifacts(token)
  } catch (caught) {
    if (!artifactGuard.active(token)) return
    items.value = []
    total.value = 0
    clearArtifactSelection()
    notice.value = explain(caught)
  }
}

async function show(item: ArtifactVersion) {
  const token = reviewGuard.next()
  const project = projectId.value
  const idea = ideaId.value
  selected.value = item
  shownId.value = item.id
  reviews.value = []
  try {
    if (item.status !== "draft") {
      const result = await listReviews(item.id)
      if (!reviewGuard.active(token) || project !== projectId.value || idea !== ideaId.value || selected.value?.id !== item.id) return
      reviews.value = result.items
    }
    if (!reviewGuard.active(token) || selected.value?.id !== item.id) return
    await router.replace({ query: { idea: ideaId.value, artifact: item.id } })
  } catch (caught) {
    if (!reviewGuard.active(token)) return
    reviews.value = []
    notice.value = explain(caught)
  }
}

async function pick(item: ArtifactVersion) {
  if (item.id === shownId.value && selected.value?.id === item.id) return
  releaseAction()
  notice.value = ""
  await show(item)
}

async function turn(next: number) {
  const token = artifactGuard.next()
  const previous = page.value
  page.value = next
  try {
    await loadArtifacts(token)
  } catch (caught) {
    if (!artifactGuard.active(token)) return
    page.value = previous
    notice.value = explain(caught)
  }
}

async function loadArtifacts(token: number) {
  const idea = ideaId.value
  const requestedPage = page.value
  if (!idea) {
    if (!artifactGuard.active(token)) return
    items.value = []
    total.value = 0
    clearArtifactSelection()
    return
  }
  let result: Awaited<ReturnType<typeof listArtifacts>>
  try {
    result = await listArtifacts(idea, requestedPage)
  } catch (caught) {
    if (!artifactGuard.active(token)) return
    throw caught
  }
  if (!artifactGuard.active(token) || idea !== ideaId.value || requestedPage !== page.value) return
  const filtered = result.items.filter((item) => {
    if (typeFilter.value && item.artifact_type !== typeFilter.value) return false
    if (keyFilter.value.trim() && !item.artifact_key.includes(keyFilter.value.trim())) return false
    return true
  })
  items.value = result.items
  total.value = result.total
  const requested = String(route.query.artifact || "")
  const target = filtered.find((item) => item.id === requested) || filtered[0] || null
  if (target) await show(target)
  else if (artifactGuard.active(token)) clearArtifactSelection()
}

async function load() {
  const token = pageGuard.next()
  artifactGuard.invalidate()
  reviewGuard.invalidate()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    if (!projectId.value) {
      ideas.value = []
      ideaId.value = ""
      items.value = []
      total.value = 0
      clearArtifactSelection()
      return
    }
    const scoped = projectId.value
    const ideaPage = await listIdeas(scoped, 1, 100)
    if (!pageGuard.active(token) || scoped !== projectId.value) return
    ideas.value = ideaPage.items
    const requested = String(route.query.idea || "")
    ideaId.value = ideaPage.items.some((item) => item.id === requested) ? requested : ideaPage.items[0]?.id || ""
    const artifactToken = artifactGuard.next()
    await loadArtifacts(artifactToken)
  } catch (caught) {
    if (!pageGuard.active(token)) return
    ideas.value = []
    items.value = []
    total.value = 0
    clearArtifactSelection()
    error.value = explain(caught)
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function submit() {
  const artifact = selected.value
  const project = projectId.value
  const idea = ideaId.value
  if (!artifact || artifact.id !== shownId.value || !idea || !pageGuard.mounted) return
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await submitArtifact(artifact.id)
    if (!sameArtifact(token, project, idea, artifact.id)) return
    await load()
  } catch (caught) {
    if (!sameArtifact(token, project, idea, artifact.id)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

onMounted(load)
watch(projectId, () => {
  releaseAction()
  page.value = 1
  ideaId.value = ""
  items.value = []
  total.value = 0
  clearArtifactSelection()
  void load()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p class="fine-print">成果按选题读取。没有跨选题列表接口，请先选择项目和选题。</p>
      <div class="toolbar">
        <label>
          项目
          <select :value="projectId" @change="choose(($event.target as HTMLSelectElement).value)">
            <option v-if="projects.length === 0" value="">暂无项目</option>
            <option v-for="project in projects" :key="project.id" :value="project.id">{{ project.title }}</option>
          </select>
        </label>
        <label>
          选题
          <select v-model="ideaId" @change="changeIdea">
            <option v-if="ideas.length === 0" value="">暂无选题</option>
            <option v-for="idea in ideas" :key="idea.id" :value="idea.id">{{ idea.title }}</option>
          </select>
        </label>
        <label>
          类型
          <select v-model="typeFilter">
            <option value="">全部</option>
            <option value="topic_brief">选题简报</option>
            <option value="research_report">研究</option>
            <option value="script">文稿</option>
            <option value="storyboard">分镜</option>
            <option value="voiceover_script">口播</option>
            <option value="shot_image">镜头图片</option>
          </select>
        </label>
        <label>成果键<input v-model="keyFilter" placeholder="当前页筛选" /></label>
      </div>
      <EmptyState v-if="!ideaId" title="暂无成果" detail="当前项目没有选题，或选题下还没有成果。" />
      <EmptyState v-else-if="total === 0" title="这个选题还没有成果" detail="成果由工作流节点生成，或在执行控制台另存新版本。" />
      <div v-else class="split">
        <DataTable>
          <template #head>
            <th>标题</th>
            <th>版本</th>
            <th>状态</th>
          </template>
          <tr
            v-for="item in items.filter((row) => (!typeFilter || row.artifact_type === typeFilter) && (!keyFilter.trim() || row.artifact_key.includes(keyFilter.trim())))"
            :key="item.id"
            @click="pick(item)"
          >
            <td>{{ item.title }}</td>
            <td>v{{ item.version }} · {{ item.artifact_key }}</td>
            <td><StatusBadge :status="item.status" :label="artifactStatusLabel[item.status]" /></td>
          </tr>
        </DataTable>
        <article v-if="selected" class="panel">
          <header class="panel-head">
            <h2>{{ selected.title }} · v{{ selected.version }}</h2>
            <StatusBadge :status="selected.status" :label="artifactStatusLabel[selected.status]" />
          </header>
          <RouterLink
            v-if="selected.artifact_type === 'script' && selected.status === 'accepted' && selected.id === shownId"
            class="text-button"
            :to="{ path: '/shots', query: { idea: ideaId, script: selected.id } }"
          >
            进入镜头管理
          </RouterLink>
          <img
            v-if="selected.asset_id"
            class="asset-preview"
            :src="assetFileUrl(selected.asset_id, selected.updated_at)"
            :alt="selected.title"
          />
          <p v-else class="body-text">{{ selected.body || "这条成果没有正文。" }}</p>
          <button v-if="selected.status === 'draft' && selected.id === shownId" type="button" class="primary" :disabled="busy" @click="submit">提交审核</button>
          <h3>版本历史</h3>
          <ul class="plain-list">
            <li v-for="item in history" :key="item.id">
              <span>v{{ item.version }} · {{ artifactStatusLabel[item.status] }}</span>
              <span>{{ item.body || "无正文" }}</span>
            </li>
          </ul>
          <h3>审核记录</h3>
          <EmptyState v-if="reviews.length === 0" title="还没有审核记录" detail="审核历史按这一条成果版本读取。" />
          <ul v-else class="plain-list">
            <li v-for="review in reviews" :key="review.id">
              <strong>{{ review.decision === "approve" ? "通过" : "要求修改" }}</strong>
              <span>{{ review.comment || "没有意见" }}</span>
            </li>
          </ul>
          <div class="pager">
            <button type="button" :disabled="page <= 1 || busy" @click="turn(page - 1)">上一页</button>
            <span>共 {{ total }} 条</span>
            <button type="button" :disabled="page * 100 >= total || busy" @click="turn(page + 1)">下一页</button>
          </div>
        </article>
      </div>
    </template>
  </section>
</template>
