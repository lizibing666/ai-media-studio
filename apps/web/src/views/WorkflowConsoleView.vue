<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"
import { ApiError } from "../api/client"
import {
  claimStep,
  createArtifactVersion,
  failStep,
  getExecution,
  listAllArtifacts,
  listReviews,
  retryStep,
  reviewArtifact,
  startStep,
  submitArtifact,
  succeedStep,
  type ArtifactVersion,
  type ExecutionView,
  type ReviewRecord,
  type StepExecution,
} from "../api/workflows"

const route = useRoute()
const execution = ref<ExecutionView | null>(null)
const artifacts = ref<ArtifactVersion[]>([])
const reviews = ref<Record<string, ReviewRecord[]>>({})
const reviewComments = ref<Record<string, string>>({})
const nextBodies = ref<Record<string, string>>({})
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const resultText = ref("")
const failureText = ref("")

const artifactStatus: Record<ArtifactVersion["status"], string> = {
  draft: "草稿",
  submitted: "待审核",
  accepted: "已通过",
  rejected: "需修改",
}

const instanceId = computed(() => String(route.params.instanceId || ""))

const statusLabel: Record<string, string> = {
  draft: "未开始",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
  pending: "待执行",
}

function stepLabel(step: StepExecution): string {
  if (step.latest_status === "running") return "执行中"
  if (step.latest_status === "succeeded") return "成功"
  if (step.latest_status === "failed") return "失败"
  return "待执行"
}

function latestRun(step: StepExecution) {
  return step.attempts[step.attempts.length - 1] || null
}

function artifactChain(step: StepExecution): ArtifactVersion[] {
  const runIds = new Set(step.attempts.map((attempt) => attempt.id))
  const produced = artifacts.value.filter(
    (item) => item.producing_step_run_id !== null && runIds.has(item.producing_step_run_id),
  )
  if (!produced.length) return []
  const seed = produced.reduce((latest, item) => (item.version > latest.version ? item : latest))
  const same = artifacts.value
    .filter((item) => item.artifact_type === seed.artifact_type && item.artifact_key === seed.artifact_key)
    .sort((left, right) => left.version - right.version)
  const owned = [seed]
  for (const item of same) {
    if (item.version <= seed.version) continue
    const continues = item.parent_version_id === owned[owned.length - 1]?.id
    const foreign = item.producing_step_run_id !== null && !runIds.has(item.producing_step_run_id)
    if (!continues || foreign) break
    owned.push(item)
  }
  const current = owned[owned.length - 1]
  return current ? same.filter((item) => item.version <= current.version) : []
}

function currentArtifact(step: StepExecution): ArtifactVersion | null {
  return artifactChain(step).at(-1) || null
}

function canRevise(step: StepExecution): boolean {
  const current = currentArtifact(step)
  if (!current) return false
  const maxVersion = artifacts.value.reduce((max, item) => {
    if (item.artifact_type !== current.artifact_type || item.artifact_key !== current.artifact_key) return max
    return item.version > max ? item.version : max
  }, 0)
  return current.version === maxVersion
}

let requestSerial = 0

async function load() {
  const serial = ++requestSerial
  const requestedId = instanceId.value
  loading.value = true
  error.value = ""
  artifacts.value = []
  reviews.value = {}
  try {
    const view = await getExecution(requestedId)
    if (serial !== requestSerial) return
    execution.value = view
    const ideaId = view.content_idea_id
    if (ideaId) {
      const items = await listAllArtifacts(ideaId)
      if (serial !== requestSerial) return
      artifacts.value = items
      const reviewed = items.filter((item) => item.status !== "draft")
      const lists = await Promise.all(reviewed.map((item) => listReviews(item.id)))
      if (serial !== requestSerial) return
      const next: Record<string, ReviewRecord[]> = {}
      reviewed.forEach((item, index) => {
        next[item.id] = lists[index]?.items || []
      })
      reviews.value = next
    }
  } catch (caught) {
    if (serial !== requestSerial) return
    execution.value = null
    artifacts.value = []
    reviews.value = {}
    error.value = caught instanceof ApiError ? caught.message : "执行详情加载失败。"
  } finally {
    if (serial === requestSerial) loading.value = false
  }
}

