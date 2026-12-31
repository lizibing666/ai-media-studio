<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue"
import { ApiError } from "../api/client"
import {
  auditionClipUrl,
  createAudition,
  readAuditionCatalog,
  readAuditionStatus,
  readLatestAudition,
  saveAuditionScores,
  type AuditionCatalog,
  type AuditionClip,
  type AuditionSession,
  type AuditionStatus,
} from "../api/auditions"
import EmptyState from "../components/ui/EmptyState.vue"
import ErrorState from "../components/ui/ErrorState.vue"
import LoadingState from "../components/ui/LoadingState.vue"
import StatusBadge from "../components/ui/StatusBadge.vue"
import { createRequestGuard } from "../state/requestGuard"

const kinds = [
  { id: "documentary", label: "纪录片" },
  { id: "tech", label: "科技内容" },
  { id: "knowledge", label: "知识讲解" },
  { id: "story", label: "情绪故事" },
  { id: "entertainment", label: "娱乐短视频" },
]

const providerLabel: Record<string, string> = {
  "aliyun-cosyvoice": "阿里云 CosyVoice 3.5 Flash",
  volcengine: "火山引擎 seed-tts-2.0",
  elevenlabs: "ElevenLabs Eleven v3 / v4",
}

const loading = ref(true)
const error = ref("")
const notice = ref("")
const busy = ref(false)
const kind = ref("knowledge")
const status = ref<AuditionStatus | null>(null)
const catalog = ref<AuditionCatalog | null>(null)
const session = ref<AuditionSession | null>(null)
const overrides = reactive<Record<string, { speaker: string; speed: number }>>({})
const scores = reactive<Record<string, Record<string, number | null>>>({})
const activeProvider = ref("aliyun-cosyvoice")
const pageGuard = createRequestGuard()

function clipIsReal(clip: AuditionClip | null | undefined) {
  return Boolean(clip && clip.status === "generated" && clip.real_provider_audio && clip.audio_path)
}

function speakerLabel(speaker: string, name?: string) {
  const display = (name || "").trim()
  const id = (speaker || "").trim()
  if (display && id && display !== id) return `${display}（${id}）`
  return display || id || "未指定"
}

function generationStatus(clip: AuditionClip) {
  if (clipIsReal(clip)) return "已生成"
  if (clip.status === "failed") return "生成失败"
  if (clip.status === "generated") return "未试听"
  return clip.status === "skipped" ? "已跳过" : clip.status || "未试听"
}

const compareClip = computed(() => {
  const clips = session.value?.clips || []
  return clips.find((clip) => clip.provider === activeProvider.value) || clips[0] || null
})

function selectProvider(provider: string) {
  activeProvider.value = provider
}

watch(session, (next, previous) => {
  if (!next?.clips.length) return
  if (!previous) {
    activeProvider.value = next.clips.find(clipIsReal)?.provider || next.clips[0].provider
    return
  }
  const current = next.clips.find((clip) => clip.provider === activeProvider.value)
  if (current) return
  activeProvider.value = next.clips.find(clipIsReal)?.provider || next.clips[0].provider
})

function explain(caught: unknown) {
  return caught instanceof ApiError ? caught.message : "网络异常，没有得到试听结果。"
}

async function load() {
  const token = pageGuard.next()
  loading.value = true
  error.value = ""
  try {
    const [nextStatus, nextCatalog] = await Promise.all([
      readAuditionStatus(),
      readAuditionCatalog(kind.value),
    ])
    if (!pageGuard.active(token)) return
    status.value = nextStatus
    catalog.value = nextCatalog
    for (const item of nextCatalog.recommendations) {
      overrides[item.provider] = {
        speaker: item.speaker,
        speed: item.speed,
      }
    }
    try {
      session.value = await readLatestAudition()
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 404) session.value = null
      else throw caught
    }
  } catch (caught) {
    if (!pageGuard.active(token)) return
    error.value = explain(caught)
  } finally {
    if (pageGuard.active(token)) loading.value = false
  }
}

async function changeKind() {
  for (const key of Object.keys(overrides)) delete overrides[key]
  await load()
}

watch(kind, () => {
  void changeKind()
})

