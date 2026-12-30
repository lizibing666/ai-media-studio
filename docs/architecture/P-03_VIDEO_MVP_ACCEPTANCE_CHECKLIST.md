# P-03 视频 MVP 统一验收清单

日期：2026-12-30。时区：Asia/Shanghai。本文汇总 P-03-SUB 与 P-03-FFMPEG 的验收标准和现有证据。开发自测、本地 QC、Mock 成片和独立审查都不是产品验收。任务 `ready`、配音完成也不等于成片成功。

## 验收标准

来源：`docs/architecture/P-03_FILM_MVP_PLAN.md`、`docs/architecture/PRODUCTION_LOOP_LEDGER.md`。

1. 已通过镜头图片且每个镜头有当前旁白配音后，可按旁白生成 SRT。
2. 字幕按 `max(镜头时长, 配音时长)` 计时。
3. 按画面描述选择 `documentary_motion`、`tech_3d` 或 `character_2d3d`。
4. 本机 FFmpeg 合成 MP4，优先烧录字幕，失败则回退字幕轨。
5. ffprobe 质量检查覆盖视频流、音频流、时长和字幕文件。
6. 缺素材拒绝合成；取消后不能生成字幕或合成。
7. 页面 `/productions` 可生成字幕并合成成片，可预览成片。
8. 不调用真实付费出图或配音 API。
9. 本地成片成功不等于产品验收。

## 已通过的功能和测试

| 项 | 证据 |
| --- | --- |
| 单镜头字幕、合成、下载、幂等 assemble | `apps/api/tests/test_film_production.py` |
| 缺素材拒绝合成 | 同上 |
| 取消后 subtitles / compose / assemble 返回 409 | 同上；`test_film_acceptance.py` |
| 烧录字幕像素或字幕轨 | `test_film_production.py` |
| 主题到导出零付费链路，两镜头 | `test_topic_to_export_zero_paid_acceptance` |
| 音画同步、MP4 完整解码 | `_assert_playable_synced_film` |
| 配音失败后重试再导出 | `test_voice_failure_retry_then_export` |
| 损坏音频导致合成失败，恢复后重试 | `test_corrupt_audio_compose_fails_then_retry_succeeds` |
| 配音短于镜头时保留镜头时长 | PR #20 修复 `-shortest` 截断后的样片约 2.043 秒 |
| 页面合成按钮、预览、文案边界 | `apps/web/src/productions.test.ts` |
| 取消后页面不能合成成片 | 同上 |
| 三种视觉风格关键词选择 | `test_visual_style_follows_shot_keywords` |
| 配音长于镜头时成片跟配音时长 | `test_voice_longer_than_shot_sets_film_duration` |
| PR #19 CI | HEAD `696214fdb3d46662c065fda31114eeba459f2b64`，`rnd` / `backend` / `frontend` SUCCESS |
| PR #19 独立审查 | 复审 approved，审查者 `bc-ec72d30f-0153-5907-943b-e0bb01b44b2d`，指纹 `sha256:c1394118033d54ac49c8d2a22fea5ff5c9ff57529595646e86abea04ab96dfc1` |
| PR #20 CI | HEAD `082cb83bfa640dbaf4bea126f9ae9bec38ec904f`，三项 SUCCESS |

可播放样片不进入 Git。云端证据见项目 Store `media/p03-acceptance-film.mp4`。

## 尚未验证的功能

| 项 | 原因 |
| --- | --- |
| 真实 AI 出图进入成片 | 只用上传测试 PNG |
| 真实 TTS 人声进入成片 | Mock 音轨是正弦波 |
| 本机 `/productions` 人工点击、预览、下载 | 云端页面单测不能代替所有者操作 |
| 正式库迁移 `c4a8e21d90b3` | Agent 不操作产品负责人本机工作室库 |
| 成片人工审核、发布、n8n | 尚未实现 |
| PR #20 独立审查 | 代码树相对 PR #19 已变化，原审查不覆盖 |

## 必须由产品所有者确认

1. 是否接受零付费链路已用测试图和 Mock 配音导出可播放 MP4。
2. 是否观看样片，确认画面、字幕和时长。不能把正弦波当成真实旁白。
3. 是否在本机打开 `/productions`，完成一次页面合成和预览。
4. 是否在本机工作室库执行迁移 `c4a8e21d90b3`。
5. 产品验收通过前，是否继续保持 PR #19 与 PR #20 不合并。
6. 是否安排 PR #20 的独立审查。开发者不能自行宣布审查通过。

## 需要额外授权的项目

| 编号 | 事项 | 当前状态 |
| --- | --- | --- |
| P-02-PAID-IMAGE | 真实出图验收 | 待授权。等待本机填写 `IMAGE_*` |
| P-03-PAID-TTS | 真实配音验收 | 待授权。等待本机填写 `TTS_*` |
| P-03-REVIEW | 成片审核 | 待授权 |
| P-03-PUBLISH | 发布 | 待授权。禁止擅自公开发布 |
| N8N-01 | n8n 编排 | 待授权 |

## PR #19 与 PR #20 的合并顺序

两者保持堆叠：PR #19 在下，基础分支 `main`；PR #20 在上，基础分支 `cursor/p03-film-mvp-defc`。

正确顺序：

1. 产品验收和所需审查通过前，两条都不合并。
2. 若分别合并：先合并 PR #19 到 `main`，再把 PR #20 的基础分支改到 `main` 或按堆叠规则合并 PR #20。
3. 若使用堆叠合并：只能从栈顶 PR #20 发起，并且必须同时满足 PR #19 与 PR #20 的审查、CI 和产品验收。
4. 不能先合并 PR #20，也不能改变堆叠顺序。
5. 不合并 PR #17、PR #12。

## 明确不成立的结论

- 不把 Mock 出图或 Mock 配音写成真实供应商成功。
- 不把本地 QC `passed` 写成产品验收通过。
- 不把本清单写成独立审查结论。
