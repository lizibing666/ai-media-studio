# P-03 多供应商配音试听与智能选音

日期：2026-12-31。分支 `feat/p03-tts-audition`。基线 PR #22 HEAD `371a5205facf17b3e029ef2cf221a55140e72351`。

本批只做：同一段 P-01 中文旁白的三家试听、免费额度闸门、导演选音建议、并排试听页。不改正式库结构，不覆盖现有配音和成片，不购买套餐，不充值，不调用未确认免费额度的接口。测试桩音频不得写成真实供应商试听结果。

## 1. 供应商

| 供应商标识 | 模型 | 用途 |
| --- | --- | --- |
| `aliyun-cosyvoice` | `cosyvoice-v3.5-flash` | 试听对比 |
| `volcengine` | `seed-tts-2.0` | 试听对比；既有成片配音链路保持不变 |
| `elevenlabs` | 优先 `eleven_v4`，不可用时 `eleven_v3` | 试听对比。Free 仅内部非商业试听 |

既有 `TTS_PROVIDER=macos-say`、`volcengine`、`local-stub` 成片配音路径不改。试听走独立配置，不复用成片 `TTS_*` 去切换供应商。

ElevenLabs 不是国内云端模型。本批仅作为产品负责人指定的试听对比供应商接入统一适配层，不引入供应商 SDK，不把它设为成片默认配音。

## 2. 官方接口

对照 2026-12-31 公开文档，不猜测字段。

### 阿里云 CosyVoice 3.5 Flash

