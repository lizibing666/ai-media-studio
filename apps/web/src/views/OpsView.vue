<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { RouterLink } from "vue-router"
import {
  approveIdea, approveTrend, createMetric, createPackage, fetchTrends,
  getOpsOverview, getPending, importMetrics, listMetrics, listPackages,
  listTrends, markPublished, packageDownloadUrl, rejectIdea, rejectTrend,
  type Employee, type OpsOverview, type PendingForOwner, type PlatformMetric,
  type PublishPackage, type TrendCandidate,
} from "../api/ops"

const overview = ref<OpsOverview | null>(null)
const trends = ref<TrendCandidate[]>([])
const metrics = ref<PlatformMetric[]>([])
const packages = ref<PublishPackage[]>([])
const pending = ref<PendingForOwner>({ topics: [], publish: [] })
const busyId = ref("")
const error = ref("")
const notice = ref("")
const loading = ref(true)
const trendSource = ref("sample")
const csvText = ref("platform,metric_date,content_title,views,likes,comments,shares,followers_gained\ndouyin,2027-01-02,示例,0,0,0,0,0")
const metricForm = ref({ platform: "douyin", metric_date: new Date().toISOString().slice(0, 10),
  content_title: "", views: 0, likes: 0, comments: 0, shares: 0, followers_gained: 0 })

const platformLabel = (p: string) => (p === "douyin" ? "抖音" : "小红书")
const fmt = (n: number) => n.toLocaleString("zh-CN")

/* 每名员工的配色与跳转目标；头像为代码绘制 SVG，不用图片素材 */
const EMP_META: Record<string, { c1: string; c2: string; hair: string; to: string; task: string }> = {
  "雷达": { c1: "#22d3ee", c2: "#0ea5e9", hair: "#164e63", to: "/ideas", task: "扫描热点" },
  "守门": { c1: "#a78bfa", c2: "#7c3aed", hair: "#2e1065", to: "/reviews", task: "权限审核" },
  "阿剧": { c1: "#f472b6", c2: "#db2777", hair: "#500724", to: "/ideas", task: "写脚本" },
  "妙妙": { c1: "#fb923c", c2: "#ea580c", hair: "#431407", to: "/artifacts", task: "文案分镜" },
  "画画": { c1: "#34d399", c2: "#059669", hair: "#022c22", to: "/productions", task: "画面配音" },
  "阿剪": { c1: "#facc15", c2: "#ca8a04", hair: "#422006", to: "/productions", task: "剪辑字幕" },
  "挑刺": { c1: "#f87171", c2: "#dc2626", hair: "#450a0a", to: "/reviews", task: "质检合规" },
  "阿衡": { c1: "#60a5fa", c2: "#2563eb", hair: "#172554", to: "/workflows", task: "调度流水线" },
  "小发": { c1: "#e879f9", c2: "#c026d3", hair: "#4a044e", to: "/productions", task: "发布互动" },
  "数数": { c1: "#2dd4bf", c2: "#0d9488", hair: "#042f2e", to: "/ops#platform-data", task: "数据复盘" },
}
const meta = (emp: Employee) =>
  EMP_META[emp.name] ?? { c1: "#22d3ee", c2: "#f472b6", hair: "#1e293b", to: "/dashboard", task: emp.role }

const NODE_TO: Record<string, string> = {
  trends: "/ideas", ideas: "/ideas", script: "/artifacts", production: "/productions",
  compose: "/productions", review: "/reviews", package: "/productions",
  publish: "/productions", metrics: "/ops#platform-data",
}

const workingCount = computed(() =>
  overview.value?.employees.filter((e) => e.status === "working").length ?? 0)

const statCards = computed(() => {
  const c = overview.value?.counts ?? {}
  return [
    { label: "待审热点", value: c.trends_pending ?? 0, to: "/ideas", hue: "#22d3ee", sub: "雷达候选" },
    { label: "待审选题", value: c.ideas_pending ?? 0, to: "/ideas", hue: "#f472b6", sub: "等你审批" },
    { label: "生产中", value: c.productions_active ?? 0, to: "/productions", hue: "#a78bfa", sub: "画面/合成" },
    { label: "已成片", value: c.productions_done ?? 0, to: "/productions", hue: "#34d399", sub: "可打包发布" },
    { label: "发布包", value: c.packages ?? 0, to: "/productions", hue: "#facc15", sub: "待平台确认" },
    { label: "素材", value: c.assets ?? 0, to: "/assets", hue: "#fb923c", sub: "素材库" },
  ]
})

