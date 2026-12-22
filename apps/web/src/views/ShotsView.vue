<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute, useRouter } from "vue-router"
import { ApiError } from "../api/client"
import { assetFileUrl, listAssets, listIdeas, readImageStatus, type AssetRecord, type ContentIdea } from "../api/resources"
import {
  addShot,
  createShotBreakdown,
  deleteShot,
  getShotBreakdown,
  getShotImageGeneration,
  linkShotAsset,
  reorderShots,
  retryImageGeneration,
  startShotImageGeneration,
  unlinkShotAsset,
  updateShot,
  type ImageGenerationTask,
  type ScriptShot,
  type ShotBreakdown,
} from "../api/shots"
import { getArtifact, listAllArtifacts, type ArtifactVersion } from "../api/workflows"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { imageGenerationStatusLabel, requirementStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const route = useRoute()
const router = useRouter()
const { projects, projectId, ensure, choose } = useProjects()
const ideas = ref<ContentIdea[]>([])
const ideaId = ref("")
const scripts = ref<ArtifactVersion[]>([])
const scriptId = ref("")
const breakdown = ref<ShotBreakdown | null>(null)
const selectedId = ref("")
const assets = ref<AssetRecord[]>([])
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const replaceOpen = ref(false)
const deleteOpen = ref(false)
const addOpen = ref(false)
const pickAssetId = ref("")
const generation = ref<ImageGenerationTask | null>(null)
const imageConfigured = ref(false)
const imageModel = ref("")
const regenerateOpen = ref(false)
const unknownRetryOpen = ref(false)
const draft = ref({
  narration: "",
  visual_description: "",
  scene_description: "",
  duration_seconds: 4,
  shot_type: "",
  image_prompt: "",
  material_name: "",
})
const createDraft = ref({
  narration: "",
  visual_description: "",
  scene_description: "",
  duration_seconds: 4,
  shot_type: "中景",
  image_prompt: "",
  material_name: "",
})
const pageGuard = createRequestGuard()
const actionGuard = createRequestGuard()

const selected = computed(() => breakdown.value?.shots.find((item) => item.id === selectedId.value) || null)
const acceptedCount = computed(
  () => breakdown.value?.shots.filter((item) => item.requirement.status === "accepted").length || 0,
)
const linkableAssets = computed(() =>
  assets.value.filter((item) => item.status !== "archived" && item.preview_available),
)

function explain(caught: unknown) {
  if (caught instanceof ApiError) {
    const mapped: Record<string, string> = {
      image_not_configured: "图片生成尚未配置，未调用供应商。",
      image_generation_retry_blocked: "上次供应商结果不明确。确认后才会再次调用，避免重复付费。",
      image_generation_retry_limit: "这个生成任务已达到重试上限。",
      image_generation_confirm_required: "当前镜头已有生成结果。确认后才会再次调用供应商。",
    }
    return `${mapped[caught.code] || caught.message} 已重新读取服务器数据。`
  }
  return "网络异常，已清除当前页面上的旧数据。"
}

function fillDraft(shot: ScriptShot | null) {
  if (!shot) return
  draft.value = {
    narration: shot.narration,
    visual_description: shot.visual_description,
    scene_description: shot.scene_description,
    duration_seconds: shot.duration_seconds,
    shot_type: shot.shot_type || "",
    image_prompt: shot.image_prompt,
    material_name: shot.requirement.name,
  }
}

function queryText(name: string) {
  const value = route.query[name]
  return typeof value === "string" ? value : ""
}

async function loadIdeas(project: string, token: number) {
  const result = await listIdeas(project, 1, 100)
  if (!pageGuard.active(token) || projectId.value !== project) return
  ideas.value = result.items.filter((item) => item.status !== "archived")
  const wanted = queryText("idea")
  if (wanted && ideas.value.some((item) => item.id === wanted)) ideaId.value = wanted
  else if (!ideas.value.some((item) => item.id === ideaId.value)) ideaId.value = ideas.value[0]?.id || ""
}

async function loadScripts(token: number) {
  scripts.value = []
  if (!ideaId.value) return
  const items = await listAllArtifacts(ideaId.value)
  if (!pageGuard.active(token)) return
  scripts.value = items.filter((item) => item.artifact_type === "script" && item.status === "accepted")
  const wanted = queryText("script")
  if (wanted && scripts.value.some((item) => item.id === wanted)) scriptId.value = wanted
  else if (wanted) {
    try {
      const artifact = await getArtifact(wanted)
      if (!pageGuard.active(token)) return
      if (artifact.artifact_type === "script" && artifact.status === "accepted") {
        scripts.value = [artifact, ...scripts.value.filter((item) => item.id !== artifact.id)]
        scriptId.value = artifact.id
        if (artifact.content_idea_id) ideaId.value = artifact.content_idea_id
        return
      }
    } catch {
      /* keep list selection */
    }
  }
  if (!scripts.value.some((item) => item.id === scriptId.value)) scriptId.value = scripts.value[0]?.id || ""
}

async function loadBreakdown(token: number) {
  breakdown.value = null
  selectedId.value = ""
  if (!scriptId.value) return
  try {
    const result = await getShotBreakdown(scriptId.value)
    if (!pageGuard.active(token)) return
    breakdown.value = result
    const wanted = queryText("shot")
    selectedId.value = result.shots.some((item) => item.id === wanted) ? wanted : result.shots[0]?.id || ""
    fillDraft(result.shots.find((item) => item.id === selectedId.value) || null)
  } catch (caught) {
    if (!pageGuard.active(token)) return
    if (caught instanceof ApiError && caught.status === 404) {
      breakdown.value = null
      return
    }
    throw caught
  }
}

async function loadImageStatus(token: number) {
  try {
    const status = await readImageStatus()
    if (!pageGuard.active(token)) return
    imageConfigured.value = status.configured
    imageModel.value = status.model
  } catch {
    if (!pageGuard.active(token)) return
    imageConfigured.value = false
    imageModel.value = ""
  }
}

async function loadGeneration(token: number) {
  generation.value = null
  if (!selectedId.value) return
  try {
    const result = await getShotImageGeneration(selectedId.value)
    if (!pageGuard.active(token)) return
    generation.value = result
  } catch (caught) {
    if (!pageGuard.active(token)) return
    if (caught instanceof ApiError && caught.status === 404) {
      generation.value = null
      return
    }
    throw caught
  }
}

async function loadAssets(token: number) {
  assets.value = []
  if (!projectId.value) return
  const page = await listAssets(projectId.value, 1, 100, undefined, "active", ideaId.value || undefined)
  if (!pageGuard.active(token)) return
  const extra = await listAssets(projectId.value, 1, 100, undefined, "active")
  if (!pageGuard.active(token)) return
  const merged = new Map<string, AssetRecord>()
  for (const item of [...page.items, ...extra.items]) merged.set(item.id, item)
  assets.value = [...merged.values()]
}

async function syncQuery() {
  await router.replace({
    query: {
      ...(ideaId.value ? { idea: ideaId.value } : {}),
      ...(scriptId.value ? { script: scriptId.value } : {}),
      ...(selectedId.value ? { shot: selectedId.value } : {}),
    },
  })
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  notice.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    if (!projectId.value) {
      ideas.value = []
      scripts.value = []
      breakdown.value = null
      return
    }
    await loadIdeas(projectId.value, token)
    await loadScripts(token)
    await loadBreakdown(token)
    await loadAssets(token)
    await loadImageStatus(token)
    await loadGeneration(token)
    if (!pageGuard.active(token)) return
    await syncQuery()
  } catch (caught) {
    if (!pageGuard.active(token)) return
    error.value = explain(caught)
    breakdown.value = null
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function reloadBreakdown() {
  const token = pageGuard.next()
  try {
    await loadBreakdown(token)
    await loadAssets(token)
    await loadGeneration(token)
    await syncQuery()
  } catch (caught) {
    notice.value = explain(caught)
    await load()
  }
}

async function runAction(work: () => Promise<void>) {
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await work()
  } catch (caught) {
    if (!actionGuard.active(token)) return
    notice.value = explain(caught)
    await reloadBreakdown()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

async function startBreakdown(confirmReplace = false) {
  if (!scriptId.value || busy.value) return
  await runAction(async () => {
    try {
      breakdown.value = await createShotBreakdown(scriptId.value, {
        regenerate: Boolean(breakdown.value),
        confirm_replace: confirmReplace,
      })
      selectedId.value = breakdown.value.shots[0]?.id || ""
      fillDraft(breakdown.value.shots[0] || null)
      notice.value = breakdown.value.shot_count ? `已保存 ${breakdown.value.shot_count} 个镜头。` : "拆镜头完成。"
      await syncQuery()
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "shot_breakdown_protected") {
        replaceOpen.value = true
        notice.value = "已有人工修改或关联素材，确认后才能重新拆分。"
        return
      }
      throw caught
    }
  })
}

async function saveShot() {
  if (!selected.value || busy.value) return
  const shotId = selected.value.id
  await runAction(async () => {
    const saved = await updateShot(shotId, {
      narration: draft.value.narration,
      visual_description: draft.value.visual_description,
      scene_description: draft.value.scene_description,
      duration_seconds: Number(draft.value.duration_seconds),
      shot_type: draft.value.shot_type || null,
      image_prompt: draft.value.image_prompt,
      material_name: draft.value.material_name,
    })
    if (breakdown.value) {
      breakdown.value = {
        ...breakdown.value,
        protected: true,
        shots: breakdown.value.shots.map((item) => (item.id === saved.id ? saved : item)),
      }
    }
    fillDraft(saved)
    notice.value = "镜头已保存。"
  })
}

async function moveShot(offset: number) {
  if (!breakdown.value || !selected.value || busy.value) return
  const ids = breakdown.value.shots.map((item) => item.id)
  const index = ids.indexOf(selected.value.id)
  const next = index + offset
  if (index < 0 || next < 0 || next >= ids.length) return
  const swapped = [...ids]
  const current = swapped[index]
  swapped[index] = swapped[next]
  swapped[next] = current
  await runAction(async () => {
    breakdown.value = await reorderShots(breakdown.value!.id, swapped)
    fillDraft(selected.value)
    notice.value = "镜头顺序已更新。"
  })
}

async function confirmDelete() {
  if (!selected.value) return
  const shotId = selected.value.id
  deleteOpen.value = false
  await runAction(async () => {
    breakdown.value = await deleteShot(shotId)
    selectedId.value = breakdown.value.shots[0]?.id || ""
    fillDraft(breakdown.value.shots[0] || null)
    notice.value = "镜头已删除。"
    await syncQuery()
  })
}

async function submitAdd() {
  if (!breakdown.value || busy.value) return
  addOpen.value = false
  await runAction(async () => {
    breakdown.value = await addShot(breakdown.value!.id, {
      ...createDraft.value,
      duration_seconds: Number(createDraft.value.duration_seconds),
    })
    const last = breakdown.value.shots[breakdown.value.shots.length - 1]
    selectedId.value = last?.id || ""
    fillDraft(last || null)
    notice.value = "已新增镜头。"
    await syncQuery()
  })
}

async function linkSelected() {
  if (!selected.value || !pickAssetId.value || busy.value) return
  const shotId = selected.value.id
  await runAction(async () => {
    const saved = await linkShotAsset(shotId, pickAssetId.value)
    if (breakdown.value) {
      breakdown.value = {
        ...breakdown.value,
        protected: true,
        shots: breakdown.value.shots.map((item) => (item.id === saved.id ? saved : item)),
      }
    }
    pickAssetId.value = ""
    notice.value = "素材已关联到当前镜头。"
  })
}

async function unlinkSelected(assetId: string) {
  if (!selected.value || busy.value) return
  const shotId = selected.value.id
  await runAction(async () => {
    const saved = await unlinkShotAsset(shotId, assetId)
    if (breakdown.value) {
      breakdown.value = {
        ...breakdown.value,
        shots: breakdown.value.shots.map((item) => (item.id === saved.id ? saved : item)),
      }
    }
    notice.value = "已解除素材关联。"
  })
}

async function generateSelected(confirmRegenerate = false) {
  if (!selected.value || busy.value) return
  const shotId = selected.value.id
  regenerateOpen.value = false
  await runAction(async () => {
    try {
      generation.value = await startShotImageGeneration(shotId, { confirm_regenerate: confirmRegenerate })
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "image_generation_confirm_required") {
        regenerateOpen.value = true
        notice.value = "当前镜头已有生成结果。确认后才会再次调用供应商。"
        return
      }
      throw caught
    }
    await reloadBreakdown()
    if (generation.value?.status === "succeeded") notice.value = "图片已生成并关联到当前镜头，尚未提交审核。"
    else if (generation.value?.status === "failed") notice.value = generation.value.error_message || "图片生成失败。"
    else notice.value = "图片生成任务已提交。"
  })
}

async function retrySelected(confirmUnknown = false) {
  if (!generation.value || busy.value) return
  const taskId = generation.value.id
  unknownRetryOpen.value = false
  await runAction(async () => {
    try {
      generation.value = await retryImageGeneration(taskId, { confirm_unknown_result: confirmUnknown })
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "image_generation_retry_blocked") {
        unknownRetryOpen.value = true
        notice.value = "上次供应商结果不明确。确认后才会再次调用，避免重复付费。"
        return
      }
      throw caught
    }
    await reloadBreakdown()
    if (generation.value?.status === "succeeded") notice.value = "图片已生成并关联到当前镜头，尚未提交审核。"
    else if (generation.value?.status === "failed") notice.value = generation.value.error_message || "图片生成失败。"
  })
}