async function runAction(action: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  notice.value = ""
  try {
    await action()
    await load()
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 409) {
      notice.value = "节点正在被其他操作领取，已重新读取服务器状态。"
    } else if (caught instanceof ApiError) {
      notice.value = `${caught.message} 已重新读取服务器状态。`
    } else {
      notice.value = "网络异常，已重新读取服务器状态。"
    }
    await load()
  } finally {
    busy.value = false
  }
}

function submit(artifact: ArtifactVersion) {
  return runAction(() => submitArtifact(artifact.id))
}

function saveNext(artifact: ArtifactVersion) {
  const ideaId = execution.value?.content_idea_id
  const body = (nextBodies.value[artifact.id] || "").trim()
  if (!ideaId || !body) {
    notice.value = "请填写新版本正文。"
    return Promise.resolve()
  }
  return runAction(async () => {
    await createArtifactVersion(ideaId, artifact, body)
    nextBodies.value[artifact.id] = ""
  })
}

function decide(artifact: ArtifactVersion, decision: "approve" | "request_changes") {
  const comment = (reviewComments.value[artifact.id] || "").trim()
  if (decision === "request_changes" && !comment) {
    notice.value = "要求修改时必须填写意见。"
    return Promise.resolve()
  }
  return runAction(async () => {
    await reviewArtifact(artifact.id, decision, comment)
    reviewComments.value[artifact.id] = ""
  })
}

function claim(step: StepExecution) {
  return runAction(() => claimStep(instanceId.value, crypto.randomUUID(), step.id))
}

function begin(step: StepExecution) {
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  return runAction(() => startStep(run.id))
}

function succeed(step: StepExecution) {
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  const body = resultText.value
  return runAction(async () => {
    await succeedStep(run.id, body)
    resultText.value = ""
  })
}

function fail(step: StepExecution) {
  const run = latestRun(step)
  if (!run || !failureText.value.trim()) {
    notice.value = "请填写失败原因。"
    return Promise.resolve()
  }
  const message = failureText.value.trim()
  return runAction(async () => {
    await failStep(run.id, message)
    failureText.value = ""
  })
}

function retry(step: StepExecution) {
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  return runAction(() => retryStep(run.id, crypto.randomUUID()))
}

function stamp(value: string | null): string {
  if (!value) return "—"
  return new Date(value).toLocaleString()
}

watch(instanceId, () => {
  resultText.value = ""
  failureText.value = ""
  notice.value = ""
  void load()
})

onMounted(load)
</script>

