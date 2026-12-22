<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"
import { ApiError } from "../api/client"

const lostLeaseCodes = new Set([
  "lease_expired",
  "deadline_exceeded",
  "lease_lost",
  "lease_required",
  "workflow_step_run_transition",
  "workflow_instance_closed",
])
import {
  cancelInstance,
  claimStep,
  createArtifactVersion,
  failStep,
  getExecution,
  heartbeatStep,
  listAllArtifacts,
  listReviews,
  retryStep,
  reviewArtifact,
  startStep,
  submitArtifact,
  succeedStep,
  type ArtifactVersion,
  type ExecutionView,
  type LeaseGrant,
  type ReviewRecord,
  type StepExecution,
} from "../api/workflows"
import { useProjects } from "../state/projects"
import { createRequestGuard } from "../state/requestGuard"

const { projectId, ensure } = useProjects()

const route = useRoute()
const execution = ref<ExecutionView | null>(null)
const artifacts = ref<ArtifactVersion[]>([])
const reviews = ref<Record<string, ReviewRecord[]>>({})
const reviewComments = ref<Record<string, string>>({})
const nextBodies = ref<Record<string, string>>({})
const loading = ref(true)
const error = ref("")
const notice = ref("")
const resultText = ref("")
const failureText = ref("")
const leases = ref<Record<string, LeaseGrant>>({})
let heartbeatTimer: number | null = null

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
  if (step.latest_status === "cancelled") return "已取消"
  if (step.latest_status === "pending") return "待执行"
  if (execution.value?.instance_status === "cancelled") return "未执行"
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

const pageGuard = createRequestGuard()
const actionTokens = new Map<string, number>()
let actionSerial = 0

const canOperate = computed(() => {
  const view = execution.value
  return view !== null && view.project_id === projectId.value && view.instance_id === instanceId.value
})

function samePlace(project: string, instance: string) {
  return pageGuard.mounted && projectId.value === project && instanceId.value === instance
}

function operableNow(project: string, instance: string) {
  const view = execution.value
  return samePlace(project, instance) && view !== null && view.project_id === project && view.instance_id === instance
}

function leaveProject() {
  // 进行中的目标失效。actionSerial 在这个组件实例里只增不减，离开页面不能把它归零。
  actionTokens.clear()
  notice.value = ""
  resultText.value = ""
  failureText.value = ""
  nextBodies.value = {}
  reviewComments.value = {}
  execution.value = null
  artifacts.value = []
  reviews.value = {}
  leases.value = {}
  stopHeartbeat()
}

function stopHeartbeat() {
  if (heartbeatTimer !== null) {
    window.clearInterval(heartbeatTimer)
    heartbeatTimer = null
  }
}

function rememberLease(runId: string, lease: LeaseGrant | null | undefined) {
  if (!lease) return
  leases.value = { ...leases.value, [runId]: lease }
  scheduleHeartbeat()
}

function forgetLease(runId: string) {
  const next = { ...leases.value }
  delete next[runId]
  leases.value = next
  if (!Object.keys(next).length) stopHeartbeat()
}

function scheduleHeartbeat() {
  stopHeartbeat()
  const active = Object.values(leases.value)
  if (!active.length) return
  const seconds = Math.min(...active.map((item) => item.heartbeat_interval_seconds || 30))
  heartbeatTimer = window.setInterval(() => {
    for (const [runId, lease] of Object.entries(leases.value)) {
      void heartbeatStep(runId, lease).catch((caught: unknown) => {
        if (!(caught instanceof ApiError) || !lostLeaseCodes.has(caught.code)) return
        if (pageGuard.mounted && leases.value[runId] === lease) forgetLease(runId)
      })
    }
  }, Math.max(seconds, 5) * 1000)
}

function proofFor(runId: string) {
  const lease = leases.value[runId]
  return lease ? { generation: lease.generation, token: lease.token } : null
}

function actionKey(project: string, instance: string, target: string) {
  return `${project}\0${instance}\0${target}`
}

function beginAction(project: string, instance: string, target: string): number | null {
  if (!pageGuard.mounted || !operableNow(project, instance)) return null
  const key = actionKey(project, instance, target)
  if (actionTokens.has(key)) return null
  actionSerial += 1
  actionTokens.set(key, actionSerial)
  return actionSerial
}

function actionCurrent(project: string, instance: string, target: string, token: number) {
  const view = execution.value
  return pageGuard.mounted
    && actionTokens.get(actionKey(project, instance, target)) === token
    && projectId.value === project
    && instanceId.value === instance
    && view !== null
    && view.project_id === project
    && view.instance_id === instance
}

