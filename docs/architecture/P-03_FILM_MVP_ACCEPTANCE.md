# P-03 成片 MVP 产品验收准备

日期：2026-12-30。时区：Asia/Shanghai。本文是开发侧零付费验收准备记录，不是独立审查，也不是项目所有者产品验收。本地测试桩成功不等于真实云端出图或配音成功。任务 `ready`、配音完成和本地质量检查通过都不等于成片成功或产品验收。

## 范围

验证现有代码在测试素材和 Mock 供应商下，能否走通：

主题/选题 → 已通过脚本 → 拆镜头 → 上传并审核镜头图片 → Mock 配音 → 旁白字幕 → FFmpeg 合成 → 质量检查 → MP4 导出。

本轮不调用真实付费 API，不操作正式工作室库，不合并 PR #19。

PR #19 已审查 HEAD 为 `696214fdb3d46662c065fda31114eeba459f2b64`，指纹 `sha256:c1394118033d54ac49c8d2a22fea5ff5c9ff57529595646e86abea04ab96dfc1`。验收准备发现实际缺陷：镜头配音短于镜头时长时，FFmpeg `-shortest` 会把画面截成配音长度，字幕仍按镜头时长计时。已改为按 `max(镜头时长, 配音时长)` 补齐音轨并输出完整镜头。该修复改变了代码树，需要重新测试和独立审查。

## 复现

```bash
scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- \
  env FILM_ACCEPTANCE_DIR=/tmp/p03-film-acceptance \
  .venv/bin/python -m pytest -q tests/test_film_acceptance.py tests/test_film_production.py
```

测试成片和证据只写到 `FILM_ACCEPTANCE_DIR` 或 pytest 临时目录，不进入 Git。`storage/` 中的媒体文件也不提交。

## 已用零付费链路验证的能力

| 能力 | 结果 | 证据 |
| --- | --- | --- |
| 从主题/选题创建项目和选题 | 通过接口创建 | `test_topic_to_export_zero_paid_acceptance` |
| 脚本保存、提交、审核通过 | 通过 | 同上，复用 `_accept_script` |
| 拆镜头 | Mock 聊天供应商返回 2 个镜头 | 同上 |
| 镜头图片 | 上传测试 PNG 并审核通过，不是真实出图 | 同上 |
| 旁白配音 | Mock TTS 返回测试 MP3，不是真实配音 | 同上 |
| 字幕 | 旁白写入 SRT，两条 cue | 同上 |
| FFmpeg 合成 | 本机 FFmpeg 拼接并导出 MP4 | 同上 |
| 音画同步 | 视频流与音频流时长差不超过 0.25 秒 | `_assert_playable_synced_film` |
| MP4 完整性 | ffprobe 可读、含音视频流、ffmpeg 可完整解码 | 同上 |
| 成片可播放 | 导出文件可下载，测试中写出 `acceptance-film.mp4` | `FILM_ACCEPTANCE_DIR` |
| 缺素材失败 | 未齐图片或配音时 assemble 返回 422 | `test_incomplete_materials_fail_before_export` |
| 取消 | 取消后不能 assemble | `test_cancelled_topic_job_cannot_export`；既有 `test_cancelled_job_cannot_assemble` |
| 配音失败与重试 | Mock 500 后不能成片，retry 成功后可导出 | `test_voice_failure_retry_then_export` |
| 合成失败与重试 | 损坏音频导致 compose 500，恢复文件后可重新导出 | `test_corrupt_audio_compose_fails_then_retry_succeeds` |
| 单镜头既有成片测试 | 字幕、烧录画面、下载、幂等合成 | `tests/test_film_production.py` |

当前环境合成走烧录字幕。导出 MP4 通常只有 audio+video 流，旁白出现在画面底部。若烧录失败，代码会回退 `mov_text` 字幕轨。

本轮实测样片：两镜头测试成片时长约 2.043 秒，视频流 2.040 秒，音频流 2.043 秒；SRT 为 `00:00:00,000 --> 00:00:01,000` 与 `00:00:01,000 --> 00:00:02,000`。0.2 秒抽帧可见「雾还没有散。」。长配音样片约 3.000 秒。Mock 音轨是正弦波，不是人声。样片画面是纯色测试图。PR #20 当前核对 HEAD `139ca32ea1807ef45c975f0bc828d4640304ea3d` 的 CI 三项 SUCCESS。

## 仍需真实供应商或人工确认

| 事项 | 原因 |
| --- | --- |
| 真实 AI 出图 | `P-02-PAID-IMAGE` 未授权。本轮只用上传测试图。 |
| 真实 TTS 配音 | `P-03-PAID-TTS` 未授权。本轮只用 Mock 正弦波 MP3。 |
| `/productions` 页面人工点选、预览、下载 | 云端隔离测试不能代替所有者在本机页面验收。 |
| 成片观感、字幕可读性、口播是否可接受 | 需要所有者观看测试成片后确认。Mock 音轨是正弦波，不是人声。 |
| 正式库迁移 `c4a8e21d90b3` | 未在产品负责人本机工作室库执行。 |
| 合并 PR #19 | 产品验收未通过，不得合并。 |
| 成片审核、发布、n8n | 仍未实现，且待授权。 |

## 产品所有者需要确认的事项

1. 是否接受：零付费链路已用测试图和 Mock 配音走通到可播放 MP4。
2. 是否观看并确认测试成片的画面、字幕和时长。Mock 音轨不能当作真实旁白验收。
3. 是否在本机打开 `/productions`，完成一次页面合成、预览和下载。
4. 是否授权并在本机填写出图和配音供应商配置后，再做真实出图和真实配音验收。
5. 是否在本机工作室库执行迁移 `c4a8e21d90b3`。Agent 不操作正式库。
6. 产品验收通过前，是否继续保持 PR #19 与 PR #20 不合并。
7. 是否安排 PR #20 的独立审查。PR #19 原审查不覆盖这次代码树变更。

统一验收清单见 `docs/architecture/P-03_VIDEO_MVP_ACCEPTANCE_CHECKLIST.md`。

## 明确不成立的结论

- 不把 Mock 出图或 Mock 配音写成真实供应商成功。
- 不把本地 QC `passed` 写成产品验收通过。
- 不把本文件写成独立审查结论。
