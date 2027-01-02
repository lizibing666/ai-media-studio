<script setup lang="ts">
import { onMounted, ref } from "vue"
import {
  approveTrend, createMetric, fetchTrends, getOpsOverview, importMetrics,
  listMetrics, listPackages, listTrends, packageDownloadUrl, rejectTrend,
  type OpsOverview, type PlatformMetric, type PublishPackage, type TrendCandidate,
} from "../api/ops"

const overview = ref<OpsOverview | null>(null)
const trends = ref<TrendCandidate[]>([])
const metrics = ref<PlatformMetric[]>([])
const packages = ref<PublishPackage[]>([])
const error = ref("")
const notice = ref("")
const trendSource = ref("sample")
const csvText = ref("platform,metric_date,content_title,views,likes,comments,shares,followers_gained\ndouyin,2027-01-02,示例,0,0,0,0,0")
const metricForm = ref({ platform: "douyin", metric_date: new Date().toISOString().slice(0, 10),
  content_title: "", views: 0, likes: 0, comments: 0, shares: 0, followers_gained: 0 })

const platformLabel = (p: string) => (p === "douyin" ? "抖音" : "小红书")

async function load() {
  error.value = ""
  try {
    overview.value = await getOpsOverview()
    trends.value = await listTrends()
    metrics.value = await listMetrics()
    packages.value = await listPackages()
  } catch (e) {
    error.value = e instanceof Error ? e.message : "加载失败，后端是否已启动？"
  }
}

async function runFetchTrends() {
  try {
    const r = await fetchTrends(trendSource.value)
    notice.value = `雷达扫描完成：新增 ${r.created}，更新 ${r.updated}，过滤 ${r.skipped}`
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : "抓取失败" }
}

async function decide(id: string, ok: boolean) {
  try { ok ? await approveTrend(id) : await rejectTrend(id); await load() }
  catch (e) { error.value = e instanceof Error ? e.message : "操作失败" }
}

async function submitMetric() {
  try { await createMetric({ ...metricForm.value }); notice.value = "数据已录入"; await load() }
  catch (e) { error.value = e instanceof Error ? e.message : "录入失败" }
}

async function submitImport() {
  try {
    const r = await importMetrics(csvText.value)
    notice.value = `导入完成：成功 ${r.imported}，跳过 ${r.skipped}`; await load()
  } catch (e) { error.value = e instanceof Error ? e.message : "导入失败" }
}

onMounted(load)
</script>

<template>
  <div class="ops">
    <header class="ops-head">
      <h1>运营驾驶舱</h1>
      <p v-if="overview">{{ overview.note }}</p>
      <p v-if="error" class="err">{{ error }}</p>
      <p v-if="notice" class="ok">{{ notice }}</p>
    </header>

    <section v-if="overview" class="cards">
      <div class="card"><span>待审热点</span><strong>{{ overview.counts.trends_pending }}</strong></div>
      <div class="card"><span>待审选题</span><strong>{{ overview.counts.ideas_pending }}</strong></div>
      <div class="card"><span>生产中</span><strong>{{ overview.counts.productions_active }}</strong></div>
      <div class="card"><span>已成片</span><strong>{{ overview.counts.productions_done }}</strong></div>
      <div class="card"><span>发布包</span><strong>{{ overview.counts.packages }}</strong></div>
      <div class="card"><span>素材</span><strong>{{ overview.counts.assets }}</strong></div>
    </section>

    <section v-if="overview" class="panel">
      <h2>员工状态墙</h2>
      <div class="wall">
        <div v-for="emp in overview.employees" :key="emp.name" class="emp">
          <div class="avatar">{{ emp.name[0] }}</div>
          <strong>{{ emp.name }}</strong>
          <small>{{ emp.floor }}F · {{ emp.role }}</small>
          <span class="dot" :class="emp.status" />
          <small>{{ emp.status === "working" ? `忙碌 · 队列 ${emp.queue}` : "待命" }}</small>
        </div>
      </div>
    </section>

    <section v-if="overview" class="panel">
      <h2>生产流水线</h2>
      <div class="pipe">
        <template v-for="(node, i) in overview.pipeline" :key="node.key">
          <div class="node" :class="{ lit: node.count > 0 }">
            <strong>{{ node.label }}</strong><span>{{ node.count }}</span>
          </div>
          <div v-if="i < overview.pipeline.length - 1" class="link" />
        </template>
      </div>
    </section>

    <section v-if="overview" class="panel">
      <h2>平台数据拆分</h2>
      <div class="platforms">
        <div v-for="p in overview.platforms" :key="p.platform" class="platform">
          <h3>{{ platformLabel(p.platform) }}</h3>
          <p v-if="p.records === 0">暂无数据（手动录入或导入后显示，不编造数字）</p>
          <template v-else>
            <p>播放 {{ p.views }} · 点赞 {{ p.likes }} · 评论 {{ p.comments }} · 分享 {{ p.shares }}</p>
            <p>涨粉 {{ p.followers_gained }} · 记录 {{ p.records }} 条 · 最新 {{ p.latest_date }} · 来源 {{ p.data_source }}</p>
          </template>
        </div>
      </div>
    </section>

    <section class="panel">
      <h2>热点雷达</h2>
      <div class="row">
        <select v-model="trendSource">
          <option value="sample">示例数据源（离线验证）</option>
          <option value="weibo">微博公开热搜</option>
          <option value="dailyhot">DailyHotApi（需配置地址）</option>
        </select>
        <button @click="runFetchTrends">扫描热点</button>
      </div>
      <ul class="list">
        <li v-for="t in trends" :key="t.id">
          <span class="score">{{ t.score }}</span>
          <span class="title">{{ t.title }}</span>
          <small>{{ t.source }} · 热度 {{ t.heat }} · {{ t.matched_keywords }}</small>
          <button @click="decide(t.id, true)">批准选题</button>
          <button @click="decide(t.id, false)">驳回</button>
        </li>
        <li v-if="trends.length === 0">暂无待审热点，先扫描一次。</li>
      </ul>
    </section>

    <section class="panel">
      <h2>发布包</h2>
      <ul class="list">
        <li v-for="pkg in packages" :key="pkg.id">
          <span class="title">{{ pkg.title }}</span>
          <small>{{ pkg.platform }} · {{ Math.round(pkg.byte_size / 1024) }} KB · {{ pkg.ai_declaration }}</small>
          <a :href="packageDownloadUrl(pkg.id)">下载发布包</a>
        </li>
        <li v-if="packages.length === 0">暂无发布包。成片完成后在视频生产页生成，或调用发布包接口。</li>
      </ul>
    </section>

    <section class="panel">
      <h2>数据复盘录入</h2>
      <div class="row wrap">
        <select v-model="metricForm.platform">
          <option value="douyin">抖音</option><option value="xiaohongshu">小红书</option>
        </select>
        <input v-model="metricForm.metric_date" type="date" />
        <input v-model="metricForm.content_title" placeholder="内容标题" />
        <input v-model.number="metricForm.views" type="number" placeholder="播放" />
        <input v-model.number="metricForm.likes" type="number" placeholder="点赞" />
        <input v-model.number="metricForm.comments" type="number" placeholder="评论" />
        <input v-model.number="metricForm.shares" type="number" placeholder="分享" />
        <input v-model.number="metricForm.followers_gained" type="number" placeholder="涨粉" />
        <button @click="submitMetric">录入</button>
      </div>
      <textarea v-model="csvText" rows="4" class="csv" />
      <button @click="submitImport">CSV 导入</button>
      <ul class="list">
        <li v-for="m in metrics" :key="m.id">
          <span class="title">{{ platformLabel(m.platform) }} · {{ m.content_title || "（账号汇总）" }}</span>
          <small>{{ m.metric_date }} · 播放 {{ m.views }} · 点赞 {{ m.likes }} · 来源 {{ m.source }}</small>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.ops { --bg:#070b16; --panel:#0d1526; --line:#1e3a5f; --cyan:#22d3ee; --pink:#f472b6; --text:#e2e8f0;
  background:var(--bg); color:var(--text); padding:24px; min-height:100%; }
