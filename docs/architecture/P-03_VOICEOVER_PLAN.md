# P-03 第二批实施计划：配音与音频落盘

日期：2026-12-23。分支 `cursor/p03-voiceover-audio`。基线 `4e027726cf55f6fbd65f731068a24e6708c46320`。

本批只做：生产任务镜头旁白 → 独立语音适配层 → 校验落盘 → 音频素材入库 → 页面试听。不生成字幕，不调用 FFmpeg，不调用真实付费 API，不用静音文件冒充配音。

## 1. 官方接口核实

2026-12-23 对照火山引擎豆包语音公开文档，不猜测字段：

- 文档：[单向流式语音合成(HTTP)](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh)、[HTTP Chunked/SSE单向流式-V3](https://docs.volcengine.com/docs/doubao-voice/http-chunked-sse-unidirectional-streaming-v3?lang=zh)
- 方法：`POST https://openspeech.bytedance.com/api/v3/tts/unidirectional`
- 鉴权：请求头 `X-Api-Key`
- 资源：请求头 `X-Api-Resource-Id`，本批使用 `seed-tts-2.0`
- 请求：`X-Api-Request-Id` 使用随机 UUID
- 本批发送字段：`req_params.text`、`req_params.speaker`、`req_params.audio_params.format=mp3`、`req_params.audio_params.sample_rate=24000`
- 官方示例音色：`zh_female_vv_uranus_bigtts`。真实音色由产品负责人在本机 `.env` 填写
- 响应是 HTTP Chunked JSON。`code=0` 且 `data` 为 Base64 音频分片；结束包 `code=20000000`。适配层拼接全部分片后再校验
- 本批不开启 `enable_subtitle`。字幕留给下一批

`TTS_API_BASE_URL` 填 `https://openspeech.bytedance.com`。适配层拼接 `/api/v3/tts/unidirectional`。

## 2. 复用

- 语音配置独立使用 `TTS_*`，不复用文本 `AI_*` 或图片 `IMAGE_*`
- 路径约束、大小上限和落盘复用现有存储校验
- 素材读取继续走 `GET /api/v1/assets/{asset_id}/file`
- 生产任务继续使用 `video_production_jobs`。`ready` 仍只表示镜头图片已通过
- HTTP 只用标准库，不引入供应商 SDK

## 3. 任务与幂等

新表 `voice_generation_tasks`。状态只有 `queued`、`running`、`succeeded`、`failed`。

- 每个任务对应一个镜头旁白，生成 1 条音频
- 同一镜头同时只允许一条 `queued` 或 `running`
- 本批没有后台工人。HTTP 请求就是执行器。任务已落库为 `queued` 但尚未进入 `running` 时，再次 start 或 retry 必须重新拉起该任务，不能永久停在排队
- 未过期的 `running` 任务只复用，不并发二次调用供应商。过期 `running` 按 hold 内容判定为可保存、无效或结果不明
- 重复点击返回已有活动任务或已成功任务，不二次调用供应商
- 复用成功音频时，任务保存的旁白必须与当前镜头旁白一致
- 镜头旁白变更后，旧旁白音频不再视为当前旁白的成功配音；历史任务和素材保留
- 已成功且音频素材仍在时，再次生成必须 `confirm_regenerate=true`。旁白变更后未确认不得重新调用供应商
- 供应商结果在落盘完成前暂存在 `storage/`。只有校验通过的 hold 才允许只保存重试，不再次合成
- `voice_file_invalid` 或 hold 校验失败时删除坏 hold。再次 start 或 retry 可以重新合成，不得把坏音频当成可复用的成功响应
- 超时或进程中断且结果不明时，标记 `voice_provider_result_unknown`，未确认不得再次调用供应商
- 供应商已返回音频但 hold 未能保存时，按结果不明处理，未确认不得再次调用供应商
- 同一任务最多 3 次人工重试。没有自动重试
- 成功后创建 `kind=audio`、`origin=generate` 的素材，写入镜头键。不自动提交审核
- 未配置时返回 503，不写静音文件，不写空音频

## 4. 接口

- `GET /api/v1/ai/voice-status`
- `POST /api/v1/shots/{shot_id}/voice-generations`
- `GET /api/v1/shots/{shot_id}/voice-generations`
- `GET /api/v1/voice-generations/{task_id}`
- `POST /api/v1/voice-generations/{task_id}/retry`
- `GET /api/v1/video-productions/{job_id}/voiceovers`
- `POST /api/v1/video-productions/{job_id}/voiceovers`

生产任务配音要求任务未取消。按镜头顺序为尚未成功的旁白创建任务。镜头 start、镜头 retry 和执行入口都检查取消状态；任务绑定了 `production_job_id` 时以该任务为准，未绑定且该拆镜头下的生产任务已全部取消时同样拒绝。取消后新建的生产任务只查找和创建绑定到新任务的配音记录，不重试或复用旧任务留下的失败、排队记录。旧任务若仍排队，新任务生成前将其标为失败且不调用供应商，以便新任务创建自己的配音任务。同一镜头已有可用成功音频，且该音频对应的旁白仍与当前镜头一致时，新任务复用该音频。旁白已变更时，旧音频不得显示为当前成功配音；未确认不重新生成，确认后才为新旁白创建任务。响应不含密钥、基址和供应商原始音频。

## 5. 失败处理

- 未配置：503 `voice_not_configured`
- 供应商明确失败：任务 `failed`，`voice_provider_error`
- 超时或中断且结果不明：任务 `failed`，`voice_provider_result_unknown`
- 响应或文件无效：任务 `failed`，`voice_response_invalid` 或 `voice_file_invalid`。坏 hold 删除后可以重新合成
- 结果不明时未确认重试：409 `voice_generation_retry_blocked`
- 已成功后未确认再次生成：409 `voice_generation_confirm_required`
- 已取消的生产任务：409 `video_production_cancelled`。取消后页面禁用生成和重试，后端仍独立拒绝，不再调用供应商
- 取消后新建生产任务：新任务可以重新配音。页面只展示当前生产任务的配音状态，不把旧任务的取消错误带到新任务

## 6. 迁移

修订 `b9d2e4a71c08`，基于 `f3a81c6d2e90`。可 downgrade。不重建数据库，不清理验收数据。

- 新建 `voice_generation_tasks`
- `assets.mime_type` 增加 `audio/mpeg`、`audio/wav`

## 7. 页面

`/productions` 增加配音状态、生成、失败提示、安全重试和试听。素材页可播放已入库音频。页面继续写明：配音完成不等于成片成功。系统设置页只读展示 `GET /api/v1/ai/voice-status`，不提供密钥填写。

## 8. 本机免费配音

产品负责人本机若不能或不愿调用付费语音 API，可启用系统语音：

- `TTS_PROVIDER=macos-say`
- `TTS_SPEAKER=Tingting`（或本机 `say -v '?'` 列出的其他音色）
- `TTS_MODEL=say`
- 不需要 `TTS_API_KEY` 和 `TTS_API_BASE_URL`

适配层调用 `/usr/bin/say` 生成 AIFF，再用本机 FFmpeg 转成 MP3 后走既有校验和落盘。该路径产生真实人声，不是测试桩正弦波。它只在本机存在 `say` 和 `ffmpeg` 时视为已配置。Linux CI 继续使用 `local-stub`。系统语音观感需要所有者试听确认，不能写成云端 TTS 验收通过。

## 9. 不做

- 本阶段不擅自调用真实付费语音 API
- 不用静音、提示音、空文件或测试桩冒充真实配音
- 不生成字幕，不调用 FFmpeg 成片合成，不发布
- 不引入 Redis、Celery、供应商 SDK、Ollama 或本地大模型
- 不改 VideoTask 状态机，不改 OI-05 租约
- 不把生产任务 `ready` 改成配音完成或成片成功
