<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { ApiError } from "../api/client"
import { archiveIdea, createIdea, getIdea, listIdeas, updateIdea, type ContentIdea } from "../api/resources"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { projectStatusLabel } from "../labels"
import { useProjects } from "../state/projects"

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
let loadSerial = 0

const visibleItems = () => {
  const text = keyword.value.trim()
  if (!text) return items.value
  return items.value.filter((item) => item.title.includes(text) || (item.brief || "").includes(text))
}

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

async function openIdea(id: string) {
  try {
    selected.value = await getIdea(id)
    title.value = selected.value.title
    brief.value = selected.value.brief || ""
    await router.replace({ query: { ...route.query, idea: id } })
  } catch (caught) {
    selected.value = null
    notice.value = explain(caught)
  }
}

async function load() {
  const serial = ++loadSerial
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (serial !== loadSerial) return
    if (!projectId.value) {
      items.value = []
      total.value = 0
      selected.value = null
      return
    }
    const scoped = projectId.value
    const result = await listIdeas(scoped, page.value, pageSize, status.value || undefined)
    if (serial !== loadSerial || scoped !== projectId.value) return
    items.value = result.items
    total.value = result.total
    const requested = String(route.query.idea || "")
    const target = result.items.find((item) => item.id === requested) || result.items[0]
    if (target) await openIdea(target.id)
    else selected.value = null
  } catch (caught) {
    if (serial !== loadSerial) return
    items.value = []
    total.value = 0
    selected.value = null
    error.value = explain(caught)
  } finally {
    if (serial === loadSerial) loading.value = false
  }
}

async function addIdea() {
  if (!projectId.value || !newTitle.value.trim()) {
    notice.value = "请先选择项目并填写选题标题。"
    return
  }
  busy.value = true
  notice.value = ""
  try {
    await createIdea(projectId.value, {
      title: newTitle.value.trim(),
      brief: newBrief.value.trim(),
      status: newStatus.value,
    })
    newTitle.value = ""
    newBrief.value = ""
    page.value = 1
    await load()
  } catch (caught) {
    notice.value = explain(caught)
    await load()
  } finally {
    busy.value = false
  }
}

async function saveIdea() {
  if (!selected.value || !title.value.trim()) {
    notice.value = "标题不能为空。"
    return
  }
  busy.value = true
  notice.value = ""
  try {
    await updateIdea(selected.value.id, { title: title.value.trim(), brief: brief.value.trim() })
    await load()
  } catch (caught) {
    notice.value = explain(caught)
    await load()
  } finally {
    busy.value = false
  }
}

async function confirmArchive() {
  archiveOpen.value = false
  if (!selected.value) return
  busy.value = true
  try {
    await archiveIdea(selected.value.id)
    if (items.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch (caught) {
    notice.value = explain(caught)
    await load()
  } finally {
    busy.value = false
  }
}

onMounted(load)
watch(projectId, () => {
  page.value = 1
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
            <tr v-for="item in visibleItems()" :key="item.id" :class="{ selected: selected?.id === item.id }" @click="openIdea(item.id)">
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
        <section v-if="selected" class="panel">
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