- 文档：[CosyVoice HTTP API](https://help.aliyun.com/zh/model-studio/cosyvoice-tts-http-api)、[音色列表](https://help.aliyun.com/zh/model-studio/cosyvoice-voice-list)、[新人免费额度](https://help.aliyun.com/zh/model-studio/new-free-quota)
- `POST https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer`
- 请求头 `Authorization: Bearer <API Key>`
- 非流式：`model`、`input.text`、`input.voice`、`input.format=mp3`、`input.sample_rate=24000`、`input.rate`
- 响应音频在 `output.audio.url`，有效期 24 小时
- `cosyvoice-v3.5-flash` 不支持系统音色，必须使用为该模型创建的复刻或设计音色 ID
- 免费额度只在华北 2（北京）发放，有效期 90 天；用完后默认转按量付费。须开启「免费额度用完即停」才会在耗尽时返回 403，且不扣费
- DashScope API Key 不能查询剩余免费额度。剩余量以百炼控制台为准

### 火山引擎豆包 seed-tts-2.0

- 文档沿用 `docs/architecture/P-03_VOICEOVER_PLAN.md`，并对照 [单向流式 HTTP](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh)、[计费概述](https://docs.volcengine.com/docs/doubao-voice/billing-overview?lang=zh)、[新版控制台快速入门](https://docs.volcengine.com/docs/doubao-voice/quick-start-new-console?lang=zh)、[2.0 音色列表](https://docs.volcengine.com/docs/doubao-voice/tone-list-3?lang=zh)、[3.0 音色列表](https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1?lang=zh)、[3.0 概述](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-intro?lang=zh)、[ResourcePacksStatus](https://docs.volcengine.com/docs/doubao-voice/resource-packs-status-effect-package-status-information?lang=zh)
- 试听当前适配层：`POST https://openspeech.bytedance.com/api/v3/tts/unidirectional`，请求头 `X-Api-Key` 与 `X-Api-Resource-Id: seed-tts-2.0`。官方说明该资源只支持豆包语音合成模型 2.0 音色
- 试听可额外发送 `audio_params.speech_rate`，范围 `[-50, 100]`，`0` 为默认语速
- 用户认可的默认音色是「小天 3.0」。2026-12-31 官方 3.0 音色列表给出的 `voice_type` 为 `multi_male_taocheng_v3_uranus_bigtts`。同名 2.0 音色是「小天 2.0」，`voice_type` 为 `zh_male_taocheng_uranus_bigtts`。不得把 3.0 ID 发到 2.0 接口，也不得用 2.0 ID 冒充 3.0
- 3.0 接口是 `POST https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming`，模型 `doubao-seed-tts-3.0`。用户本批要求使用语音合成 2.0，因此不切换到 3.0 接口
- 试用额度 20000 字符、半年。新版控制台写明：免费余量使用完毕后自动按后付费计费；预付费资源包超出后也会计入后付费。控制台显示的 20000 字额度不能当作不会后付费的证据。没有可确认的用完即停开关时，停止真实合成
- 剩余试用字数可通过 OpenAPI `ResourcePacksStatus` 查询。官方示例 `ResourceIDs` 为 `volc.service_type.10029`，该接口使用账号 Access Key 签名，不能只用语音 `X-Api-Key`。额度查询本身不合成音频，也不能解除后付费闸门

### ElevenLabs Eleven v3 / v4

- 文档：[Create speech](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)、[Get user subscription](https://elevenlabs.io/docs/api-reference/user/subscription/get)、[Models](https://elevenlabs.io/docs/overview/models/)、[API pricing](https://elevenlabs.io/pricing/api)
- `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128`
- 请求头 `xi-api-key`
- 请求体 `text`、`model_id`（`eleven_v4` 或 `eleven_v3`）、`language_code=zh`
- `GET /v1/user/subscription` 返回 `tier`、`character_count`、`character_limit`、`max_credit_limit_extension`
- Free：v3/v4 约 10000 字符/月，仅非商业；Voice Library 音色不能走 Free API。默认音色目录在 2026-12-31 到期，试听前须从账号可用音色中选择，不写死已下线 ID
- Free 试听须保留归属说明

## 3. 配置

密钥只放本机配置，不进仓库、日志和接口响应。

- `TTS_ALIYUN_API_KEY`
- `TTS_ALIYUN_WORKSPACE_ID`
- `TTS_ALIYUN_VOICE`
- `TTS_VOLCENGINE_API_KEY`（可空；空则回退已配置的成片 `TTS_API_KEY`，且仅当 `TTS_PROVIDER=volcengine`）
- `TTS_VOLCENGINE_ACCESS_KEY`
- `TTS_VOLCENGINE_SECRET_KEY`
- `TTS_VOLCENGINE_VOICE`（可空；空则使用官方确认的小天 3.0 ID `multi_male_taocheng_v3_uranus_bigtts`）
- `TTS_ELEVENLABS_API_KEY`
- `TTS_ELEVENLABS_VOICE`
- `TTS_ELEVENLABS_MODEL`：默认 `eleven_v4`

占位符视为未配置。

## 4. 费用闸门

调用合成前必须同时满足：

1. 该供应商账户配置完整
2. 能用官方接口确认仍有足够免费额度覆盖本次字符数
3. 能确认超额后不会自动后付费
4. 本次调用不购买、不充值、不升级

任一条件无法确认，跳过该供应商，记录原因，不发起合成。禁止用 Mock、静音、macOS `say` 或其他供应商音频冒充未试听结果。

具体判定：

- 阿里云：API Key 无法查询剩余免费额度，也无法确认「用完即停」已开启。本批跳过合成。
- 火山引擎：官方文档写明免费余量用尽后自动后付费，且没有可确认的用完即停开关。即使控制台显示 20000 字额度，或 `ResourcePacksStatus` 返回剩余字数，也跳过合成。默认音色小天 3.0 还不能发到 `seed-tts-2.0`。
- ElevenLabs：订阅查询失败、`tier` 不是 `free`、剩余字符不足、或 `max_credit_limit_extension` 不是 `0`（仍可能超额），跳过合成。
- 额度查询本身不合成音频。查询失败视为无法确认。

## 5. 试听文本与文件

P-01 八段旁白按镜头顺序拼接，三家使用同一文本。试听文件写入 `storage/auditions/`，不写入 `storage/audio/`，不改 P-01 成片。清单 JSON 记录供应商、模型、音色、语速、生成时间、耗时、费用、跳过原因和文件信息。音频不进 Git。

## 6. 导演选音

按内容类型给出建议，允许人工覆盖供应商、音色和语速：

| 类型 | 要求 | 默认建议 |
| --- | --- | --- |
| documentary | 沉稳、自然、叙事感 | 火山默认小天 3.0 `multi_male_taocheng_v3_uranus_bigtts`，语速 0.95 |
| tech | 清晰、理性、有力量 | 火山默认小天 3.0，语速 1.0 |
| knowledge | 亲切、清楚、可信赖 | 火山默认小天 3.0，语速 1.0 |
| story | 情绪起伏和感染力 | 火山默认小天 3.0，语速 0.98 |
| entertainment | 活泼、有节奏 | 火山默认小天 3.0，语速 1.08 |

阿里云使用本机配置的 3.5 Flash 自定义音色。ElevenLabs 使用本机配置或账号内可用男声。未配置时仍给出建议，但不合成。

P-01 验收旁白默认按 `knowledge` 选音。

## 7. 质量评价

对已生成的真实试听记录客观项：合成耗时、音频时长、文件大小、实际费用。中文发音、自然程度、停顿韵律、情绪、长文本稳定性由试听页人工打分，未试听的供应商标记未评分。不把未试听写成已评价。

## 8. 接口与页面

- `GET /api/v1/voice-auditions/status`
- `GET /api/v1/voice-auditions/catalog`
- `POST /api/v1/voice-auditions`
- `GET /api/v1/voice-auditions/latest`
- `GET /api/v1/voice-auditions/{session_id}/clips/{provider}`
- `POST /api/v1/voice-auditions/{session_id}/scores`

页面入口 `/voice-auditions`。页面支持播放、切换供应商，并用同一段中文旁白并排对比。页面明确展示供应商、模型、音色和生成状态。只有 `real_provider_audio` 为真的结果标记为真实音频并提供播放器；未确认免费额度或未生成的供应商标记为未试听。响应不含密钥和供应商基址。

## 9. 不做

- 不修改 Alembic 链和正式库
- 不改现有镜头配音任务状态机
- 不把试听成功写成成片配音验收
- 不自动合并本 PR
- 不调用付费合成
