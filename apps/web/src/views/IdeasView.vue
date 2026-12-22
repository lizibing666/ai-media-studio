<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { RouterLink, useRoute, useRouter } from "vue-router"
import { ApiError } from "../api/client"
import {
  archiveIdea,
  createIdea,
  generateScript,
  getIdea,
  listIdeas,
  readAiStatus,
  updateIdea,
  type AiStatus,
  type ContentIdea,
} from "../api/resources"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { projectStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const route = useRoute()
const router = useRouter()
const { projects, projectId, ensure, choose } = useProjects()
const items = ref<ContentIdea[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const status = ref("")
const keyword = ref("")
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const selected = ref<ContentIdea | null>(null)
const title = ref("")
const brief = ref("")
const newTitle = ref("")
const newBrief = ref("")
const newStatus = ref<"draft" | "active">("draft")
const archiveOpen = ref(false)
const instruction = ref("")
const generatedId = ref("")
const aiStatus = ref<AiStatus | null>(null)
const detailId = ref("")
const listGuard = createRequestGuard()
const detailGuard = createRequestGuard()
const actionGuard = createRequestGuard()

const visibleItems = () => {
  const text = keyword.value.trim()
  if (!text) return items.value
  return items.value.filter((item) => item.title.includes(text) || (item.brief || "").includes(text))
}

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

function sameIdea(token: number, project: string, ideaId: string) {
  return actionGuard.active(token)
    && projectId.value === project
    && detailId.value === ideaId
    && selected.value?.id === ideaId
    && selected.value.project_id === project
}

function selectIdea(id: string) {
  if (detailId.value !== id) {
    actionGuard.invalidate()
    busy.value = false
    notice.value = ""
  }
  return openIdea(id)
}

async function openIdea(id: string) {
  const token = detailGuard.next()
  const project = projectId.value
  detailId.value = id
  try {
    const idea = await getIdea(id)
    if (!detailGuard.active(token) || project !== projectId.value || detailId.value !== id) return
    selected.value = idea
    title.value = idea.title
    brief.value = idea.brief || ""
    generatedId.value = ""
    instruction.value = ""
    await router.replace({ query: { ...route.query, idea: id } })
  } catch (caught) {
    if (!detailGuard.active(token) || detailId.value !== id) return
    selected.value = null
    notice.value = explain(caught)
  }
}

async function load() {
  const token = listGuard.next()
  detailGuard.invalidate()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!listGuard.active(token)) return
    try {
      const status = await readAiStatus()
      if (listGuard.active(token)) aiStatus.value = status
    } catch {
      if (listGuard.active(token)) aiStatus.value = { configured: false, provider: "", model: "" }
    }
    if (!projectId.value) {
      items.value = []
      total.value = 0
      selected.value = null
      detailId.value = ""
      return
    }
    const scoped = projectId.value
    const result = await listIdeas(scoped, page.value, pageSize, status.value || undefined)
    if (!listGuard.active(token) || scoped !== projectId.value) return
    items.value = result.items
    total.value = result.total
    const requested = String(route.query.idea || "")
    const target = result.items.find((item) => item.id === requested) || result.items[0]
    if (!listGuard.active(token)) return
    if (target) await openIdea(target.id)
    else {
      selected.value = null
      detailId.value = ""
    }
  } catch (caught) {
    if (!listGuard.active(token)) return
    items.value = []
    total.value = 0
    selected.value = null
    detailId.value = ""
    error.value = explain(caught)
  } finally {
    if (listGuard.active(token)) loading.value = false
  }
}