function endAction(project: string, instance: string, target: string, token: number) {
  const key = actionKey(project, instance, target)
  if (pageGuard.mounted && actionTokens.get(key) === token) actionTokens.delete(key)
}

async function load() {
  const token = pageGuard.next()
  const requestedId = instanceId.value
  loading.value = true
  error.value = ""
  try {
    await ensure()
    if (!pageGuard.active(token) || requestedId !== instanceId.value) return
    const project = projectId.value
    const view = await getExecution(requestedId)
    if (!pageGuard.active(token) || !samePlace(project, requestedId)) return
    if (view.project_id !== project || view.instance_id !== requestedId) {
      execution.value = null
      artifacts.value = []
      reviews.value = {}
      error.value = "这个实例不属于当前项目，不能继续操作。"
      return
    }
    execution.value = view
    const ideaId = view.content_idea_id
    if (ideaId) {
      const items = await listAllArtifacts(ideaId)
      if (!pageGuard.active(token) || !samePlace(project, requestedId)) return
      artifacts.value = items
      const reviewed = items.filter((item) => item.status !== "draft")
      const lists = await Promise.all(reviewed.map((item) => listReviews(item.id)))
      if (!pageGuard.active(token) || !samePlace(project, requestedId) || execution.value?.project_id !== project) return
      const next: Record<string, ReviewRecord[]> = {}
      reviewed.forEach((item, index) => {
        next[item.id] = lists[index]?.items || []
      })
      reviews.value = next
    }
  } catch (caught) {
    if (!pageGuard.active(token) || requestedId !== instanceId.value) return
    execution.value = null
    artifacts.value = []
    reviews.value = {}
    error.value = caught instanceof ApiError ? caught.message : "执行详情加载失败。"
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function runAction<T>(
  project: string,
  instance: string,
  target: string,
  action: () => Promise<T>,
  commit?: (result: T) => void,
  conflictNotice = "节点正在被其他操作领取，已重新读取服务器状态。",
) {
  const token = beginAction(project, instance, target)
  if (token === null) return
  try {
    const result = await action()
    if (!actionCurrent(project, instance, target, token)) return
    commit?.(result)
    await load()
  } catch (caught) {
    if (!actionCurrent(project, instance, target, token)) return
    if (caught instanceof ApiError && caught.status === 409) {
      notice.value = conflictNotice
    } else if (caught instanceof ApiError) {
      notice.value = `${caught.message} 已重新读取服务器状态。`
    } else {
      notice.value = "网络异常，已重新读取服务器状态。"
    }
    await load()
  } finally {
    endAction(project, instance, target, token)
  }
}

function submit(artifact: ArtifactVersion) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const id = artifact.id
  return runAction(project, instance, `artifact:${id}`, () => submitArtifact(id))
}

function saveNext(artifact: ArtifactVersion) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const ideaId = execution.value?.content_idea_id
  const artifactId = artifact.id
  const body = (nextBodies.value[artifactId] || "").trim()
  if (!ideaId || !body) {
    notice.value = "请填写新版本正文。"
    return Promise.resolve()
  }
  return runAction(project, instance, `artifact:${artifactId}`, async () => {
    await createArtifactVersion(ideaId, artifact, body)
  }, () => {
    if (nextBodies.value[artifactId] === body) nextBodies.value[artifactId] = ""
  })
}

function decide(artifact: ArtifactVersion, decision: "approve" | "request_changes") {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const artifactId = artifact.id
  const comment = (reviewComments.value[artifactId] || "").trim()
  if (decision === "request_changes" && !comment) {
    notice.value = "要求修改时必须填写意见。"
    return Promise.resolve()
  }
  return runAction(project, instance, `artifact:${artifactId}`, async () => {
    await reviewArtifact(artifactId, decision, comment)
  }, () => {
    if ((reviewComments.value[artifactId] || "").trim() === comment) reviewComments.value[artifactId] = ""
  })
}

function claim(step: StepExecution) {
  const instance = instanceId.value
  const project = projectId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const stepId = step.id
  return runAction(project, instance, `step:${stepId}`, () => claimStep(instance, crypto.randomUUID(), stepId))
}

function begin(step: StepExecution) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  const runId = run.id
  return runAction(project, instance, `run:${runId}`, () => startStep(runId),
    (started) => rememberLease(runId, started.lease))
}

function succeed(step: StepExecution) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  const runId = run.id
  const body = resultText.value
  return runAction(project, instance, `run:${runId}`, () => succeedStep(runId, body, proofFor(runId)), () => {
    if (resultText.value === body) resultText.value = ""
    forgetLease(runId)
  })
}

