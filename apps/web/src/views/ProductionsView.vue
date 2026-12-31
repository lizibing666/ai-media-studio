<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"
import { ApiError } from "../api/client"
import { assetFileUrl } from "../api/resources"
import {
  cancelProductionJob,
  createProductionJob,
  assembleProductionFilm,
  generateProductionVoiceovers,
  listProductionJobs,
  readProductionCompose,
  readProductionReadiness,
  readProductionSubtitles,
  readProductionVoiceovers,
  refreshProductionJob,
  retryVoiceGeneration,
  type ProductionJob,
  type ProductionReadiness,
  type ProductionVoiceover,
  type SubtitleTrack,
  type VideoComposeJob,
} from "../api/productions"
import { listIdeas, type ContentIdea } from "../api/resources"
import ConfirmDialog from "../components/ui/ConfirmDialog.vue"
import DataTable from "../components/ui/DataTable.vue"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { productionStatusLabel, requirementStatusLabel, voiceGenerationStatusLabel } from "../labels"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const route = useRoute()
const { projects, projectId, ensure, choose } = useProjects()
const ideas = ref<ContentIdea[]>([])
const ideaId = ref("")
const readiness = ref<ProductionReadiness | null>(null)
const jobs = ref<ProductionJob[]>([])
const voiceovers = ref<ProductionVoiceover | null>(null)
const subtitles = ref<SubtitleTrack | null>(null)
const compose = ref<VideoComposeJob | null>(null)
const selectedId = ref("")
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const cancelOpen = ref(false)
const unknownRetryOpen = ref(false)
const pendingRetryTaskId = ref("")
const pageGuard = createRequestGuard()
const actionGuard = createRequestGuard()
let queryIdeaApplied = false

const selected = computed(() => jobs.value.find((item) => item.id === selectedId.value) || jobs.value[0] || null)
const blockerText = computed(() => {
  const mapped: Record<string, string> = {
    script_not_accepted: "还没有已通过脚本",
    shot_breakdown_required: "还没有拆镜头",
    shot_images_incomplete: "仍有镜头缺少已通过图片",
    project_archived: "项目已归档",
    content_idea_archived: "选题已归档",
  }
  return (readiness.value?.blockers || []).map((item) => mapped[item] || item).join("；")
})

function queryText(name: string) {
  const value = route.query[name]
  return typeof value === "string" ? value : ""
}

function explain(caught: unknown) {
  if (caught instanceof ApiError) {
    const mapped: Record<string, string> = {
      script_not_accepted: "只有已通过脚本才能建立生产任务。",
      shot_breakdown_required: "请先把已通过脚本拆成镜头。",
      video_production_cancelled: "已取消的任务不能继续制作。",
      project_archived: "已归档项目不能建立生产任务或生成配音。",
      content_idea_archived: "已归档选题不能建立生产任务或生成配音。",
      voice_not_configured: "配音尚未配置，不能生成音频。",
      film_materials_incomplete: "仍有镜头缺少已通过图片，不能合成成片。",
      film_voice_incomplete: "仍有镜头缺少当前旁白配音，不能合成成片。",
      film_compose_failed: "FFmpeg 合成失败，没有写成片成功。",
      film_qc_failed: "成片没有通过质量检查。",
      voice_generation_retry_blocked: "上次配音结果不明确，确认后才能再次调用。",
      lock_timeout: "当前记录正被其他操作占用，请稍后重试。",
    }
    return `${mapped[caught.code] || caught.message} 已重新读取服务器数据。`
  }
  return "网络异常，已清除当前页面上的旧数据。"
}

async function loadIdeas(project: string, token: number) {
  const result = await listIdeas(project, 1, 100)
  if (!pageGuard.active(token) || projectId.value !== project) return
  ideas.value = result.items.filter((item) => item.status !== "archived")
  if (!queryIdeaApplied) {
    queryIdeaApplied = true
    const wanted = queryText("idea")
    if (wanted && ideas.value.some((item) => item.id === wanted)) ideaId.value = wanted
  }
  if (!ideas.value.some((item) => item.id === ideaId.value)) ideaId.value = ideas.value[0]?.id || ""
}

