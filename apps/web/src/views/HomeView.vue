<script setup lang="ts">
import { studioSnapshot } from "../data/mockStudio"

const metrics = [
  { label: "系统运行状态", value: studioSnapshot.systemStatus, detail: studioSnapshot.statusDetail },
  { label: "项目数量", value: String(studioSnapshot.projectCount), detail: "样例计数" },
  { label: "待处理任务", value: String(studioSnapshot.pendingTaskCount), detail: "样例计数" },
]
</script>

<template>
  <section class="home">
    <header class="topbar">
      <div>
        <p class="eyebrow">个人工作室</p>
        <h1>{{ studioSnapshot.studioName }}</h1>
      </div>
      <p class="mock-flag">{{ studioSnapshot.label }}</p>
    </header>
    <p class="notice" role="status">{{ studioSnapshot.notice }}</p>
    <div class="metrics">
      <article v-for="metric in metrics" :key="metric.label" class="metric">
        <p>{{ metric.label }}</p>
        <strong>{{ metric.value }}</strong>
        <span>{{ metric.detail }}</span>
      </article>
    </div>
    <section class="tasks">
      <div class="tasks-head">
        <h2>最近任务</h2>
        <span>样例列表</span>
      </div>
      <ul>
        <li v-for="task in studioSnapshot.recentTasks" :key="task.id">
          <div>
            <strong>{{ task.title }}</strong>
            <span>{{ task.id }} · {{ task.time }}</span>
          </div>
          <em :data-state="task.state">{{ task.state }}</em>
        </li>
      </ul>
    </section>
  </section>
</template>