.ops-head h1 { color:var(--cyan); text-shadow:0 0 18px rgba(34,211,238,.55); margin:0 0 6px; }
.err { color:#f87171; } .ok { color:#34d399; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(130px,1fr)); gap:12px; margin:16px 0; }
.card { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px;
  box-shadow:0 0 16px rgba(34,211,238,.12); display:flex; flex-direction:column; gap:6px; }
.card strong { font-size:28px; color:var(--cyan); }
.panel { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px; margin:16px 0; }
.panel h2 { color:var(--pink); margin-top:0; font-size:18px; }
.wall { display:grid; grid-template-columns:repeat(auto-fit,minmax(120px,1fr)); gap:12px; }
.emp { border:1px solid var(--line); border-radius:12px; padding:12px; display:flex;
  flex-direction:column; align-items:center; gap:4px; text-align:center; }
.avatar { width:44px; height:44px; border-radius:50%; display:grid; place-items:center;
  background:linear-gradient(135deg,var(--cyan),var(--pink)); color:#0b1020; font-weight:700; font-size:20px; }
.dot { width:9px; height:9px; border-radius:50%; background:#64748b; }
.dot.working { background:#34d399; box-shadow:0 0 10px #34d399; }
.pipe { display:flex; align-items:center; overflow-x:auto; padding:8px 0; }
.node { min-width:92px; text-align:center; border:1px solid var(--line); border-radius:10px;
  padding:10px 6px; display:flex; flex-direction:column; gap:4px; opacity:.55; }
.node.lit { opacity:1; border-color:var(--cyan); box-shadow:0 0 14px rgba(34,211,238,.45); color:var(--cyan); }
.link { flex:0 0 22px; height:2px; background:linear-gradient(90deg,var(--cyan),var(--pink)); }
.platforms { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; }
.platform { border:1px solid var(--line); border-radius:12px; padding:14px; }
.row { display:flex; gap:10px; margin-bottom:12px; } .wrap { flex-wrap:wrap; }
.list { list-style:none; padding:0; margin:0; display:flex; flex-direction:column; gap:8px; }
.list li { display:flex; gap:10px; align-items:center; flex-wrap:wrap;
  border-bottom:1px dashed var(--line); padding-bottom:8px; }
.score { color:var(--pink); font-weight:700; } .title { font-weight:600; }
button { background:#123; color:var(--cyan); border:1px solid var(--cyan); border-radius:8px;
  padding:6px 14px; cursor:pointer; } button:hover { box-shadow:0 0 12px rgba(34,211,238,.5); }
input, select, textarea { background:#0a1120; color:var(--text); border:1px solid var(--line);
  border-radius:8px; padding:6px 10px; }
.csv { width:100%; margin:10px 0; font-family:monospace; }
a { color:var(--cyan); }
</style>