<template>
  <section class="home">
    <header class="topbar">
      <div>
        <p class="eyebrow">执行控制台</p>
        <h1>{{ execution?.idea_title || "工作流实例" }}</h1>
      </div>
      <RouterLink class="text-button" to="/workflows">返回实例中心</RouterLink>
    </header>

    <p v-if="loading" class="notice" role="status">正在加载执行状态。</p>
    <p v-else-if="error" class="notice" role="alert">{{ error }}</p>
    <template v-else-if="execution">
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <div class="metrics">
        <article class="metric">
          <p>实例状态</p>
          <strong>{{ statusLabel[execution.instance_status] }}</strong>
          <span>{{ execution.project_title }}</span>
        </article>
        <article class="metric">
          <p>模板版本</p>
          <strong>v{{ execution.definition_version }}</strong>
          <span>{{ execution.definition_title }}</span>
        </article>
        <article class="metric">
          <p>进度</p>
          <strong>{{ execution.progress_completed }}/{{ execution.progress_total }}</strong>
          <span>已成功节点</span>
        </article>
      </div>

      <ol class="steps">
        <li v-for="step in execution.steps" :key="step.id" :data-phase="step.phase">
          <header>
            <div>
              <strong>{{ step.position }}. {{ step.title }}</strong>
              <span>{{ step.step_key }} · {{ stepLabel(step) }}</span>
            </div>
            <em v-if="step.id === execution.current_step_id">当前节点</em>
          </header>

          <div v-if="step.phase === 'claim'" class="step-actions">
            <button type="button" :disabled="busy" @click="claim(step)">领取</button>
          </div>
          <div v-else-if="step.phase === 'start'" class="step-actions">
            <button type="button" :disabled="busy" @click="begin(step)">开始执行</button>
          </div>
          <div v-else-if="step.phase === 'finish'" class="step-actions">
            <label>
              执行结果
              <textarea v-model="resultText" rows="3" :disabled="busy" />
            </label>
            <label>
              失败原因
              <textarea v-model="failureText" rows="3" :disabled="busy" />
            </label>
            <button type="button" :disabled="busy" @click="succeed(step)">标记成功</button>
            <button type="button" :disabled="busy" @click="fail(step)">标记失败</button>
          </div>
          <div v-else-if="step.phase === 'blocked'" class="step-actions">
            <p>前序或当前节点失败后不能继续后面的节点。可以手动重新领取这一节点。</p>
            <button type="button" :disabled="busy" @click="retry(step)">重新领取</button>
          </div>

          <section v-if="currentArtifact(step)" class="artifact-panel">
            <header>
              <strong>成果 v{{ currentArtifact(step)?.version }}</strong>
              <em>{{ artifactStatus[currentArtifact(step)!.status] }}</em>
            </header>
            <p>{{ currentArtifact(step)?.body }}</p>
            <template v-if="canRevise(step)">
              <div v-if="currentArtifact(step)?.status === 'draft'" class="step-actions">
                <button type="button" :disabled="busy" @click="submit(currentArtifact(step)!)">提交审核</button>
              </div>
              <div v-else-if="currentArtifact(step)?.status === 'submitted'" class="step-actions">
                <label>
                  审核意见
                  <textarea
                    rows="3"
                    :disabled="busy"
                    :value="reviewComments[currentArtifact(step)!.id] || ''"
                    @input="reviewComments[currentArtifact(step)!.id] = ($event.target as HTMLTextAreaElement).value"
                  />
                </label>
                <button type="button" :disabled="busy" @click="decide(currentArtifact(step)!, 'approve')">通过</button>
                <button type="button" :disabled="busy" @click="decide(currentArtifact(step)!, 'request_changes')">要求修改</button>
              </div>
              <div class="step-actions">
                <label>
                  新版本正文
                  <textarea
                    rows="3"
                    :disabled="busy"
                    :value="nextBodies[currentArtifact(step)!.id] || ''"
                    @input="nextBodies[currentArtifact(step)!.id] = ($event.target as HTMLTextAreaElement).value"
                  />
                </label>
                <button type="button" :disabled="busy" @click="saveNext(currentArtifact(step)!)">保存为新版本</button>
              </div>
            </template>
            <ul class="attempts">
              <li v-for="version in artifactChain(step)" :key="version.id">
                <span>v{{ version.version }} · {{ artifactStatus[version.status] }}</span>
                <span v-if="version.body">{{ version.body }}</span>
                <span v-for="review in reviews[version.id] || []" :key="review.id">
                  {{ review.decision === "approve" ? "通过" : "要求修改" }}<template v-if="review.comment">：{{ review.comment }}</template>
                </span>
              </li>
            </ul>
          </section>

          <ul v-if="step.attempts.length" class="attempts">
            <li v-for="attempt in step.attempts" :key="attempt.id">
              <span>第 {{ attempt.attempt_number }} 次 · {{ stepLabel({ ...step, latest_status: attempt.status }) }}</span>
              <span>开始 {{ stamp(attempt.started_at) }} · 结束 {{ stamp(attempt.finished_at) }}</span>
              <span v-if="attempt.error_message">失败原因：{{ attempt.error_message }}</span>
              <span v-if="attempt.result?.body">结果：{{ attempt.result.body }}</span>
            </li>
          </ul>
        </li>
      </ol>
    </template>
  </section>
</template>
