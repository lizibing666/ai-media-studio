<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRoute } from "vue-router"
import { ApiError } from "../api/client"
import {
  claimStep,
  failStep,
  getExecution,
  retryStep,
  startStep,
  succeedStep,
  type ExecutionView,
  type StepExecution,
} from "../api/workflows"

const route = useRoute()
const execution = ref<ExecutionView | null>(null)
const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const resultText = ref("")
const failureText = ref("")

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

async function load() {
  loading.value = true
  error.value = ""
  try {
    execution.value = await getExecution(instanceId.value)
  } catch (caught) {
    execution.value = null
    error.value = caught instanceof ApiError ? caught.message : "执行详情加载失败。"
  } finally {
    loading.value = false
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
      await load()
    } else {
      notice.value = caught instanceof ApiError ? caught.message : "操作失败。"
    }
  } finally {
    busy.value = false
  }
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