function pickShot(shot: ScriptShot) {
  selectedId.value = shot.id
  fillDraft(shot)
  generation.value = null
  const token = pageGuard.next()
  void loadGeneration(token).then(() => syncQuery())
}

onMounted(load)
watch(projectId, () => {
  actionGuard.invalidate()
  busy.value = false
  ideaId.value = ""
  scriptId.value = ""
  selectedId.value = ""
  void load()
})
watch(ideaId, (current, previous) => {
  if (!previous || current === previous) return
  scriptId.value = ""
  selectedId.value = ""
  void load()
})
watch(scriptId, (current, previous) => {
  if (!previous || current === previous || loading.value) return
  selectedId.value = ""
  void reloadBreakdown()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p class="fine-print">
        只对已审核通过的脚本拆镜头。可按镜头生成图片，也可继续手动上传和关联。生成成功后需人工审核，不会自动进入成片。
        <template v-if="imageConfigured">当前图片模型：{{ imageModel }}。</template>
        <template v-else>图片生成尚未配置，未配置时不会调用供应商。</template>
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
          选题
          <select v-model="ideaId">
            <option v-if="ideas.length === 0" value="">暂无选题</option>
            <option v-for="idea in ideas" :key="idea.id" :value="idea.id">{{ idea.title }}</option>
          </select>
        </label>
        <label>
          已通过脚本
          <select v-model="scriptId">
            <option v-if="scripts.length === 0" value="">暂无已通过脚本</option>
            <option v-for="script in scripts" :key="script.id" :value="script.id">
              {{ script.title }} · v{{ script.version }}
            </option>
          </select>
        </label>
        <button type="button" class="primary" :disabled="busy || !scriptId" @click="startBreakdown(false)">
          {{ breakdown ? "重新拆分" : "开始拆镜头" }}
        </button>
      </div>
      <EmptyState v-if="!projectId" title="还没有项目" detail="镜头挂在已通过脚本上。请先创建项目和选题。" />
      <EmptyState v-else-if="!ideaId" title="还没有选题" detail="先在选题中心建立选题，并完成脚本审核。" />
      <EmptyState
        v-else-if="scripts.length === 0"
        title="没有已通过脚本"
        detail="草稿或待审核脚本不能拆镜头。请先在内容成果或审核中心通过脚本。"
      />
      <EmptyState
        v-else-if="!breakdown"
        title="还没有镜头"
        detail="选择已通过脚本后点击开始拆镜头。模型失败时不会写入不完整数据。"
      />
      <template v-else>
        <p class="fine-print">
          共 {{ breakdown.shot_count }} 个镜头 · 素材需求已通过 {{ acceptedCount }} / {{ breakdown.shot_count }}
          <template v-if="breakdown.protected"> · 含人工修改或已关联素材</template>
        </p>
        <div class="split">
          <DataTable>
            <template #head>
              <th>序号</th>
              <th>画面</th>
              <th>时长</th>
              <th>素材</th>
            </template>
            <tr
              v-for="shot in breakdown.shots"
              :key="shot.id"
              :class="{ selected: selectedId === shot.id }"
              @click="pickShot(shot)"
            >
              <td>{{ shot.sequence_no }} · {{ shot.shot_key }}</td>
              <td>{{ shot.visual_description }}</td>
              <td>{{ shot.duration_seconds }} 秒</td>
              <td>
                <StatusBadge
                  :status="shot.requirement.status"
                  :label="requirementStatusLabel[shot.requirement.status] || shot.requirement.status"
                />
              </td>
            </tr>
          </DataTable>
          <article v-if="selected" class="panel">
            <header class="panel-head">
              <h2>{{ selected.shot_key }} · {{ selected.shot_type || "未标注景别" }}</h2>
              <StatusBadge
                :status="selected.requirement.status"
                :label="requirementStatusLabel[selected.requirement.status] || selected.requirement.status"
              />
            </header>
            <p class="fine-print">旁白 / 对应脚本：{{ selected.narration }}</p>
            <form class="stack-form" @submit.prevent="saveShot">
              <label>旁白<textarea v-model="draft.narration" rows="2" :disabled="busy" /></label>
              <label>画面描述<textarea v-model="draft.visual_description" rows="2" :disabled="busy" /></label>
              <label>场景描述<textarea v-model="draft.scene_description" rows="2" :disabled="busy" /></label>
              <label>建议时长<input v-model.number="draft.duration_seconds" type="number" min="1" max="120" :disabled="busy" /></label>
              <label>景别<input v-model="draft.shot_type" maxlength="40" :disabled="busy" /></label>
              <label>图片提示词<textarea v-model="draft.image_prompt" rows="3" :disabled="busy" /></label>
              <label>素材需求名称<input v-model="draft.material_name" maxlength="200" :disabled="busy" /></label>
              <div class="dialog-actions">
                <button type="submit" class="primary" :disabled="busy">保存镜头</button>
                <button type="button" :disabled="busy" @click="moveShot(-1)">上移</button>
                <button type="button" :disabled="busy" @click="moveShot(1)">下移</button>
                <button type="button" :disabled="busy" @click="addOpen = !addOpen">新增镜头</button>
                <button type="button" :disabled="busy" @click="deleteOpen = true">删除镜头</button>
              </div>
            </form>
            <h3>素材需求</h3>
            <p class="fine-print">
              {{ selected.requirement.name }} · {{ selected.requirement.required ? "必需" : "可选" }} ·
              {{ selected.requirement.material_type === "image" ? "图片" : selected.requirement.material_type }}
            </p>
            <p class="body-text">{{ selected.requirement.visual_description }}</p>
            <p class="fine-print">提示词：{{ selected.requirement.image_prompt }}</p>
            <h3>AI 图片生成</h3>
            <p v-if="generation" class="fine-print">
              任务状态：
              <StatusBadge
                :status="generation.status"
                :label="imageGenerationStatusLabel[generation.status] || generation.status"
              />
              · 已调用供应商 {{ generation.provider_call_count }} 次 · 重试 {{ generation.retry_count }} / 3
            </p>
            <p v-if="generation?.status === 'failed'" class="notice" role="status">
              {{ generation.error_message || "图片生成失败。" }}
            </p>
            <p v-else-if="generation?.status === 'succeeded'" class="fine-print">
              已生成素材并关联到当前镜头。请到素材管理提交审核，系统不会自动通过。
            </p>
            <div class="dialog-actions">
              <button
                type="button"
                class="primary"
                :disabled="busy || !imageConfigured || generation?.status === 'queued' || generation?.status === 'running'"
                @click="generation?.status === 'succeeded' ? (regenerateOpen = true) : generateSelected(false)"
              >
                {{ generation?.status === "succeeded" ? "再次生成" : "生成图片" }}
              </button>
              <button
                v-if="generation?.can_retry"
                type="button"
                :disabled="busy"
                @click="generation.retry_requires_confirmation ? (unknownRetryOpen = true) : retrySelected(false)"
              >
                安全重试
              </button>
            </div>
            <EmptyState
              v-if="selected.requirement.linked_assets.length === 0"
              title="尚未关联素材"
              detail="可生成图片，或从本项目已上传图片中选择。关联后才能进入审核。"
            />
            <ul v-else class="plain-list">
              <li v-for="asset in selected.requirement.linked_assets" :key="asset.id">
                <RouterLink :to="{ path: '/assets', query: { asset: asset.id } }">
                  <img
                    v-if="asset.preview_available"
                    class="asset-thumb"
                    :src="assetFileUrl(asset.id)"
                    :alt="asset.logical_name"
                  />
                  {{ asset.logical_name }}
                </RouterLink>
                <span>{{ asset.review_status ? requirementStatusLabel[asset.review_status] || asset.review_status : "未提交审核" }}</span>
                <button type="button" :disabled="busy" @click="unlinkSelected(asset.id)">解除关联</button>
              </li>
            </ul>
            <div class="dialog-actions">
              <label>
                选择已有图片
                <select v-model="pickAssetId" :disabled="busy">
                  <option value="">未选择</option>
                  <option v-for="asset in linkableAssets" :key="asset.id" :value="asset.id">
                    {{ asset.logical_name }}
                  </option>
                </select>
              </label>
              <button type="button" class="primary" :disabled="busy || !pickAssetId" @click="linkSelected">关联素材</button>
              <RouterLink class="text-button" to="/assets">打开素材管理</RouterLink>
            </div>
          </article>
        </div>
      </template>
    </template>
    <ConfirmDialog
      :open="regenerateOpen"
      title="再次生成图片"
      message="再次生成会调用付费接口。确认后才会开始新的生成任务。"
      confirm-label="确认再次生成"
      @cancel="regenerateOpen = false"
      @confirm="generateSelected(true)"
    />
    <ConfirmDialog
      :open="unknownRetryOpen"
      title="确认再次调用供应商"
      message="上次请求结果不明确，可能已经产生费用。确认后才会再次调用供应商。"
      confirm-label="确认重试"
      @cancel="unknownRetryOpen = false"
      @confirm="retrySelected(true)"
    />
    <ConfirmDialog
      :open="replaceOpen"
      title="重新拆分镜头"
      message="当前镜头含人工修改或已关联素材。确认后会替换现有镜头，原关联会解除。"
      confirm-label="确认替换"
      @cancel="replaceOpen = false"
      @confirm="replaceOpen = false; startBreakdown(true)"
    />
    <ConfirmDialog
      :open="deleteOpen"
      title="删除镜头"
      :message="selected?.requirement.linked_assets.length ? '请先解除关联素材，再删除这个镜头。' : '删除后会重排序号。确定删除？'"
      confirm-label="删除"
      @cancel="deleteOpen = false"
      @confirm="selected?.requirement.linked_assets.length ? (deleteOpen = false) : confirmDelete()"
    />
    <div v-if="breakdown && addOpen" class="panel stack-form">
      <h3>人工新增镜头</h3>
      <label>旁白<textarea v-model="createDraft.narration" rows="2" :disabled="busy" /></label>
      <label>画面描述<textarea v-model="createDraft.visual_description" rows="2" :disabled="busy" /></label>
      <label>场景描述<textarea v-model="createDraft.scene_description" rows="2" :disabled="busy" /></label>
      <label>建议时长<input v-model.number="createDraft.duration_seconds" type="number" min="1" max="120" :disabled="busy" /></label>
      <label>景别<input v-model="createDraft.shot_type" maxlength="40" :disabled="busy" /></label>
      <label>图片提示词<textarea v-model="createDraft.image_prompt" rows="2" :disabled="busy" /></label>
      <label>素材需求名称<input v-model="createDraft.material_name" maxlength="200" :disabled="busy" /></label>
      <button type="button" class="primary" :disabled="busy || !createDraft.narration || !createDraft.visual_description || !createDraft.scene_description || !createDraft.image_prompt" @click="submitAdd">
        保存新镜头
      </button>
    </div>
  </section>
</template>
