<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { ApiError } from "../api/client"
import { archiveAsset, createAsset, listAssets, type AssetRecord } from "../api/resources"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { assetKindLabel, assetStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const { projects, projectId, ensure, choose } = useProjects()
const items = ref<AssetRecord[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const kind = ref("")
const status = ref("")
const selected = ref<AssetRecord | null>(null)
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const archiveOpen = ref(false)
const logicalName = ref("")
const filename = ref("")
const format = ref("txt")
const byteSize = ref(0)
const assetKind = ref("material")
const pageGuard = createRequestGuard()
const actionGuard = createRequestGuard()

const currentProject = computed(() => projects.value.find((item) => item.id === projectId.value) || null)
const storagePath = computed(() => {
  const project = currentProject.value
  if (!project || !filename.value.trim()) return ""
  const root = assetKind.value === "audio" ? "audio" : assetKind.value === "video" ? "videos" : assetKind.value === "cover" ? "covers" : assetKind.value === "project_file" ? "projects" : "assets"
  return `${root}/${project.workspace_id}/${project.id}/${filename.value.trim()}`
})

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    if (!projectId.value) {
      items.value = []
      total.value = 0
      selected.value = null
      return
    }
    const scoped = projectId.value
    const result = await listAssets(scoped, page.value, pageSize, kind.value || undefined, status.value || undefined)
    if (!pageGuard.active(token) || scoped !== projectId.value) return
    items.value = result.items
    total.value = result.total
    selected.value = result.items.find((item) => item.id === selected.value?.id) || result.items[0] || null
  } catch (caught) {
    if (!pageGuard.active(token)) return
    items.value = []
    total.value = 0
    selected.value = null
    error.value = explain(caught)
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

function sameAsset(token: number, project: string, assetId: string) {
  return actionGuard.active(token)
    && projectId.value === project
    && selected.value?.id === assetId
    && selected.value.project_id === project
}

function selectAsset(item: AssetRecord) {
  if (selected.value?.id === item.id) return
  actionGuard.invalidate()
  busy.value = false
  notice.value = ""
  selected.value = item
}

async function register() {
  const project = projectId.value
  if (!project || !logicalName.value.trim() || !storagePath.value) {
    notice.value = "请填写素材名称和文件名。"
    return
  }
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await createAsset(project, {
      kind: assetKind.value,
      logical_name: logicalName.value.trim(),
      storage_path: storagePath.value,
      byte_size: Number(byteSize.value) || 0,
      format: format.value.trim(),
    })
    if (!actionGuard.active(token) || projectId.value !== project) return
    logicalName.value = ""
    filename.value = ""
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

async function confirmArchive() {
  const asset = selected.value
  const project = projectId.value
  archiveOpen.value = false
  if (!asset || asset.project_id !== project || !pageGuard.mounted) return
  const token = actionGuard.next()
  busy.value = true
  try {
    await archiveAsset(asset.id)
    if (!sameAsset(token, project, asset.id)) return
    if (items.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch (caught) {
    if (!sameAsset(token, project, asset.id)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

onMounted(load)
watch([projectId, kind, status], (current, previous) => {
  page.value = 1
  if (!previous || current[0] !== previous[0]) {
    actionGuard.invalidate()
    busy.value = false
    archiveOpen.value = false
    selected.value = null
  }
  void load()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p class="fine-print">这里只显示服务器已登记的素材。没有上传接口，列表为空时不会编造记录。</p>
      <div class="toolbar">
        <label>
          项目
          <select :value="projectId" @change="choose(($event.target as HTMLSelectElement).value)">
            <option v-if="projects.length === 0" value="">暂无项目</option>
            <option v-for="project in projects" :key="project.id" :value="project.id">{{ project.title }}</option>
          </select>
        </label>
        <label>
          类型
          <select v-model="kind">
            <option value="">全部</option>
            <option v-for="(label, value) in assetKindLabel" :key="value" :value="value">{{ label }}</option>
          </select>
        </label>
        <label>
          状态
          <select v-model="status">
            <option value="">全部</option>
            <option value="active">在用</option>
            <option value="archived">已归档</option>
          </select>
        </label>
      </div>
      <EmptyState v-if="!projectId" title="还没有项目" detail="素材登记挂在项目上。请先创建项目。" />
      <EmptyState v-else-if="total === 0" title="没有素材记录" detail="服务器没有返回素材。下面可以登记一条真实路径，失败会显示接口错误。" />
      <div v-else class="split">
        <DataTable>
          <template #head>
            <th>名称</th>
            <th>类型</th>
            <th>状态</th>
          </template>
          <tr v-for="item in items" :key="item.id" @click="selectAsset(item)">
            <td>{{ item.logical_name }}</td>
            <td>{{ assetKindLabel[item.kind] || item.kind }}</td>
            <td><StatusBadge :status="item.status" :label="assetStatusLabel[item.status] || item.status" /></td>
          </tr>
        </DataTable>
        <article v-if="selected" class="panel">
          <h2>{{ selected.logical_name }}</h2>
          <p class="fine-print">路径 {{ selected.storage_path }}</p>
          <p class="fine-print">{{ selected.format }} · {{ selected.byte_size }} 字节 · 版本 {{ selected.version }} · {{ selected.origin }}</p>
          <button v-if="selected.status !== 'archived' && selected.project_id === projectId" type="button" :disabled="busy" @click="archiveOpen = true">归档素材</button>
        </article>
      </div>
      <div v-if="total > 0" class="pager">
        <button type="button" :disabled="page <= 1 || busy" @click="page -= 1; load()">上一页</button>
        <span>第 {{ page }} 页 · 共 {{ total }} 条</span>
        <button type="button" :disabled="page * pageSize >= total || busy" @click="page += 1; load()">下一页</button>
      </div>
      <form v-if="projectId" class="stack-form panel" @submit.prevent="register">
        <h3>登记素材记录</h3>
        <p class="fine-print">这只向服务器登记路径，不会上传文件。路径必须落在该项目的存储目录内，否则接口会拒绝。</p>
        <label>
          类型
          <select v-model="assetKind" :disabled="busy">
            <option v-for="(label, value) in assetKindLabel" :key="value" :value="value">{{ label }}</option>
          </select>
        </label>
        <label>名称<input v-model="logicalName" maxlength="200" :disabled="busy" /></label>
        <label>文件名<input v-model="filename" placeholder="cover.png" :disabled="busy" /></label>
        <label>格式<input v-model="format" maxlength="32" :disabled="busy" /></label>
        <label>字节数<input v-model.number="byteSize" type="number" min="0" :disabled="busy" /></label>
        <p v-if="storagePath" class="fine-print">将提交：{{ storagePath }}</p>
        <button type="submit" class="primary" :disabled="busy">登记</button>
      </form>
    </template>
    <ConfirmDialog
      :open="archiveOpen"
      title="归档素材"
      message="归档后这条素材记录不能再修改。确定归档？"
      confirm-label="归档"
      @cancel="archiveOpen = false"
      @confirm="confirmArchive"
    />
  </section>
</template>