async function load() {
  error.value = ""
  try {
    overview.value = await getOpsOverview()
    trends.value = await listTrends()
    metrics.value = await listMetrics()
    packages.value = await listPackages()
    try {
      pending.value = await getPending()
    } catch (e) {
      // 后端还是旧版（未重启）时 /ops/pending 不存在：用旧接口拼待办，
      // 待审热点照样能审批，并明确提示重启后端。
      const status = (e as { status?: number })?.status
      if (status !== 404) throw e
      pending.value = {
        topics: trends.value.map((t) => ({
          kind: "trend" as const, id: t.id, title: t.title,
          detail: t.matched_keywords || t.source, score: t.score,
        })),
        publish: packages.value
          .filter((p) => !p.published_at)
          .map((p) => ({
            kind: "package" as const, id: p.id, job_id: p.video_production_job_id,
            title: p.title, platform: p.platform, has_package: true,
            byte_size: p.byte_size,
          })),
      }
      error.value = "后端还是旧版：请右键打开 start.command 重启一次，待我处理区才能完整显示（当前已用旧接口显示待审热点）。"
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : "加载失败，后端是否已启动？"
  } finally { loading.value = false }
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

async function decideTopic(kind: string, id: string, ok: boolean) {
  busyId.value = id
  try {
    if (kind === "trend") ok ? await approveTrend(id) : await rejectTrend(id)
    else ok ? await approveIdea(id) : await rejectIdea(id)
    notice.value = ok ? "选题已通过，员工开始生产" : "选题已驳回"
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : "操作失败" }
  finally { busyId.value = "" }
}

async function makePackage(jobId: string) {
  busyId.value = jobId
  try {
    await createPackage(jobId)
    notice.value = "发布包已生成，下载后去平台确认发布，记得勾 AI 声明"
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : "生成发布包失败" }
  finally { busyId.value = "" }
}

async function confirmPublished(id: string) {
  busyId.value = id
  try { await markPublished(id); notice.value = "已标记发布，数数会跟进数据"; await load() }
  catch (e) { error.value = e instanceof Error ? e.message : "操作失败" }
  finally { busyId.value = "" }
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

onMounted(async () => {
  await load()
  // 从「数据（双平台）」菜单进来时，数据区异步渲染完再滚过去。
  if (location.hash === "#platform-data") {
    document.getElementById("platform-data")?.scrollIntoView({ behavior: "smooth", block: "start" })
  }
})
</script>

<template>
  <div class="ops">
    <div class="glow glow-a" aria-hidden="true" />
    <div class="glow glow-b" aria-hidden="true" />

    <header class="hero">
      <div>
        <p class="eyebrow">AI MEDIA STUDIO · OPERATIONS</p>
        <h1>运营<span>驾驶舱</span></h1>
        <p class="note">{{ overview?.note ?? "正在连接本地后端…" }}</p>
      </div>
      <div class="hero-side">
        <div class="live"><span class="pulse" />{{ workingCount }}/10 名员工工作中</div>
        <button class="refresh" @click="load">刷新数据</button>
      </div>
    </header>
    <p v-if="error" class="banner err">{{ error }}</p>
    <p v-if="notice" class="banner ok">{{ notice }}</p>
    <p v-if="loading && !overview" class="banner">加载中…</p>


    <section class="todo glass">
      <div class="panel-head">
        <h2>待我处理</h2>
        <span>你只需要管两件事：选题审批 · 发布确认，其余员工自动跑</span>
      </div>
      <div class="todo-grid">
        <div class="todo-col">
          <h3>① 选题审批 <em>{{ pending.topics.length }}</em></h3>
          <ul class="list">
            <li v-for="t in pending.topics" :key="t.kind + t.id">
              <span v-if="t.score !== null" class="score">{{ t.score }}</span>
              <span class="grow">
                <span class="title">{{ t.title }}</span>
                <small>{{ t.kind === "trend" ? "热点候选" : "草稿选题" }} · {{ t.detail }}</small>
              </span>
              <button class="primary" :disabled="busyId === t.id"
                @click="decideTopic(t.kind, t.id, true)">通过</button>
              <button class="ghost" :disabled="busyId === t.id"
                @click="decideTopic(t.kind, t.id, false)">驳回</button>
            </li>
            <li v-if="pending.topics.length === 0" class="empty-li">
              没有待审批选题，雷达扫描到新热点会出现在这里。</li>
          </ul>
        </div>
        <div class="todo-col">
          <h3>② 发布确认 <em>{{ pending.publish.length }}</em></h3>
          <ul class="list">
            <li v-for="item in pending.publish" :key="item.kind + item.id">
              <span class="grow">
                <span class="title">{{ item.title }}</span>
                <small>{{ item.has_package
                  ? `${platformLabel(item.platform === "both" ? "douyin" : item.platform)}等平台 · 发布包 ${Math.round(item.byte_size / 1024)} KB`
                  : "已成片 · 还没生成发布包" }}</small>
              </span>
              <button v-if="!item.has_package" class="primary"
                :disabled="busyId === item.job_id" @click="makePackage(item.job_id)">
                生成发布包</button>
              <template v-else>
                <a class="dl" :href="packageDownloadUrl(item.id)">下载发布包</a>
                <button class="primary" :disabled="busyId === item.id"
                  @click="confirmPublished(item.id)">已发布</button>
              </template>
            </li>
            <li v-if="pending.publish.length === 0" class="empty-li">
              没有待发布成片，成片完成后会出现在这里。</li>
          </ul>
        </div>
      </div>
    </section>

    <section v-if="overview" class="cards">
      <RouterLink v-for="card in statCards" :key="card.label" :to="card.to"
        class="stat glass" :style="{ '--hue': card.hue }">
        <span class="stat-label">{{ card.label }}</span>
        <strong>{{ fmt(card.value) }}</strong>
        <small>{{ card.sub }} →</small>
      </RouterLink>
    </section>

    <section v-if="overview" id="platform-data" class="panel glass">
      <div class="panel-head">
        <h2>双平台数据</h2>
        <span>抖音 / 小红书拆分 · 无数据不编造</span>
      </div>
      <div class="platforms">
        <article v-for="p in overview.platforms" :key="p.platform" class="platform"
          :class="p.platform">
          <header>
            <h3>{{ platformLabel(p.platform) }}</h3>
            <span>{{ p.records ? `${p.records} 条记录 · 最新 ${p.latest_date}` : "未接入" }}</span>
          </header>
          <p v-if="p.records === 0" class="empty">暂无数据<br><small>在页面底部「数据录入」折叠区录入或 CSV 导入后显示</small></p>
          <div v-else class="metric-grid">
            <div><span>播放</span><strong>{{ fmt(p.views) }}</strong></div>
            <div><span>点赞</span><strong>{{ fmt(p.likes) }}</strong></div>
            <div><span>评论</span><strong>{{ fmt(p.comments) }}</strong></div>
            <div><span>分享</span><strong>{{ fmt(p.shares) }}</strong></div>
            <div><span>涨粉</span><strong>{{ fmt(p.followers_gained) }}</strong></div>
            <div><span>来源</span><strong class="src">{{ p.data_source }}</strong></div>
          </div>
        </article>
      </div>
    </section>

    <section v-if="overview" class="panel glass">
      <div class="panel-head">
        <h2>员工状态墙</h2>
        <span>10 名 AI 员工 · 点卡片进对应工作区</span>
      </div>
      <div class="wall">
        <RouterLink v-for="emp in overview.employees" :key="emp.name" :to="meta(emp).to"
          class="emp" :class="{ busy: emp.status === 'working' }"
          :style="{ '--c1': meta(emp).c1, '--c2': meta(emp).c2 }">
          <span class="floor">{{ emp.floor }}F</span>
          <svg class="avatar" viewBox="0 0 80 80" role="img" :aria-label="emp.name">
            <defs>
              <linearGradient :id="`g-${emp.name}`" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" :stop-color="meta(emp).c1" />
                <stop offset="1" :stop-color="meta(emp).c2" />
              </linearGradient>
            </defs>
            <circle cx="40" cy="40" r="37" :fill="`url(#g-${emp.name})`" opacity="0.22" />
            <path d="M14 78c3-13 13-19 26-19s23 6 26 19z" :fill="`url(#g-${emp.name})`" />
            <circle cx="40" cy="36" r="17" fill="#ffd9b8" />
            <path d="M23 34c0-11 8-18 17-18s17 7 17 18c-5-7-10-9-17-9s-12 2-17 9z" :fill="meta(emp).hair" />
            <circle cx="33.5" cy="37" r="2.1" fill="#1f2937" />
            <circle cx="46.5" cy="37" r="2.1" fill="#1f2937" />
            <circle cx="29" cy="43" r="3" fill="#fda4af" opacity="0.75" />
            <circle cx="51" cy="43" r="3" fill="#fda4af" opacity="0.75" />
            <path d="M35 45c3 3 7 3 10 0" stroke="#9a3412" stroke-width="2" fill="none" stroke-linecap="round" />
            <rect x="31" y="62" width="18" height="9" rx="4.5" fill="#0b1020" opacity="0.55" />
            <text x="40" y="69.5" text-anchor="middle" font-size="7" fill="#fff">{{ emp.name[0] }}</text>
          </svg>
          <strong>{{ emp.name }}</strong>
          <small class="role">{{ emp.role }}</small>
          <span class="status">
            <i :class="emp.status" />
            {{ emp.status === "working" ? `${meta(emp).task} · 队列 ${emp.queue}` : "待命" }}
          </span>
        </RouterLink>
      </div>
    </section>

    <section v-if="overview" class="panel glass">
      <div class="panel-head">
        <h2>生产流水线</h2>
        <span>9 个节点 · 发光 = 有任务在跑 · 点节点跳转</span>
      </div>
      <div class="pipe">
        <template v-for="(node, i) in overview.pipeline" :key="node.key">
          <RouterLink :to="NODE_TO[node.key] ?? '/dashboard'" class="node"
            :class="{ lit: node.count > 0 }">
            <span class="node-idx">{{ i + 1 }}</span>
            <strong>{{ node.label }}</strong>
            <span class="node-count">{{ node.count }}</span>
          </RouterLink>
          <div v-if="i < overview.pipeline.length - 1" class="link"
            :class="{ lit: node.count > 0 }" aria-hidden="true" />
        </template>
      </div>
    </section>


    <details class="fold glass">
      <summary>热点扫描与发布包（一般不用管，点开查看）</summary>
    <div class="duo">
      <section class="panel glass">
        <div class="panel-head"><h2>热点雷达</h2><span>雷达扫描 · 你审批</span></div>
        <div class="row">
          <select v-model="trendSource">
            <option value="sample">示例数据源（离线验证）</option>
            <option value="weibo">微博公开热搜</option>
            <option value="dailyhot">DailyHotApi（需配置地址）</option>
          </select>
          <button class="primary" @click="runFetchTrends">扫描热点</button>
        </div>
        <ul class="list">
          <li v-for="t in trends" :key="t.id">
            <span class="score">{{ t.score }}</span>
            <span class="grow">
              <span class="title">{{ t.title }}</span>
              <small>{{ t.source }} · 热度 {{ fmt(t.heat) }} · {{ t.matched_keywords }}</small>
            </span>
            <button @click="decide(t.id, true)">批准选题</button>
            <button class="ghost" @click="decide(t.id, false)">驳回</button>
          </li>
          <li v-if="trends.length === 0" class="empty-li">暂无待审热点，先扫描一次。</li>
        </ul>
      </section>

      <section class="panel glass">
        <div class="panel-head"><h2>发布包</h2><span>成片 + 文案 + 清单</span></div>
        <ul class="list">
          <li v-for="pkg in packages" :key="pkg.id">
            <span class="grow">
              <span class="title">{{ pkg.title }}</span>
              <small>{{ platformLabel(pkg.platform) }} · {{ Math.round(pkg.byte_size / 1024) }} KB · {{ pkg.ai_declaration }}</small>
            </span>
            <a class="dl" :href="packageDownloadUrl(pkg.id)">下载</a>
          </li>
          <li v-if="packages.length === 0" class="empty-li">暂无发布包。成片完成后在视频生产页生成。</li>
        </ul>
      </section>
    </div>

    </details>

    <details class="fold glass">
      <summary>数据录入：手动录入 / CSV 导入（平台数据自动同步接入前用）</summary>
    <section class="panel glass">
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
        <button class="primary" @click="submitMetric">录入</button>
      </div>
      <textarea v-model="csvText" rows="4" class="csv" />
      <button @click="submitImport">CSV 导入</button>
      <ul class="list metrics-list">
        <li v-for="m in metrics" :key="m.id">
          <span class="grow">
            <span class="title">{{ platformLabel(m.platform) }} · {{ m.content_title || "（账号汇总）" }}</span>
            <small>{{ m.metric_date }} · 播放 {{ fmt(m.views) }} · 点赞 {{ fmt(m.likes) }} · 来源 {{ m.source }}</small>
          </span>
        </li>
      </ul>
    </section>
    </details>
  </div>
</template>

<style scoped>
.ops {
  --cyan: #22d3ee; --pink: #f472b6; --violet: #a78bfa; --text: #e6eefc; --dim: #8fa3c0;
  --line: rgba(103, 232, 249, 0.18);
  position: relative; color: var(--text); padding: 28px; min-height: 100%; overflow: hidden;
  background:
    linear-gradient(rgba(34, 211, 238, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(34, 211, 238, 0.045) 1px, transparent 1px),
    radial-gradient(900px 480px at 85% -10%, rgba(167, 139, 250, 0.22), transparent 60%),
    radial-gradient(800px 460px at -10% 30%, rgba(34, 211, 238, 0.16), transparent 60%),
    linear-gradient(160deg, #05070f, #0a0f22 55%, #0d0820);
  background-size: 44px 44px, 44px 44px, auto, auto, auto;
}
.glow { position: absolute; border-radius: 50%; filter: blur(90px); pointer-events: none; }
.glow-a { width: 420px; height: 420px; right: -120px; top: -160px; background: rgba(244, 114, 182, 0.2); }
.glow-b { width: 380px; height: 380px; left: -140px; top: 420px; background: rgba(34, 211, 238, 0.18); }
.glass {
  background: linear-gradient(150deg, rgba(255, 255, 255, 0.075), rgba(255, 255, 255, 0.025));
  border: 1px solid var(--line); border-radius: 18px;
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.09);
}
.hero { position: relative; display: flex; justify-content: space-between; align-items: flex-end;
  gap: 20px; flex-wrap: wrap; margin-bottom: 20px; }
.eyebrow { letter-spacing: 0.32em; font-size: 11px; color: var(--cyan); margin: 0 0 6px; }
.hero h1 { margin: 0; font-size: clamp(34px, 5vw, 52px); line-height: 1.05; font-weight: 800;
  color: #f0f9ff; text-shadow: 0 0 26px rgba(34, 211, 238, 0.65), 0 0 60px rgba(34, 211, 238, 0.3); }
.hero h1 span { background: linear-gradient(90deg, var(--cyan), var(--pink));
  -webkit-background-clip: text; background-clip: text; color: transparent;
  filter: drop-shadow(0 0 14px rgba(244, 114, 182, 0.55)); }
.note { color: var(--dim); margin: 10px 0 0; max-width: 640px; }
.hero-side { display: flex; flex-direction: column; align-items: flex-end; gap: 10px; }
.live { display: flex; align-items: center; gap: 8px; color: #a5f3fc; font-size: 13px;
  border: 1px solid var(--line); border-radius: 999px; padding: 6px 14px;
  background: rgba(34, 211, 238, 0.08); box-shadow: 0 0 18px rgba(34, 211, 238, 0.18); }
.pulse { width: 9px; height: 9px; border-radius: 50%; background: #34d399;
  box-shadow: 0 0 12px #34d399; animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: 0.35; transform: scale(0.8); } }
.banner { position: relative; border-radius: 12px; padding: 10px 16px; }
.banner.err { color: #fca5a5; background: rgba(248, 113, 113, 0.1); border: 1px solid rgba(248, 113, 113, 0.4); }
.banner.ok { color: #6ee7b7; background: rgba(52, 211, 153, 0.1); border: 1px solid rgba(52, 211, 153, 0.4); }

.cards { position: relative; display: grid; gap: 14px; margin-bottom: 18px;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.stat { padding: 16px 18px; text-decoration: none; color: var(--text); display: flex;
  flex-direction: column; gap: 2px; transition: transform 0.18s, box-shadow 0.18s; }
.stat:hover { transform: translateY(-3px);
  box-shadow: 0 16px 38px rgba(0, 0, 0, 0.5), 0 0 24px color-mix(in srgb, var(--hue) 45%, transparent); }
.stat::before { content: ""; height: 3px; border-radius: 99px; margin-bottom: 10px;
  background: linear-gradient(90deg, var(--hue), transparent);
  box-shadow: 0 0 12px var(--hue); }
.stat-label { color: var(--dim); font-size: 13px; }
.stat strong { font-size: 34px; line-height: 1.1; color: var(--hue);
  text-shadow: 0 0 18px color-mix(in srgb, var(--hue) 70%, transparent); }
.stat small { color: var(--dim); }

.panel { position: relative; padding: 20px 22px; margin-bottom: 18px; }
.panel-head { display: flex; justify-content: space-between; align-items: baseline;
  gap: 14px; flex-wrap: wrap; margin-bottom: 16px; }
.panel-head h2 { margin: 0; font-size: 19px; color: #fdf4ff;
  text-shadow: 0 0 16px rgba(244, 114, 182, 0.55); }
.panel-head span { color: var(--dim); font-size: 12.5px; }

.wall { display: grid; gap: 13px; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); }
.emp { position: relative; text-decoration: none; color: var(--text); text-align: center;
  border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 16px; padding: 16px 8px 13px;
  background: linear-gradient(165deg, rgba(255, 255, 255, 0.06), rgba(255, 255, 255, 0.015));
  display: flex; flex-direction: column; align-items: center; gap: 3px;
  transition: transform 0.18s, box-shadow 0.18s, border-color 0.18s; }
.emp:hover { transform: translateY(-4px); border-color: var(--c1);
  box-shadow: 0 14px 30px rgba(0, 0, 0, 0.5), 0 0 22px color-mix(in srgb, var(--c1) 50%, transparent); }
.emp.busy { border-color: color-mix(in srgb, var(--c1) 65%, transparent);
  box-shadow: 0 0 20px color-mix(in srgb, var(--c1) 32%, transparent); }
.floor { position: absolute; top: 8px; left: 10px; font-size: 10.5px; letter-spacing: 0.08em;
  color: var(--c1); border: 1px solid color-mix(in srgb, var(--c1) 55%, transparent);
  border-radius: 99px; padding: 1px 7px; }
.avatar { width: 74px; height: 74px; filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.5)); }
.emp strong { font-size: 16px; }
.role { color: var(--dim); }
.status { margin-top: 7px; display: inline-flex; align-items: center; gap: 6px; font-size: 12px;
  color: #cbd5e1; background: rgba(2, 6, 23, 0.55); border-radius: 99px; padding: 3px 10px; }
.status i { width: 8px; height: 8px; border-radius: 50%; background: #64748b; }
.status i.working { background: #34d399; box-shadow: 0 0 10px #34d399;
  animation: pulse 1.6s ease-in-out infinite; }

.pipe { display: flex; align-items: stretch; overflow-x: auto; padding: 10px 2px 14px; }
.node { flex: 1 0 104px; text-decoration: none; color: var(--dim); text-align: center;
  border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 14px; padding: 13px 6px 11px;
  background: rgba(2, 6, 23, 0.45); display: flex; flex-direction: column; align-items: center; gap: 5px;
  transition: transform 0.18s, box-shadow 0.18s; }
.node:hover { transform: translateY(-3px); }
.node-idx { width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
  font-size: 12px; border: 1px solid rgba(255, 255, 255, 0.25); }
.node strong { font-size: 14px; color: inherit; }
.node-count { font-size: 20px; font-weight: 700; }
.node.lit { color: #ecfeff; border-color: var(--cyan);
  background: linear-gradient(165deg, rgba(34, 211, 238, 0.22), rgba(244, 114, 182, 0.12));
  box-shadow: 0 0 22px rgba(34, 211, 238, 0.45), inset 0 0 18px rgba(34, 211, 238, 0.15); }
.node.lit .node-idx { background: var(--cyan); color: #082f3a; border-color: var(--cyan);
  box-shadow: 0 0 14px var(--cyan); }
.node.lit .node-count { color: var(--cyan); text-shadow: 0 0 14px rgba(34, 211, 238, 0.8); }
.link { flex: 0 0 26px; align-self: center; height: 3px; border-radius: 99px;
  background: rgba(100, 116, 139, 0.45); }
.link.lit { background: linear-gradient(90deg, var(--cyan), var(--pink));
  box-shadow: 0 0 12px rgba(34, 211, 238, 0.75); }

.platforms { display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
.platform { border-radius: 16px; padding: 18px; border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(2, 6, 23, 0.45); }
.platform.douyin { box-shadow: inset 0 0 34px rgba(34, 211, 238, 0.09), 0 0 20px rgba(244, 114, 182, 0.14);
  border-color: rgba(34, 211, 238, 0.35); }
.platform.xiaohongshu { box-shadow: inset 0 0 34px rgba(244, 63, 94, 0.1), 0 0 20px rgba(244, 63, 94, 0.16);
  border-color: rgba(244, 63, 94, 0.4); }
.platform header { display: flex; justify-content: space-between; align-items: baseline; }
.platform h3 { margin: 0; font-size: 20px; }
.platform.douyin h3 { color: #a5f3fc; text-shadow: 0 0 14px rgba(34, 211, 238, 0.7); }
.platform.xiaohongshu h3 { color: #fecdd3; text-shadow: 0 0 14px rgba(244, 63, 94, 0.75); }
.platform header span { color: var(--dim); font-size: 12px; }
.empty { color: var(--dim); text-align: center; padding: 22px 0 10px; line-height: 1.9; }
.metric-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 14px; }
.metric-grid div { background: rgba(255, 255, 255, 0.045); border-radius: 12px; padding: 10px 12px;
  display: flex; flex-direction: column; }
.metric-grid span { color: var(--dim); font-size: 12px; }
.metric-grid strong { font-size: 21px; }
.metric-grid .src { font-size: 14px; padding-top: 4px; }

.todo { position: relative; padding: 20px 22px; margin-bottom: 18px;
  border-color: rgba(244, 114, 182, 0.45);
  box-shadow: 0 18px 44px rgba(0,0,0,.45), 0 0 30px rgba(244,114,182,.22),
    inset 0 1px 0 rgba(255,255,255,.09); }
.todo-grid { display: grid; gap: 22px;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); }
.todo-col h3 { margin: 0 0 8px; font-size: 16px; color: #fdf4ff; }
.todo-col h3 em { font-style: normal; color: var(--pink);
  text-shadow: 0 0 12px rgba(244,114,182,.7); margin-left: 4px; }
.fold { position: relative; padding: 14px 20px; margin-bottom: 18px; }
.fold summary { cursor: pointer; color: var(--dim); font-size: 14px;
  padding: 4px 0; list-style: none; }
.fold summary::before { content: "▸ "; color: var(--cyan); }
.fold[open] summary::before { content: "▾ "; }
.fold .duo, .fold .panel { margin-top: 14px; }
.duo { display: grid; gap: 18px; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); }
.row { display: flex; gap: 10px; margin-bottom: 12px; }
.wrap { flex-wrap: wrap; }
.list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; }
.list li { display: flex; gap: 11px; align-items: center; padding: 10px 2px;
  border-bottom: 1px dashed rgba(103, 232, 249, 0.14); }
.list li:last-child { border-bottom: none; }
.grow { flex: 1; display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.grow small { color: var(--dim); }
.score { min-width: 40px; text-align: center; font-weight: 800; color: var(--pink);
  text-shadow: 0 0 12px rgba(244, 114, 182, 0.65); }
.title { font-weight: 600; }
.empty-li { color: var(--dim); }
.metrics-list { margin-top: 12px; }

button, .dl { background: rgba(34, 211, 238, 0.1); color: #a5f3fc; text-decoration: none;
  border: 1px solid rgba(34, 211, 238, 0.55); border-radius: 9px; padding: 6px 14px;
  cursor: pointer; font-size: 13.5px; transition: box-shadow 0.15s; white-space: nowrap; }
button:hover, .dl:hover { box-shadow: 0 0 16px rgba(34, 211, 238, 0.55); }
button.primary { background: linear-gradient(90deg, rgba(34, 211, 238, 0.85), rgba(244, 114, 182, 0.85));
  color: #0b1020; font-weight: 700; border: none; }
button.ghost { background: transparent; color: var(--dim); border-color: rgba(255, 255, 255, 0.18); }
.refresh { padding: 7px 18px; }
input, select, textarea { background: rgba(2, 6, 23, 0.65); color: var(--text);
  border: 1px solid rgba(103, 232, 249, 0.25); border-radius: 9px; padding: 7px 11px; }
input[type="number"] { width: 92px; }
.csv { width: 100%; margin: 4px 0 12px; font-family: ui-monospace, monospace; }
@media (max-width: 720px) { .ops { padding: 18px 14px; } .hero-side { align-items: flex-start; } }
</style>