async function loadReadiness(token: number) {
  readiness.value = null
  if (!ideaId.value) return
  const result = await readProductionReadiness(ideaId.value)
  if (!pageGuard.active(token)) return
  readiness.value = result
}

async function loadJobs(token: number) {
  jobs.value = []
  if (!projectId.value) return
  const result = await listProductionJobs(projectId.value, 1, 100, ideaId.value || undefined)
  if (!pageGuard.active(token)) return
  jobs.value = result.items
  if (!jobs.value.some((item) => item.id === selectedId.value)) selectedId.value = jobs.value[0]?.id || ""
}

async function loadVoiceovers(token: number) {
  voiceovers.value = null
  subtitles.value = null
  compose.value = null
  const jobId = selectedId.value || jobs.value[0]?.id
  if (!jobId) return
  const result = await readProductionVoiceovers(jobId)
  if (!pageGuard.active(token)) return
  voiceovers.value = result
  try {
    subtitles.value = await readProductionSubtitles(jobId)
  } catch (caught) {
    if (!(caught instanceof ApiError) || caught.status !== 404) throw caught
  }
  try {
    compose.value = await readProductionCompose(jobId)
  } catch (caught) {
    if (!(caught instanceof ApiError) || caught.status !== 404) throw caught
  }
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token)) return
    if (projectId.value) await loadIdeas(projectId.value, token)
    await loadReadiness(token)
    await loadJobs(token)
    await loadVoiceovers(token)
  } catch (caught) {
    if (!pageGuard.active(token)) return
    readiness.value = null
    jobs.value = []
    voiceovers.value = null
    subtitles.value = null
    compose.value = null
    error.value = caught instanceof ApiError ? caught.message : "网络异常，没有得到服务器数据。"
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function runAction(action: (token: number) => Promise<void>) {
  const token = actionGuard.next()
  busy.value = true
  notice.value = ""
  try {
    await action(token)
    if (!actionGuard.active(token)) return
    await load()
  } catch (caught) {
    if (!actionGuard.active(token)) return
    notice.value = explain(caught)
    await load()
  } finally {
    if (actionGuard.active(token)) busy.value = false
  }
}

async function createJob() {
  if (!ideaId.value || busy.value) return
  await runAction(async (token) => {
    const job = await createProductionJob(ideaId.value)
    if (!actionGuard.active(token)) return
    selectedId.value = job.id
    notice.value =
      job.status === "ready"
        ? "生产任务已建立。镜头图片已齐，可以开始配音和成片。任务就绪不等于成片成功。"
        : "生产任务已建立。当前仍缺已通过镜头图片，还不能进入后续制作。"
  })
}

async function refreshJob() {
  if (!selected.value || busy.value) return
  const jobId = selected.value.id
  await runAction(async (token) => {
    const job = await refreshProductionJob(jobId)
    if (!actionGuard.active(token)) return
    selectedId.value = job.id
    notice.value =
      job.status === "ready"
        ? "已刷新。镜头图片已齐，但任务就绪不等于成片成功。"
        : "已刷新。仍有镜头缺少已通过图片。"
  })
}

async function assembleFilm() {
  if (!selected.value || selected.value.status === "cancelled" || busy.value) return
  const jobId = selected.value.id
  await runAction(async (token) => {
    const result = await assembleProductionFilm(jobId)
    if (!actionGuard.active(token)) return
    subtitles.value = result.subtitles
    compose.value = result.compose
    notice.value =
      result.compose.qc_status === "passed"
        ? "成片文件已导出，并通过本地质量检查。真实付费出图和配音尚未验收。"
        : "已提交成片合成，但质量检查尚未通过。"
  })
}

async function generateVoiceovers() {
  if (!selected.value || selected.value.status === "cancelled" || busy.value) return
  const jobId = selected.value.id
  await runAction(async (token) => {
    const result = await generateProductionVoiceovers(jobId)
    if (!actionGuard.active(token)) return
    voiceovers.value = result
    notice.value =
      result.ready_count === result.shot_count
        ? "镜头配音已生成。本地桩成功不代表真实云端配音已验收，也不等于成片成功。"
        : "已提交配音。仍有镜头没有可用音频。"
  })
}

function requestRetry(taskId: string, needsConfirm: boolean) {
  if (busy.value || selected.value?.status === "cancelled") return
  if (needsConfirm) {
    pendingRetryTaskId.value = taskId
    unknownRetryOpen.value = true
    return
  }
  void retryVoice(taskId, false)
}

function cancelUnknownRetry() {
  unknownRetryOpen.value = false
  pendingRetryTaskId.value = ""
}

async function confirmUnknownRetry() {
  const taskId = pendingRetryTaskId.value
  unknownRetryOpen.value = false
  pendingRetryTaskId.value = ""
  if (!taskId) return
  await retryVoice(taskId, true)
}

async function retryVoice(taskId: string, confirmUnknown: boolean) {
  if (busy.value || selected.value?.status === "cancelled") return
  await runAction(async (token) => {
    await retryVoiceGeneration(taskId, confirmUnknown)
    if (!actionGuard.active(token)) return
    notice.value = "已重试该镜头配音。本地桩或页面成功都不代表真实云端配音已验收，也不等于成片成功。"
  })
}

async function confirmCancel() {
  if (!selected.value || busy.value) return
  const jobId = selected.value.id
  cancelOpen.value = false
  await runAction(async (token) => {
    await cancelProductionJob(jobId)
    if (!actionGuard.active(token)) return
    selectedId.value = ""
    notice.value = "生产任务已取消。没有生成视频文件。"
  })
}

onMounted(load)
watch(projectId, () => {
  actionGuard.invalidate()
  busy.value = false
  notice.value = ""
  unknownRetryOpen.value = false
  pendingRetryTaskId.value = ""
  ideaId.value = ""
  selectedId.value = ""
  void load()
})
watch(ideaId, (current, previous) => {
  if (!previous || current === previous) return
  actionGuard.invalidate()
  busy.value = false
  notice.value = ""
  unknownRetryOpen.value = false
  pendingRetryTaskId.value = ""
  selectedId.value = ""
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
        本页建立视频生产任务，检查镜头图片，按旁白生成配音，并自动生成字幕、选择视觉风格后用 FFmpeg 合成成片。任务就绪或配音完成都不等于成片成功。未配置语音服务时不会用静音文件冒充配音。真实 TTS 供应商尚未验收，本地桩成功不代表真实云端配音成功。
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
        <button type="button" class="primary" :disabled="busy || !readiness?.can_create" @click="createJob">
          建立生产任务
        </button>
        <RouterLink class="ghost" to="/shots">去镜头管理</RouterLink>
      </div>
      <EmptyState v-if="!projectId" title="还没有项目" detail="生产任务挂在项目和选题上。请先创建项目。" />
      <EmptyState v-else-if="!ideaId" title="还没有选题" detail="先在选题中心建立选题，并完成脚本审核和拆镜头。" />
      <template v-else>
        <section class="panel">
          <h3>就绪检查</h3>
          <p v-if="readiness">
            镜头 {{ readiness.shot_count }} 个，必填图片已通过 {{ readiness.accepted_shot_count }} /
            {{ readiness.required_shot_count }}。
            <StatusBadge :status="readiness.status" :label="productionStatusLabel[readiness.status]" />
          </p>
          <p v-if="blockerText" class="fine-print">当前阻塞：{{ blockerText }}。</p>
          <DataTable v-if="readiness && readiness.shots.length">
            <template #head>
              <th>顺序</th>
              <th>镜头</th>
              <th>旁白</th>
              <th>图片状态</th>
            </template>
            <tr v-for="shot in readiness.shots" :key="shot.id">
              <td>{{ shot.sequence_no }}</td>
              <td>{{ shot.shot_key }}</td>
              <td>{{ shot.narration }}</td>
              <td>{{ requirementStatusLabel[shot.requirement_status] }}</td>
            </tr>
          </DataTable>
        </section>
        <section class="panel">
          <h3>生产任务</h3>
          <EmptyState
            v-if="jobs.length === 0"
            title="还没有生产任务"
            detail="脚本已通过并完成拆镜头后，可以建立任务。缺图时任务会保持阻塞。"
          />
          <template v-else-if="selected">
            <p>
              {{ selected.title }}
              <StatusBadge :status="selected.status" :label="productionStatusLabel[selected.status]" />
            </p>
            <p class="fine-print">
              已通过图片 {{ selected.accepted_shot_count }} / {{ selected.required_shot_count }}。关联视频任务仍为草稿。配音齐全后可生成字幕并合成成片。
            </p>
            <div class="toolbar">
              <button type="button" :disabled="busy" @click="refreshJob">刷新就绪状态</button>
              <button
                type="button"
                :disabled="busy || selected.status === 'cancelled' || !voiceovers?.configured"
                @click="generateVoiceovers"
              >
                生成配音
              </button>
              <button
                type="button"
                :disabled="busy || selected.status === 'cancelled' || selected.status !== 'ready'"
                @click="assembleFilm"
              >
                生成字幕并合成成片
              </button>
              <button type="button" class="danger" :disabled="busy" @click="cancelOpen = true">取消任务</button>
            </div>
            <p v-if="voiceovers && !voiceovers.configured" class="fine-print">配音尚未配置。启用本机系统语音或填写本机 TTS 配置前不能生成音频。</p>
            <p v-else-if="voiceovers" class="fine-print">
              已配音 {{ voiceovers.ready_count }} / {{ voiceovers.shot_count }}。配音完成不等于成片成功。真实 TTS 供应商尚未验收。
            </p>
            <p v-if="selected.status === 'cancelled'" class="fine-print">已取消的生产任务不能继续生成或重试配音，也不能合成成片。</p>
            <p v-if="subtitles" class="fine-print">已生成字幕 {{ subtitles.cue_count }} 条。字幕来自镜头旁白，不调用额外付费接口。</p>
            <p v-if="compose" class="fine-print">
              视觉风格 {{ compose.visual_style }}，质量检查 {{ compose.qc_status }}。
              <span v-if="compose.qc_status === 'passed'">本地质量检查通过不等于产品验收。</span>
            </p>
            <video
              v-if="compose?.output_asset_id"
              controls
              :src="assetFileUrl(compose.output_asset_id)"
              style="max-width: 100%"
            />
            <DataTable v-if="voiceovers && voiceovers.shots?.length">
              <template #head>
                <th>镜头</th>
                <th>旁白</th>
                <th>配音</th>
                <th>试听</th>
              </template>
              <tr v-for="shot in voiceovers.shots" :key="shot.shot_id">
                <td>{{ shot.shot_key }}</td>
                <td>{{ shot.narration }}</td>
                <td>
                  {{ voiceGenerationStatusLabel[shot.status] || shot.status }}
                  <span v-if="shot.error_message" class="fine-print"> {{ shot.error_message }}</span>
                  <button
                    v-if="shot.can_retry && shot.task_id"
                    type="button"
                    :disabled="busy || selected.status === 'cancelled'"
                    @click="requestRetry(shot.task_id, shot.retry_requires_confirmation)"
                  >
                    {{ shot.retry_requires_confirmation ? "确认后重试" : "重试配音" }}
                  </button>
                </td>
                <td>
                  <audio v-if="shot.asset_id" controls :src="assetFileUrl(shot.asset_id)" />
                  <span v-else class="fine-print">尚无音频</span>
                </td>
              </tr>
            </DataTable>
          </template>
        </section>
      </template>
    </template>
    <ConfirmDialog
      :open="cancelOpen"
      title="取消生产任务"
      message="取消后不会删除镜头和素材，也不会生成视频。确认取消当前任务？"
      confirm-label="确认取消"
      @confirm="confirmCancel"
      @cancel="cancelOpen = false"
    />
    <ConfirmDialog
      :open="unknownRetryOpen"
      title="确认再次调用供应商"
      message="上次配音请求结果不明确，再次请求可能产生供应商费用。确认后才会再次调用。"
      confirm-label="确认重试"
      @confirm="confirmUnknownRetry"
      @cancel="cancelUnknownRetry"
    />
  </section>
</template>
