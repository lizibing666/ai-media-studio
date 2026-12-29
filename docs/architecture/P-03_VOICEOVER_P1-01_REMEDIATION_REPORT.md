# P-03 配音批次 P1-01 整改报告

日期：2026-12-23。PR [#5](https://github.com/lizibing666/ai-media-studio/pull/5)。分支 `cursor/p03-voiceover-audio`。审查基线 `4e027726cf55f6fbd65f731068a24e6708c46320`。

本报告只覆盖 DeepSeek Codex 最终独立审查发现的唯一 P1 阻断问题 P1-01。未处理其他 P2/P3，未改 VideoTask 状态机，未新增数据库迁移，未调用真实 TTS，未连接或迁移 Mac 本地正式数据库。

## 1. 修复原因

`voice_generation_tasks.narration` 已保存提交给供应商的旁白快照，但成功音频复用只按镜头、任务状态和素材是否可用判断：

1. `_latest_ready_audio_task()` 不比较任务旁白与当前镜头旁白。
2. 修改镜头旁白后，生产任务配音列表仍把旧旁白的 succeeded 音频显示为当前成功配音。
3. 批量接口在 `confirm_regenerate=true` 时，仍因已成功任务被无条件跳过，不能为新旁白真正重新生成。

任务表已有旁白快照，因此不需要新迁移。

## 2. 修复方案

- 复用成功音频时，任务旁白必须与当前镜头旁白一致。
- 旁白未变化时，继续复用有效成功音频，不重复调用供应商。
- 旁白变化后，旧音频不再视为当前旁白的成功配音；列表和批量结果返回当前旁白的缺失状态。
- 旁白变化后，未确认的单任务请求返回 `409 voice_generation_confirm_required`；未确认的批量请求保持现有确认规则，跳过生成且不调用供应商。
- `confirm_regenerate=true` 时创建新任务，保存当前旁白，成功后关联到当前镜头和生产任务。
- 旧任务、旧素材和历史记录保留，不删除用户资产。
- 列表仍按 `production_job_id` 隔离；新任务仅在旁白仍一致时复用其他任务留下的成功音频。

未确认时不重新生成，避免产生供应商费用。

## 3. 修改文件及关键位置

| 文件 | 位置 | 说明 |
| --- | --- | --- |
| `apps/api/app/services/voice_generation.py` | `start_shot_voice` 约 230–241 行 | 只复用旁白一致的成功音频；旁白变化且未确认时要求确认 |
| 同上 | `generate_job_voiceovers` 约 493–530 行 | 仅当当前任务成功且旁白一致时跳过；确认后可为新旁白创建任务 |
| 同上 | `_present_shot_voice` 约 860–915 行 | 旁白不一致的成功任务不再显示为当前成功配音 |
| 同上 | `_task_matches_narration`、`_latest_succeeded_task`、`_latest_ready_audio_task` 约 949–981 行 | 成功音频查找增加旁白比对 |
| `apps/api/tests/test_voice_generation.py` | 约 1418–1678 行 | 新增 P1-01 回归测试 |
| `docs/architecture/P-03_VOICEOVER_PLAN.md` | 任务与幂等、接口 | 写明复用必须匹配当前旁白 |
| `docs/TECHNICAL_ARCHITECTURE.md` | 配音批次说明 | 同步复用条件 |
| `docs/DATABASE_DESIGN.md` | `voice_generation_tasks.narration` | 写明快照用于复用比对 |
| `docs/architecture/P-03_VOICEOVER_IMPLEMENTATION_REPORT.md` | 完成范围、测试 | 记录本轮整改 |

未改前端页面。生产页批量生成仍发送空对象，不带 `confirm_regenerate`。

## 4. 新增回归测试

1. `test_same_narration_reuses_ready_audio_without_second_provider_call`：相同旁白重复请求复用成功音频，供应商调用次数保持 1。
2. `test_changed_narration_is_not_listed_as_current_success`：修改旁白后列表不再把旧音频显示为当前成功结果；历史任务仍可按 ID 读取。
3. `test_changed_narration_batch_without_confirm_does_not_call_provider`：修改旁白后未确认，单任务 409，批量跳过且不新增任务、不调用供应商。
4. `test_changed_narration_confirm_regenerate_creates_new_audio`：`confirm_regenerate=true` 创建新任务并调用 mock TTS；列表返回新音频；旧任务和旧素材仍在。
5. `test_changed_narration_single_shot_confirm_matches_batch`：单任务接口与批量接口在未确认 / 确认后的行为一致。
6. `test_changed_narration_isolated_across_production_jobs`：旁白变化后，不同 `production_job_id` 仍隔离；旧任务不能生成，新任务确认后得到自己的新音频。

同时复跑此前四个历史 P1 相关测试：queued 续跑、无效音频可重合成、取消任务拒绝生成/重试、取消后新任务可重新配音且 `production_job_id` 隔离。

## 5. 实际测试命令和结果

工作目录与解释器：`apps/api/.venv/bin/pytest`，Python 3.12.16。数据库为测试夹具启动的一次性 PostgreSQL 16.16，未连接本机正式库。TTS 只用本地桩。

P1-01 专项：

```bash
cd apps/api
.venv/bin/pytest tests/test_voice_generation.py::test_same_narration_reuses_ready_audio_without_second_provider_call tests/test_voice_generation.py::test_changed_narration_is_not_listed_as_current_success tests/test_voice_generation.py::test_changed_narration_batch_without_confirm_does_not_call_provider tests/test_voice_generation.py::test_changed_narration_confirm_regenerate_creates_new_audio tests/test_voice_generation.py::test_changed_narration_single_shot_confirm_matches_batch tests/test_voice_generation.py::test_changed_narration_isolated_across_production_jobs -v
```

结果：6 passed。

配音相关后端：

```bash
cd apps/api
.venv/bin/pytest tests/test_voice_adapter.py tests/test_voice_generation.py tests/test_video_production.py tests/test_b2_scope.py tests/test_models.py -q
```

结果：65 passed。其中 `test_voice_generation.py` 38 项，`test_voice_adapter.py` 5 项。

前端：

```bash
cd apps/web
npm test -- src/productions.test.ts
npm test
npx vue-tsc -b
npx vite build
```

结果：生产页 8 passed；前端全量 111 passed；`vue-tsc -b` 通过；`vite build` 通过。

本轮没有重跑会连接本机正式库的后端全量 `pytest`。

## 6. 剩余 P2/P3

此前审查留下、本轮未处理：

- P2：幂等键未绑定 `shot_id`；流式响应仍不要求结束包；GET 可能回收过期 running 任务；start/retry 锁顺序仍不一致。
- P3：MP3 检测较宽松；批量生成仍会自动重试非结果不明的失败任务；迁移 downgrade 仍会清掉音频 MIME。

本轮确认仍在、但不属于本次 P1-01 范围：

- 生产页“生成配音”仍不发送 `confirm_regenerate`。旁白变更后，页面未确认请求不会产生费用，但页面本身还不能完成确认重配。
- `GET /api/v1/shots/{shot_id}/voice-generations` 仍返回该镜头最近一条历史任务，包括旁白变更前的成功记录。生产任务列表已按当前旁白判断是否成功。
- 同一旁白下，批量接口即使收到 `confirm_regenerate=true` 仍跳过已成功镜头。这是修复前批量接口的既有行为；本次只保证旁白变化后确认重配能够真正执行。
- 旁白变化后，若当前任务仍是失败状态，批量接口仍按既有失败重试路径处理该旧任务快照。

## 7. Git SHA

- 修复前 HEAD：`e2bbb6960c4200ef6d041c4a6b4d2e5b3e1e6926`
- 代码修复提交：`ff4de184682a11a644130628e3fa3ee7ab304a1c`
- 修复后 HEAD：以分支 `cursor/p03-voiceover-audio` 推送后的最新提交为准
- 审查基线：`4e027726cf55f6fbd65f731068a24e6708c46320`

PR #5 保持 OPEN，等待独立复审。本报告不宣布审查通过，也不合并。

## 8. ZIP 审查包

- 路径：仓库根目录 `ai-media-studio-P-03-P1-01-review.zip`
- ZIP SHA-256：打包完成后以仓库根目录该文件实测值为准。审查包在写入实测 SHA-256 之前完成打包，因此包内报告可能仍保留“打包后填写”。
