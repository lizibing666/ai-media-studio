<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"
import { listAssetShots, type AssetShotLink } from "../api/shots"
import { ApiError } from "../api/client"
import {
  archiveAsset,
  assetFileUrl,
  linkAssetIdea,
  listAssets,
  listIdeas,
  readImageStatus,
  submitAssetReview,
  uploadAsset,
  type AssetRecord,
  type ContentIdea,
} from "../api/resources"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { assetKindLabel, assetReviewLabel, assetStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const route = useRoute()
const { projects, projectId, ensure, choose } = useProjects()
const items = ref<AssetRecord[]>([])
const linkedShots = ref<AssetShotLink[]>([])
const ideas = ref<ContentIdea[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const kind = ref("")
const status = ref("")
const ideaFilter = ref("")
const selected = ref<AssetRecord | null>(null)
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const archiveOpen = ref(false)
const logicalName = ref("")
const assetKind = ref("material")
const ideaId = ref("")
const shotKey = ref("")
const file = ref<File | null>(null)
const imageConfigured = ref(false)
const pageGuard = createRequestGuard()
const actionGuard = createRequestGuard()

const currentProject = computed(() => projects.value.find((item) => item.id === projectId.value) || null)

function explain(caught: unknown) {
  if (caught instanceof ApiError) return `${caught.message} 已重新读取服务器数据。`
  return "网络异常，已清除当前页面上的旧数据。"
}

function reviewLabel(item: AssetRecord) {
  if (!item.review_status) return "未提交"
  return assetReviewLabel[item.review_status] || item.review_status
}

function previewSrc(item: AssetRecord) {
  return assetFileUrl(item.id, item.updated_at)
}

function isImage(item: AssetRecord) {
  return (item.mime_type || "").startsWith("image/")
}

function isAudio(item: AssetRecord) {
  return item.kind === "audio" || (item.mime_type || "").startsWith("audio/")
}

async function loadIdeas(project: string, token: number) {
  const result = await listIdeas(project, 1, 100)
  if (!pageGuard.active(token) || projectId.value !== project) return
  ideas.value = result.items.filter((item) => item.status !== "archived")
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    try {
      const image = await readImageStatus()
      if (pageGuard.active(token)) imageConfigured.value = Boolean(image.configured)
    } catch {
      if (pageGuard.active(token)) imageConfigured.value = false
    }
    if (!projectId.value) {
      items.value = []
      ideas.value = []
      total.value = 0
      selected.value = null
      return
    }
    const scoped = projectId.value
    const result = await listAssets(
      scoped,
      page.value,
      pageSize,
      kind.value || undefined,
      status.value || undefined,
      ideaFilter.value || undefined,
    )
    if (!pageGuard.active(token) || scoped !== projectId.value) return
    items.value = result.items
    total.value = result.total
    const wanted = typeof route.query.asset === "string" ? route.query.asset : ""
    selected.value = result.items.find((item) => item.id === wanted)
      || result.items.find((item) => item.id === selected.value?.id)
      || result.items[0]
      || null
    if (selected.value) {
      ideaId.value = selected.value.content_idea_id || ""
      shotKey.value = selected.value.shot_key || ""
      await loadLinkedShots(selected.value.id, token)
    } else {
      linkedShots.value = []
    }
    await loadIdeas(scoped, token)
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

async function loadLinkedShots(assetId: string, token?: number) {
  try {
    const result = await listAssetShots(assetId)
    if (token !== undefined && !pageGuard.active(token)) return
    if (selected.value?.id !== assetId) return
    linkedShots.value = Array.isArray(result) ? result : []
  } catch {
    if (token !== undefined && !pageGuard.active(token)) return
    linkedShots.value = []
  }
}

function selectAsset(item: AssetRecord) {
  if (selected.value?.id === item.id) return
  actionGuard.invalidate()
  busy.value = false
  notice.value = ""
  selected.value = item
  ideaId.value = item.content_idea_id || ""
  shotKey.value = item.shot_key || ""
  linkedShots.value = []
  void loadLinkedShots(item.id)
}

function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] || null
  if (file.value && !logicalName.value.trim()) {
    logicalName.value = file.value.name.replace(/\.[^.]+$/, "")
  }
}

async function upload() {
  const project = projectId.value
  if (!project || !file.value || !logicalName.value.trim()) {
    notice.value = "请选择图片并填写素材名称。"
    return
  }
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await uploadAsset(project, {
      file: file.value,
      logical_name: logicalName.value.trim(),
      kind: assetKind.value,
      content_idea_id: ideaId.value || undefined,
      shot_key: shotKey.value,
    })
    if (!actionGuard.active(token) || projectId.value !== project) return
    logicalName.value = ""
    file.value = null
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

async function saveLink() {
  const asset = selected.value
  const project = projectId.value
  if (!asset || !ideaId.value) {
    notice.value = "请选择要关联的选题。"
    return
  }
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    const updated = await linkAssetIdea(asset.id, ideaId.value, shotKey.value)
    if (!sameAsset(token, project, asset.id)) return
    selected.value = updated
    await load()
  } catch (caught) {
    if (!sameAsset(token, project || "", asset.id)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

async function submitReview() {
  const asset = selected.value
  const project = projectId.value
  if (!asset) return
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    if (ideaId.value && (asset.content_idea_id !== ideaId.value || (asset.shot_key || "") !== shotKey.value.trim())) {
      await linkAssetIdea(asset.id, ideaId.value, shotKey.value)
    }
    const updated = await submitAssetReview(asset.id)
    if (!sameAsset(token, project, asset.id)) return
    selected.value = updated
    notice.value = "已提交审核。请到审核中心处理。"
    await load()
  } catch (caught) {
    if (!sameAsset(token, project || "", asset.id)) return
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
watch([projectId, kind, status, ideaFilter], (current, previous) => {
  page.value = 1
  if (!previous || current[0] !== previous[0]) {
    actionGuard.invalidate()
    busy.value = false
    archiveOpen.value = false
    selected.value = null
    ideaId.value = ""
    shotKey.value = ""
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
      <p class="fine-print">
        上传真实图片后写入本地存储并登记元数据。列表显示缩略图。镜头页可按镜头发起 AI 出图{{ imageConfigured ? "，当前已配置" : "，当前尚未配置，不能生成" }}。
      </p>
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
        <label>
          选题
          <select v-model="ideaFilter">
            <option value="">全部</option>
            <option v-for="idea in ideas" :key="idea.id" :value="idea.id">{{ idea.title }}</option>
          </select>
        </label>
      </div>
      <EmptyState v-if="!projectId" title="还没有项目" detail="素材挂在项目上。请先创建项目。" />
      <EmptyState v-else-if="total === 0" title="没有素材记录" detail="还没有已入库的图片或音频。下面可以上传真实文件。" />
      <div v-else class="split">
        <DataTable>
          <template #head>
            <th>预览</th>
            <th>名称</th>
            <th>类型</th>
            <th>审核</th>
            <th>状态</th>
          </template>
          <tr v-for="item in items" :key="item.id" :class="{ selected: selected?.id === item.id }" @click="selectAsset(item)">
            <td>
              <img
                v-if="item.preview_available && isImage(item)"
                class="asset-thumb"
                :src="previewSrc(item)"
                :alt="item.logical_name"
              />
              <span v-else-if="item.preview_available && isAudio(item)" class="thumb-fallback">音频</span>
              <span v-else class="thumb-fallback">无预览</span>
            </td>
            <td>{{ item.logical_name }}</td>
            <td>{{ assetKindLabel[item.kind] || item.kind }}</td>
            <td>
              <StatusBadge
                :status="item.review_status || 'draft'"
                :label="reviewLabel(item)"
              />
            </td>
            <td><StatusBadge :status="item.status" :label="assetStatusLabel[item.status] || item.status" /></td>
          </tr>
        </DataTable>
        <article v-if="selected" class="panel">
          <h2>{{ selected.logical_name }}</h2>
          <img
            v-if="selected.preview_available && isImage(selected)"
            class="asset-preview"
            :src="previewSrc(selected)"
            :alt="selected.logical_name"
          />
          <audio v-else-if="selected.preview_available && isAudio(selected)" controls :src="previewSrc(selected)" />
          <p class="fine-print">路径 {{ selected.storage_path }}</p>
          <p class="fine-print">
            {{ selected.format }} · {{ selected.byte_size }} 字节 · 版本 {{ selected.version }} · {{ selected.origin }}
            <template v-if="selected.shot_key"> · 镜头 {{ selected.shot_key }}</template>
          </p>
          <p class="fine-print">审核 {{ reviewLabel(selected) }}</p>
          <p v-if="linkedShots.length" class="fine-print">
            已关联镜头：
            <RouterLink
              v-for="link in linkedShots"
              :key="link.shot_id"
              class="text-button"
              :to="{ path: '/shots', query: { idea: link.content_idea_id, script: link.script_artifact_id, shot: link.shot_id } }"
            >
              {{ link.shot_key }}
            </RouterLink>
          </p>
          <p v-else class="fine-print">尚未关联到正式镜头。</p>
          <label>
            关联选题
            <select v-model="ideaId" :disabled="busy || selected.status === 'archived'">
              <option value="">未关联</option>
              <option v-for="idea in ideas" :key="idea.id" :value="idea.id">{{ idea.title }}</option>
            </select>
          </label>
          <label>
            镜头键
            <input v-model="shotKey" maxlength="80" placeholder="shot-01" :disabled="busy || selected.status === 'archived'" />
          </label>
          <div class="dialog-actions">
            <button type="button" :disabled="busy || selected.status === 'archived'" @click="saveLink">保存关联</button>
            <button
              type="button"
              class="primary"
              :disabled="busy || selected.status === 'archived' || selected.review_status === 'submitted' || selected.review_status === 'accepted'"
              @click="submitReview"
            >
              提交审核
            </button>
            <RouterLink
              v-if="selected.review_artifact_id"
              class="text-button"
              :to="{ path: '/reviews', query: { project: selected.project_id, artifact: selected.review_artifact_id } }"
            >
              打开审核
            </RouterLink>
            <button
              v-if="selected.status !== 'archived' && selected.project_id === projectId"
              type="button"
              :disabled="busy"
              @click="archiveOpen = true"
            >
              归档素材
            </button>
          </div>
        </article>
      </div>
      <div v-if="total > 0" class="pager">
        <button type="button" :disabled="page <= 1 || busy" @click="page -= 1; load()">上一页</button>
        <span>第 {{ page }} 页 · 共 {{ total }} 条</span>
        <button type="button" :disabled="page * pageSize >= total || busy" @click="page += 1; load()">下一页</button>
      </div>
      <form v-if="projectId" class="stack-form panel" @submit.prevent="upload">
        <h3>上传图片素材</h3>
        <p class="fine-print">文件写入本机 storage/，数据库只保存元数据。支持 PNG、JPEG、WebP、GIF，最大 8 MiB。</p>
        <p v-if="currentProject" class="fine-print">当前项目：{{ currentProject.title }}</p>
        <label>
          类型
          <select v-model="assetKind" :disabled="busy">
            <option value="material">素材</option>
            <option value="cover">封面</option>
          </select>
        </label>
        <label>名称<input v-model="logicalName" maxlength="200" :disabled="busy" /></label>
        <label>图片<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" :disabled="busy" @change="onFile" /></label>
        <label>
          选题
          <select v-model="ideaId" :disabled="busy">
            <option value="">稍后关联</option>
            <option v-for="idea in ideas" :key="idea.id" :value="idea.id">{{ idea.title }}</option>
          </select>
        </label>
        <label>镜头键<input v-model="shotKey" maxlength="80" placeholder="shot-01" :disabled="busy" /></label>
        <button type="submit" class="primary" :disabled="busy">上传</button>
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
