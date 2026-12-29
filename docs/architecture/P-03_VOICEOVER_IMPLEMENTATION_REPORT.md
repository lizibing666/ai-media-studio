# P-03 第二批实施记录：配音与音频落盘

日期：2026-12-23。分支 `cursor/p03-voiceover-audio`。基线 `4e027726cf55f6fbd65f731068a24e6708c46320`。

本批实现镜头旁白到音频素材的最小配音链路。不生成字幕，不调用 FFmpeg，不调用真实付费 API。未配置时返回 503，不写静音文件。配音完成不等于成片成功。

## 完成范围

- 独立 `TTS_*` 配置和语音适配层，调用火山引擎 HTTP 单向流式接口的本地桩。
- 新表 `voice_generation_tasks`，按镜头保存旁白快照、重试次数和供应商调用次数。
- 成功后把 MP3 写入 `storage/audio/`，登记 `kind=audio`、`origin=generate` 的素材。
- 生产任务页 `/productions` 可生成、重试和试听配音。
- 素材页可播放已入库音频。
- 独立审查后的 P1 整改：落库 `queued` 的任务可由 start / retry 重新拉起；无效音频删除坏 hold 后可重新合成；已取消生产任务的生成和重试由后端拒绝，页面同步禁用。
- 第二轮审查后的 P1 整改：配音任务按 `production_job_id` 区分新旧生产任务。取消旧任务后，新任务可以为同一镜头重新配音；旧任务的 start / retry 仍返回 409，且不再调用供应商。
- 最终独立审查后的 P1 整改：复用成功音频时核对任务旁白与当前镜头旁白。旁白变更后旧音频不再显示为当前成功配音；未确认不重新调用供应商；`confirm_regenerate=true` 会为新旁白创建任务。历史任务和素材保留。

## 数据与迁移

迁移：`b9d2e4a71c08`，修订自 `f3a81c6d2e90`。降级删除配音任务表，并把音频 MIME 约束恢复为仅图片。本云环境只在一次性测试库执行了升级和回滚，没有操作产品负责人本机工作室库。

## 接口

- `GET /api/v1/ai/voice-status`
- `POST /api/v1/shots/{shot_id}/voice-generations`
- `GET /api/v1/shots/{shot_id}/voice-generations`
- `GET /api/v1/voice-generations/{task_id}`
- `POST /api/v1/voice-generations/{task_id}/retry`
- `GET /api/v1/video-productions/{job_id}/voiceovers`
- `POST /api/v1/video-productions/{job_id}/voiceovers`

## 测试

- 后端全量：`pytest`，537 passed。本轮 P1-01 整改未重跑会连接本机正式库的全量后端测试。
- 本轮配音相关：`pytest tests/test_voice_adapter.py tests/test_voice_generation.py tests/test_video_production.py tests/test_b2_scope.py tests/test_models.py`，65 passed。
- 前端全量：`vitest`，111 passed。
- 类型检查：`vue-tsc -b` 通过。
- 生产构建：`vite build` 通过。
- 迁移在一次性测试库完成 upgrade / downgrade / upgrade。本轮无新迁移。

测试使用本地语音桩和本地生成的 MP3，没有调用真实付费 API，也没有生成视频文件。

## 未完成与风险

- 真实付费出图和真实付费配音仍待产品负责人在本机配置密钥后单独验收。本地桩成功不代表真实云端配音成功。
- 字幕、FFmpeg 成片、成片审核和发布仍未实现。
- 本批没有把配音完成写成成片成功。
- 图片生成仍只检查项目归档，没有在调用图片供应商前拦截归档选题。本次按范围只修配音，不改图片生成。