async function addIdea() {
  if (!projectId.value || !newTitle.value.trim()) {
    notice.value = "请先选择项目并填写选题标题。"
    return
  }
  const project = projectId.value
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await createIdea(project, {
      title: newTitle.value.trim(),
      brief: newBrief.value.trim(),
      status: newStatus.value,
    })
    if (!actionGuard.active(token) || projectId.value !== project) return
    newTitle.value = ""
    newBrief.value = ""
    page.value = 1
    await load()
  } catch (caught) {
    if (!actionGuard.active(token) || projectId.value !== project) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

function actionableIdea() {
  const idea = selected.value
  if (!idea || idea.id !== detailId.value || idea.project_id !== projectId.value) return null
  return idea
}

async function saveIdea() {
  const idea = actionableIdea()
  const project = projectId.value
  if (!idea || !title.value.trim()) {
    notice.value = idea ? "标题不能为空。" : "当前选题已经变化，请重新选择。"
    return
  }
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await updateIdea(idea.id, { title: title.value.trim(), brief: brief.value.trim() })
    if (!sameIdea(token, project, idea.id)) return
    await load()
  } catch (caught) {
    if (!sameIdea(token, project, idea.id)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

async function createScript() {
  const idea = actionableIdea()
  const project = projectId.value
  if (!idea) {
    notice.value = "当前选题已经变化，请重新选择。"
    return
  }
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  generatedId.value = ""
  try {
    const artifact = await generateScript(idea.id, instruction.value)
    if (!sameIdea(token, project, idea.id)) return
    generatedId.value = artifact.id
    notice.value = `已保存脚本草稿 v${artifact.version}。提交审核前仍是草稿，不会自动通过。`
  } catch (caught) {
    if (!sameIdea(token, project, idea.id)) return
    generatedId.value = ""
    notice.value = explain(caught)
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

async function confirmArchive() {
  const idea = actionableIdea()
  const project = projectId.value
  archiveOpen.value = false
  if (!idea) return
  const token = actionGuard.next()
  busy.value = true
  try {
    await archiveIdea(idea.id)
    if (!sameIdea(token, project, idea.id)) return
    if (items.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch (caught) {
    if (!sameIdea(token, project, idea.id)) return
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
  page.value = 1
  selected.value = null
  detailId.value = ""
  archiveOpen.value = false
  void load()
})
watch(status, () => {
  page.value = 1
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
        <label>
          状态
          <select v-model="status">
            <option value="">全部</option>
            <option value="draft">草稿</option>
            <option value="active">进行中</option>
            <option value="archived">已归档</option>
          </select>
        </label>
        <label>
          当前页筛选
          <input v-model="keyword" placeholder="标题或简介" />
        </label>
      </div>
      <p v-if="keyword.trim()" class="fine-print">搜索只过滤已经加载的这一页，接口没有关键词参数。</p>
      <EmptyState v-if="projects.length === 0" title="还没有项目" detail="请先在工作台创建项目。选题接口挂在项目下面。" />
      <EmptyState v-else-if="total === 0" title="这个项目还没有选题" detail="下面可以直接创建。归档项目会被服务器拒绝。" />
      <div v-else class="split">
        <section class="panel">
          <DataTable>
            <template #head>
              <th>标题</th>
              <th>状态</th>
              <th>更新</th>
            </template>
            <tr v-for="item in visibleItems()" :key="item.id" :class="{ selected: selected?.id === item.id }" @click="selectIdea(item.id)">
              <td>{{ item.title }}</td>
              <td><StatusBadge :status="item.status" :label="projectStatusLabel[item.status] || item.status" /></td>
              <td>{{ new Date(item.updated_at).toLocaleString() }}</td>
            </tr>
          </DataTable>
          <div class="pager">
            <button type="button" :disabled="page <= 1 || busy" @click="page -= 1; load()">上一页</button>
            <span>第 {{ page }} 页 · 共 {{ total }} 条</span>
            <button type="button" :disabled="page * pageSize >= total || busy" @click="page += 1; load()">下一页</button>
          </div>
        </section>
        <section v-if="selected && selected.id === detailId" class="panel">
          <header class="panel-head">
            <h2>{{ selected.title }}</h2>
            <StatusBadge :status="selected.status" :label="projectStatusLabel[selected.status] || selected.status" />
          </header>
          <p class="fine-print">{{ selected.brief || "没有简介" }}</p>
          <form v-if="selected.status !== 'archived'" class="stack-form" @submit.prevent="saveIdea">
            <label>标题<input v-model="title" maxlength="200" :disabled="busy" /></label>
            <label>简介<textarea v-model="brief" rows="4" :disabled="busy" /></label>
            <button type="submit" class="primary" :disabled="busy">保存</button>
            <button type="button" :disabled="busy" @click="archiveOpen = true">归档选题</button>
          </form>
          <p v-else class="fine-print">已归档选题不能再修改。</p>
          <form v-if="selected.status !== 'archived'" class="stack-form" @submit.prevent="createScript">
            <h3>生成脚本</h3>
            <p class="fine-print">
              调用服务端模型适配层，把返回正文保存为脚本草稿。未配置模型时不会写入成果，也不会用本地假文稿代替。
            </p>
            <p v-if="aiStatus && !aiStatus.configured" class="fine-print">模型适配层尚未配置。请在本机 `.env` 填写真实提供方后再生成。</p>
            <p v-else-if="aiStatus?.configured" class="fine-print">当前模型：{{ aiStatus.provider }} / {{ aiStatus.model }}</p>
            <label>补充说明<textarea v-model="instruction" rows="3" maxlength="2000" :disabled="busy" /></label>
            <button type="submit" class="primary" :disabled="busy || aiStatus?.configured === false">生成脚本草稿</button>
            <RouterLink
              v-if="generatedId"
              :to="{ path: '/artifacts', query: { idea: selected.id, artifact: generatedId } }"
            >
              查看刚生成的脚本
            </RouterLink>
          </form>
        </section>
      </div>
      <form v-if="projectId" class="stack-form panel" @submit.prevent="addIdea">
        <h3>创建选题</h3>
        <label>标题<input v-model="newTitle" maxlength="200" :disabled="busy" /></label>
        <label>简介<textarea v-model="newBrief" rows="3" :disabled="busy" /></label>
        <label>
          初始状态
          <select v-model="newStatus" :disabled="busy">
            <option value="draft">草稿</option>
            <option value="active">进行中</option>
          </select>
        </label>
        <button type="submit" class="primary" :disabled="busy">创建选题</button>
      </form>
    </template>
    <ConfirmDialog
      :open="archiveOpen"
      title="归档选题"
      message="归档后不能再修改这个选题，也不能继续写入成果。确定归档？"
      confirm-label="归档"
      @cancel="archiveOpen = false"
      @confirm="confirmArchive"
    />
  </section>
</template>
