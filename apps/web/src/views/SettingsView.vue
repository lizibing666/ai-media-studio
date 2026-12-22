<script setup lang="ts">
import { ref } from "vue"
import { ApiError, apiBaseUrl } from "../api/client"
import { readHealth } from "../api/resources"
import { readReaperStatus } from "../api/workflows"
import { createRequestGuard } from "../state/requestGuard"

const checking = ref(false)
const health = ref("")
const error = ref("")
const reaper = ref("")
const healthGuard = createRequestGuard()

async function check() {
  const token = healthGuard.next()
  checking.value = true
  error.value = ""
  health.value = ""
  try {
    const result = await readHealth()
    if (!healthGuard.active(token)) return
    health.value = `${result.service}：${result.status}`
    const status = await readReaperStatus()
    if (!healthGuard.active(token)) return
    reaper.value = status.alert
      ? `回收器异常：${status.state}`
      : `回收器：${status.state}，最近回收 ${status.last_reclaimed_count}`
  } catch (caught) {
    if (!healthGuard.active(token)) return
    health.value = ""
    error.value = caught instanceof ApiError ? caught.message : "网络异常，没有得到健康检查结果。"
  } finally {
    if (healthGuard.active(token)) checking.value = false
  }
}
</script>

<template>
  <section class="home">
    <article class="panel">
      <h2>本地工作区</h2>
      <p>当前产品是个人工作室。工作区由服务端决定，这个页面不能切换工作区，也没有用户账号接口。</p>
      <p class="fine-print">接口地址 {{ apiBaseUrl() }}</p>
      <button type="button" class="primary" :disabled="checking" @click="check">检查服务</button>
      <p v-if="health" class="notice info" role="status">{{ health }}</p>
      <p v-if="reaper" class="notice info" role="status">{{ reaper }}</p>
      <p v-if="error" class="notice alert" role="alert">{{ error }}</p>
    </article>
    <article class="panel">
      <h2>尚未建设</h2>
      <ul class="plain-list">
        <li><span>模型供应商、密钥和调用配置还没有对应的管理接口。</span></li>
        <li><span>自动化编排和自动发布不在这个控制台里配置。</span></li>
        <li><span>这里不会展示虚构的模型、账号或任务。</span></li>
      </ul>
    </article>
  </section>
</template>