async function generate() {
  busy.value = true
  notice.value = ""
  try {
    const payload: Record<string, { speaker?: string; speed?: number }> = {}
    for (const [provider, item] of Object.entries(overrides)) {
      payload[provider] = {
        speaker: item.speaker || undefined,
        speed: item.speed,
      }
    }
    session.value = await createAudition({ content_kind: kind.value, overrides: payload })
    const firstReal = session.value.clips.find(clipIsReal)
    activeProvider.value = firstReal?.provider || session.value.clips[0]?.provider || activeProvider.value
    notice.value = "已按同一段 P-01 旁白完成三家检查。未确认免费额度的供应商已跳过。"
  } catch (caught) {
    notice.value = explain(caught)
  } finally {
    busy.value = false
  }
}

async function submitScores() {
  if (!session.value) return
  busy.value = true
  try {
    session.value = await saveAuditionScores(session.value.id, scores)
    notice.value = "已保存人工评分。未生成的试听不会记分。"
  } catch (caught) {
    notice.value = explain(caught)
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="home">
    <LoadingState v-if="loading" />
    <ErrorState v-else-if="error" :message="error" @retry="load" />
    <template v-else>
      <p class="fine-print">
        三家使用同一段 P-01 中文旁白。先检查账户和免费额度；无法确认免费额度，或无法确认额度耗尽后不会自动后付费时，跳过该供应商。
        不会用测试音频冒充真实供应商结果，也不会覆盖现有成片。ElevenLabs Free 仅用于内部非商业试听。
      </p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <article class="panel">
        <h2>P-01 旁白</h2>
        <p>{{ status?.text }}</p>
        <p class="fine-print">字符数 {{ status?.character_count }}。付费调用开关：关闭。</p>
      </article>
      <article class="panel">
        <header class="panel-head">
          <h2>导演选音</h2>
        </header>
        <div class="toolbar">
          <label>
            内容类型
            <select v-model="kind">
              <option v-for="item in kinds" :key="item.id" :value="item.id">{{ item.label }}</option>
            </select>
          </label>
          <button type="button" class="primary" :disabled="busy" @click="generate">生成并排试听</button>
        </div>
        <div class="metrics">
          <article v-for="item in catalog?.recommendations || []" :key="item.provider" class="panel">
            <h3>{{ providerLabel[item.provider] || item.provider }}</h3>
            <p>供应商 {{ providerLabel[item.provider] || item.provider }}</p>
            <p>模型 {{ item.model }}</p>
            <p>音色 {{ speakerLabel(item.speaker, item.speaker_name) }}</p>
            <p class="fine-print">{{ item.reason }}</p>
            <label>
              音色
              <input v-model="overrides[item.provider].speaker" type="text" :disabled="!overrides[item.provider]" />
            </label>
            <label>
              语速
              <input v-model.number="overrides[item.provider].speed" type="number" min="0.5" max="2" step="0.01" />
            </label>
            <p v-if="status">
              <StatusBadge
                :status="status.providers.find((row) => row.provider === item.provider)?.allowed ? 'ready' : 'blocked'"
                :label="status.providers.find((row) => row.provider === item.provider)?.allowed ? '可试听' : '未试听'"
              />
            </p>
            <p class="fine-print">
              {{ status?.providers.find((row) => row.provider === item.provider)?.reason }}
            </p>
          </article>
        </div>
      </article>
      <article class="panel">
        <h2>同一段旁白对比试听</h2>
        <p class="fine-print">三家使用同一段 P-01 中文旁白。可切换供应商播放对比；只有标记为真实音频的结果才会出现播放器。</p>
        <EmptyState
          v-if="!session"
          title="还没有试听记录"
          detail="点击生成后，只有真实供应商音频会显示播放器。"
        />
        <template v-else>
          <p class="fine-print">当前试听记录内容类型：{{ session.content_kind }}。旁白 {{ session.character_count }} 字。</p>
          <div class="toolbar" role="tablist" aria-label="切换试听供应商">
            <button
              v-for="clip in session.clips"
              :key="clip.provider"
              type="button"
              :class="{ primary: activeProvider === clip.provider }"
              :aria-pressed="activeProvider === clip.provider"
              @click="selectProvider(clip.provider)"
            >
              {{ providerLabel[clip.provider] || clip.provider }}
            </button>
          </div>
          <article v-if="compareClip" class="panel">
            <h3>{{ providerLabel[compareClip.provider] || compareClip.provider }}</h3>
            <p>
              <StatusBadge
                :status="clipIsReal(compareClip) ? 'ready' : 'blocked'"
                :label="clipIsReal(compareClip) ? '真实音频' : '未试听'"
              />
            </p>
            <p>供应商 {{ providerLabel[compareClip.provider] || compareClip.provider }}</p>
            <p>模型 {{ compareClip.model }}</p>
            <p>音色 {{ speakerLabel(compareClip.speaker, compareClip.speaker_name) }}</p>
            <p>生成状态 {{ generationStatus(compareClip) }} · 语速 {{ compareClip.speed }}</p>
            <p v-if="clipIsReal(compareClip) && compareClip.audio_path">
              <audio :key="compareClip.provider" controls :src="auditionClipUrl(compareClip.audio_path)" />
            </p>
            <p v-else class="notice" role="status">未试听：{{ compareClip.skip_reason }}</p>
            <p class="fine-print">
              耗时 {{ compareClip.elapsed_ms ?? "—" }} ms · 时长 {{ compareClip.duration_ms ?? "—" }} ms · 费用
              {{ compareClip.cost_cny ?? "—" }}
            </p>
            <p v-if="compareClip.provider === 'elevenlabs'" class="fine-print">
              ElevenLabs Free 试听需保留归属：音频由 ElevenLabs 生成，仅限内部非商业对比。
            </p>
          </article>
        </template>
      </article>
      <article class="panel">
        <h2>并排试听</h2>
        <EmptyState
          v-if="!session"
          title="还没有试听记录"
          detail="点击生成后，只有真实供应商音频会显示播放器。"
        />
        <div v-else class="metrics">
          <article v-for="clip in session.clips" :key="clip.provider" class="panel">
            <h3>{{ providerLabel[clip.provider] || clip.provider }}</h3>
            <p>
              <StatusBadge
                :status="clipIsReal(clip) ? 'ready' : 'blocked'"
                :label="clipIsReal(clip) ? '真实音频' : '未试听'"
              />
            </p>
            <p>供应商 {{ providerLabel[clip.provider] || clip.provider }}</p>
            <p>模型 {{ clip.model }}</p>
            <p>音色 {{ speakerLabel(clip.speaker, clip.speaker_name) }}</p>
            <p>生成状态 {{ generationStatus(clip) }} · 语速 {{ clip.speed }}</p>
            <p v-if="clipIsReal(clip) && clip.audio_path">
              <audio controls :src="auditionClipUrl(clip.audio_path)" />
            </p>
            <p v-else class="notice" role="status">未试听：{{ clip.skip_reason }}</p>
            <p class="fine-print">
              耗时 {{ clip.elapsed_ms ?? "—" }} ms · 时长 {{ clip.duration_ms ?? "—" }} ms · 费用
              {{ clip.cost_cny ?? "—" }}
            </p>
            <p v-if="clip.provider === 'elevenlabs'" class="fine-print">
              ElevenLabs Free 试听需保留归属：音频由 ElevenLabs 生成，仅限内部非商业对比。
            </p>
            <div v-if="clipIsReal(clip)" class="toolbar">
              <label>发音 <input v-model.number="(scores[clip.provider] ||= {}).pronunciation" type="number" min="1" max="5" /></label>
              <label>自然 <input v-model.number="(scores[clip.provider] ||= {}).naturalness" type="number" min="1" max="5" /></label>
              <label>韵律 <input v-model.number="(scores[clip.provider] ||= {}).rhythm" type="number" min="1" max="5" /></label>
              <label>情绪 <input v-model.number="(scores[clip.provider] ||= {}).emotion" type="number" min="1" max="5" /></label>
              <label>稳定 <input v-model.number="(scores[clip.provider] ||= {}).stability" type="number" min="1" max="5" /></label>
            </div>
          </article>
        </div>
        <button v-if="session" type="button" :disabled="busy" @click="submitScores">保存评分</button>
      </article>
    </template>
  </section>
</template>