function fail(step: StepExecution) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const run = latestRun(step)
  if (!run || !failureText.value.trim()) {
    notice.value = "请填写失败原因。"
    return Promise.resolve()
  }
  const runId = run.id
  const message = failureText.value.trim()
  return runAction(project, instance, `run:${runId}`, () => failStep(runId, message, proofFor(runId)), () => {
    if (failureText.value.trim() === message) failureText.value = ""
    forgetLease(runId)
  })
}

function retry(step: StepExecution) {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance)) return Promise.resolve()
  const run = latestRun(step)
  if (!run) return Promise.resolve()
  const runId = run.id
  return runAction(project, instance, `run:${runId}`, () => retryStep(runId, crypto.randomUUID()))
}

const canCancel = computed(() => {
  const status = execution.value?.instance_status
  return status === "draft" || status === "running"
})

function cancel() {
  const project = projectId.value
  const instance = instanceId.value
  if (!operableNow(project, instance) || !canCancel.value) return Promise.resolve()
  const confirmed = window.confirm("确认取消这个工作流实例？进行中的节点会被取消，已成功的节点会保留。")
  if (!confirmed) return Promise.resolve()
  return runAction(
    project,
    instance,
    `instance:${instance}`,
    () => cancelInstance(instance),
    undefined,
    "取消时发生并发冲突或锁超时，已重新读取服务器状态。",
  )
}

function stamp(value: string | null): string {
  if (!value) return "—"
  return new Date(value).toLocaleString()
}

watch(instanceId, () => {
  leaveProject()
  void load()
})

watch(projectId, () => {
  leaveProject()
  void load()
})

onMounted(load)
onUnmounted(() => {
  leases.value = {}
  stopHeartbeat()
})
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
    <template v-else-if="canOperate && execution">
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
      <div v-if="canCancel" class="step-actions">
        <button type="button" @click="cancel">取消实例</button>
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
            <button type="button" @click="claim(step)">领取</button>
          </div>
          <div v-else-if="step.phase === 'start'" class="step-actions">
            <button type="button" @click="begin(step)">开始执行</button>
          </div>
          <div v-else-if="step.phase === 'finish'" class="step-actions">
            <label>
              执行结果
              <textarea v-model="resultText" rows="3" />
            </label>
            <label>
              失败原因
              <textarea v-model="failureText" rows="3" />
            </label>
            <button type="button" @click="succeed(step)">标记成功</button>
            <button type="button" @click="fail(step)">标记失败</button>
            <p v-if="latestRun(step)?.lease_required" class="fine-print">
              租约到期 {{ stamp(latestRun(step)?.lease_expires_at || null) }}
              · 截止 {{ stamp(latestRun(step)?.deadline_at || null) }}
            </p>
            <p v-if="latestRun(step)?.lease_required && !leases[latestRun(step)?.id || '']" class="fine-print">
              当前页面没有这次执行的凭证。刷新后需要等待租约到期回收，或使用人工恢复。
            </p>
          </div>
          <div v-else-if="step.phase === 'blocked'" class="step-actions">
            <p>前序或当前节点失败后不能继续后面的节点。可以手动重新领取这一节点。</p>
            <button type="button" @click="retry(step)">重新领取</button>
          </div>

          <section v-if="currentArtifact(step)" class="artifact-panel">
            <header>
              <strong>成果 v{{ currentArtifact(step)?.version }}</strong>
              <em>{{ artifactStatus[currentArtifact(step)!.status] }}</em>
            </header>
            <p>{{ currentArtifact(step)?.body }}</p>
            <template v-if="canRevise(step)">
              <div v-if="currentArtifact(step)?.status === 'draft'" class="step-actions">
                <button type="button" @click="submit(currentArtifact(step)!)">提交审核</button>
              </div>
              <div v-else-if="currentArtifact(step)?.status === 'submitted'" class="step-actions">
                <label>
                  审核意见
                  <textarea
                    rows="3"
                    :value="reviewComments[currentArtifact(step)!.id] || ''"
                    @input="reviewComments[currentArtifact(step)!.id] = ($event.target as HTMLTextAreaElement).value"
                  />
                </label>
                <button type="button" @click="decide(currentArtifact(step)!, 'approve')">通过</button>
                <button type="button" @click="decide(currentArtifact(step)!, 'request_changes')">要求修改</button>
              </div>
              <div class="step-actions">
                <label>
                  新版本正文
                  <textarea
                    rows="3"
                    :value="nextBodies[currentArtifact(step)!.id] || ''"
                    @input="nextBodies[currentArtifact(step)!.id] = ($event.target as HTMLTextAreaElement).value"
                  />
                </label>
                <button type="button" @click="saveNext(currentArtifact(step)!)">保存为新版本</button>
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
