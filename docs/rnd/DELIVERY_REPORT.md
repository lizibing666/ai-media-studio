# 研发体系交付报告

修订：2026-12-29。这是第四轮整改的开发自检记录。它不是最终验收。

## 本轮整改

- `latest.json` 必须包含 run id、逐项结果和每份日志的 SHA256。闸门、交付报告和审查打包都要求日志存在且哈希一致。`simulated` 必须是布尔 `false`。
- 删除 `RND_CHECKS_INJECT`。端到端测试实际运行 `run-checks.sh --rnd`。本地文件无法抵抗恶意伪造，这是流程约束。
- `max_tasks_per_day` 保持为 1，计入指纹。结清已合并任务发生在上限检查之前。达到上限时下一项保留到次日。
- `status.sh` 先读共享状态；仓库台账标明为镜像。共享状态不可读时报错。
- `record` / `import` 失败时不留下本地结论。`prepare-pr` 校验共享审查结论和开关。
- 审查者使用 `record-review.sh export --no-push`。
- LOOP 第 4 步在 `main` 已包含研发脚本后成立（PR #8 已合入）。
- `init-paused` 可在远程分支不存在时创建 `paused` 的 `origin/rnd-state`。PR #9 合入后，已在真实 GitHub 执行 paused 初始化：状态提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，模式保持 `paused`，产品研发未启动。本交付报告仍是开发自检记录，不是独立审查。

## 全新 Cloud Agent 验证（2026-12-29）

这是开发侧在全新 Linux Cloud Agent 环境中的实际命令读回，不是独立审查，也不把 RND-VERIFY 标为已完成。完整命令、退出码和关键输出见 `docs/rnd/STATUS.md`。

- `origin/main`：`a940fe808a8841c124e83fbe1f57126ab0835c13`；`origin/rnd-state`：`44be8a3378cfc5bfea822ccdc35a4afa40896857`；`control.mode`：`paused`
- `rnd-state.sh show` / `bootstrap-from-git.sh` / `status.sh` 先展示共享状态；`TASK_LEDGER.md` 标明为镜像
- 设置 `RND_AGENT_ID` 后，`dispatch.sh once` 与 `progress.sh boot` 退出码 3，`action: refuse`；调度前后 `active`、`tasks_started_today`、任务状态未被写成进行中
- `LIMITS.json` 未改：`extra_budget_usd: 0`，`deepseek_real_calls: false`；`usage.calls` 仍为 0；`invoke-ai-review.sh validate` 因默认关闭退出 2，未执行 `run`
- 读取失败探针：改坏 origin URL 后 `status.sh` / `dispatch.sh once` / `next-task.sh` 退出码 2，拒绝把失败当成空状态
- 分支不可用探针：本地空 remote 上 `dispatch` / `boot` / `next-task` 因默认 paused 拒绝派工；探针后已恢复 origin，GitHub `rnd-state` SHA 未变
- 总控 Automation：**不可以**安全启用。仍需所有者确认恢复研发与 Automations 页面开关

## PR #11 审查与合并闸门（2026-12-29）

这是开发侧对 PR #11 的台账回写，不是把 RND-VERIFY 标为已完成。审查结论来自独立审查者，开发侧未 import 到 `origin/rnd-state`。

- 被审提交：`5b267010ef755ab077aaedb7a7bed257526541ab`
- CI：`rnd` / `frontend` / `backend` 三项 SUCCESS
- 独立审查：**approved**。审查者 `bc-92914332-c8d5-5a7b-95f1-6bcc99ffe40d`。Cursor 独立审查，不是 DeepSeek Codex
- `scripts/rnd/pr-pipeline.sh merge-if-ready --task RND-VERIFY --pr 11`：退出码 2，`拒绝：CONTROL 为 paused，禁止合并。`
- 当时记录为 PR #11 未合并。其后 PR #11 已按所有者指示合入 `main`，合并提交 `0c3a5423f7a544f674578a04c18475cb5af8c40a`。这不是 paused 下的自动合并闸门通过
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 仍为 `paused`，共享 `review` 仍为 `null`
- 共享状态中 RND-VERIFY 仍为待审查

## 不需要 Resume 的云端基础设施（2026-12-29）

这是开发侧记录，不是独立审查，也不是把 RND-VERIFY 标为已完成。模拟不得写成真实验收通过。

- 独立审查默认路径改为 Cursor 独立审查、整改、复审。开发与审查分离，审查使用独立上下文。Codex 与 DeepSeek 审查调用暂停
- 修正 `AUTOMATION_COORDINATOR.md`：paused 时 `progress.sh boot` 退出码 3 并 refuse，以 LOOP 与实测为准
- 新增 `docs/rnd/RESUME_TEST_PLAN.md`。并入尚未合入 `main` 的 PR #12 方案，并补上任务范围、次数上限、停止条件和回滚。方案尚未执行，未 resume
- 总控 Automation 核对写入 `docs/rnd/AUTOMATIONS.md`。草稿未启用。本环境不能创建、启用或改写 Automation
- 本轮未改 `origin/rnd-state`，开关保持 paused
- 开发自测：`scripts/rnd/run-checks.sh --rnd` PASS（88 tests）；`--all` PASS（rnd 88、backend 543、vitest 111、typecheck、build）。`simulated: false`。不是独立审查，不是真实验收通过
- 开发自测和模拟都不是真实验收通过

## PR #13 独立审查回写（2026-12-29）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不是复审通过，也不把 RND-VERIFY 标为已完成。

- PR：https://github.com/lizibing666/ai-media-studio/pull/13 。未合并
- 被审 HEAD：`68be2ae86f6b8549baf2a0ce187f18db3dca4220`
- 指纹：`sha256:3286dc473de6f0c0c85d5c2e3ed490f9e3c6b7e58917ef36cceaa9bffcfb454c`
- 独立审查：**approved**。审查者 `bc-517aeb96-ab19-55fe-99fa-b1334d13b0c6`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- approved 不表示可以合并、resume 或启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 仍为 `paused`
- 共享状态中 RND-VERIFY 仍为待审查
- 与尚未合并的 PR #12 在 `docs/rnd/RESUME_TEST_PLAN.md`、`docs/rnd/STATUS.md`、`docs/rnd/DELIVERY_REPORT.md`、`docs/rnd/TASK_LEDGER.md` 上有后续合并冲突风险
- 开发自测和模拟都不是真实验收通过

## 已验证（开发自测）

- 研发脚本和 Hook 脚本的回归测试，包括远程 checkout 导出、开发侧导入和状态回写后闸门仍有效。
- 隔离库后端测试和前端检查，结果见下方自动生成的数据。
- 审查包过滤、密钥扫描和可执行位保留。
- 全新 Cloud Agent 环境中的 paused 读回、拒绝派发和 fail-closed 探针，见上一节。

## 仅配置，未在宿主中验证

- `.cursor/agents/`、`.cursor/skills/`、`.cursor/commands/` 的宿主加载。
- `.cursor/worktrees.json` 由 Agents Window 自动执行。
- macOS 环境下的运行。
- Hook 不保证在每个 Cloud Agent 会话中加载。

## 无人值守闭环基础设施（2026-12-30）

这是开发侧记录，不是独立审查，也不是把 RND-VERIFY 标为已完成。本 PR 包含 PR #13 内容，并作为 PR #12 / PR #13 冲突后的单一合入候选。未关闭 PR #12 或 PR #13。未改这两份 PR 的已有分支。

- 新增 `scripts/rnd/dispatch-plan.sh`：`paused` 时退出码 3 并 refuse；`running` 时只输出计划。不创建 Cloud Agent，不 resume，不写 `rnd-state`
- `pr-pipeline.sh create-or-update` 早已实现自动创建或更新 PR。上一版把“自动创建 PR”写成未实现，与代码不符，本轮按代码事实改正
- `docs/rnd/RESUME_TEST_PLAN.md` 写入基础设施测试任务 RND-LOOP-SMOKE。最多 1 个真实任务。LIMITS 不变，`extra_budget_usd=0`。方案尚未执行
- 该任务未写入 `origin/rnd-state`
- 本轮未 resume，未启用总控 Automation，未改 LIMITS
- 开发自测：`--rnd` PASS（95 tests）；`--all` PASS（rnd 95、backend 543、vitest 111、typecheck、build）。`simulated: false`。不是独立审查，不是真实验收通过
- paused 探针：dispatch / dispatch-plan / boot / next-task 退出码 3；`merge-if-ready --pr 13` 退出码 2。`origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`

## PR #14 独立审查回写（2026-12-30）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不是复审通过，也不把 RND-VERIFY 标为已完成。

- PR：https://github.com/lizibing666/ai-media-studio/pull/14 。未合并
- 被审 HEAD：`5fe5ebcbc897adbbcbb4c1abc02b537447510a83`
- 指纹：`sha256:b8defdcfeb510e272780be6dfdad68a417f90d84901df180c796c7e543d4a66f`
- 独立审查：**approved**。审查者 `bc-c1fbfa2b-e656-5720-8058-fef6f138c364`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- 该结论只是审查建议，不是验收通过。不能合并，不能 resume，不能启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 仍为 `paused`
- 共享状态中 RND-VERIFY 仍为待审查
- 审查残留 P3 已记入 ISS-28 至 ISS-34。本轮不为 P3 改非豁免文件
- 开发自测和模拟都不是真实验收通过

## bootstrap fail-closed 独立审查回写（2026-12-30）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不把 RND-VERIFY 标为已完成。

- 被审 HEAD：`1b4ad3daf9720684ae219edd0225148cca64fa0a`
- 指纹：`sha256:bda2f6aaf756841989171800795458be2c70b4fd8dc8ee6156794cad2cf665b9`
- 独立审查：**approved**。审查者 `bc-c1fbfa2b-e656-5720-8058-fef6f138c364`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- 该结论只是审查建议，不是验收通过。不能合并，不能 resume，不能启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`。本轮未 import
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 仍为 `paused`
- 共享状态中 RND-VERIFY 仍为待审查
- `bootstrap-from-git.sh` 在 paused 时退出码 3，不再把 dispatch 写成下一步。ISS-30、ISS-31 已关闭
- 审查残留 P3 已记入 ISS-28、ISS-29、ISS-32 至 ISS-37。本轮不为 P3 改非豁免文件
- 开发自测和模拟都不是真实验收通过

## 未实现

- Codex 与 DeepSeek 审查及其自动通道（本阶段暂停调用）
- 受控 Resume 真实运行
- 总控 Automation 创建与启用
- 改写或关闭 Cursor Automations
- 由脚本真正创建 Cloud Agent
- 身份密码学证明、非 Shell 工具拦截
- 跨 checkout 的统一暂停
- 字幕、FFmpeg 成片和真实付费验收

<!-- rnd:auto:begin -->
## 自动生成的交付数据

- 生成时间：2026-12-30 15:45:02 Asia/Shanghai
- 性质：开发自检记录。
- 任务：P-03-SUB 字幕生成和字幕管理（待审查）
- 独立审查记录：RND-PAUSED-INSPECT，开发者 bc-e35d0142-d7c3-52dd-ba81-0b589e8e6910，审查者 bc-e64f5aa2-2306-504e-9c81-2caa663716de，结论 approved，指纹 `sha256:ab4c4bb29addfe6ec64bbd84974be76d223df6122e746614890fde10ff81e9cc`，回写时校验为无效（代码在审查后已改动，审查失效；当前 HEAD 必须等于被审提交，或处于只修改豁免文件的后代）。身份为自报。

### 检查结果

- 检查轮次：`20261230-154009-115011`（2026-12-30 15:44:14 Asia/Shanghai）
- 范围：`all`；结果：**PASS**
- 检查时 HEAD：`003a0bce1fd6ccd42efdb5ce9760f75c11c256f3`
- 检查时指纹：`sha256:52c9ed97fa06b672e0d242ada2bfa81fccf719d1d6146b33783a8689b215aaa5`
- rnd：PASS Ran 126 tests in 73.145s
- backend-prereq：PASS ffmpeg and ffprobe found
- backend：PASS 546 passed, 1 warning in 154.69s (0:02:34)
- vitest：PASS Tests  112 passed (112)
- typecheck：PASS
- build：PASS

### 未关闭问题

- ISS-02（P1，开放）：当前 Cloud Agent 不能创建或改写 Cursor Automations，只能读取已有自动化元数据。
- ISS-03（P1，开放）：Codex 与 DeepSeek 独立审查通道未接入，且本阶段暂停调用。
- ISS-04（P2，开放）：仓库原先没有 GitHub Actions。
- ISS-05（P2，开放）：`docs/architecture/PRODUCTION_LOOP_LEDGER.md` 仍写着配音分支未合并。
- ISS-07（P1，开放）：首轮独立审查所用的 Cloud Agent 会话中，仓库 beforeShellExecution Hook 没有拦截命令。
- ISS-13（P3，开放）：CI 使用的 actions/checkout@v4、setup-python@v5、setup-node@v4 提示基于已弃用的 Node 20。
- ISS-17（P3，开放）：Hook 仍可被部分写法绕过。
- ISS-18（P3，开放）：Hook 会误拦提交说明或搜索中的环境文件名、$PASS 等普通变量、jq 的 .key、含 merge 字样的只读 gh api，以及组合命令中的供应商域名搜索。
- ISS-19（P3，开放）：密钥扫描漏掉小写无引号密码、裸 token、连字符键名以及以 $、<、{ 开头的值。
- ISS-20（P3，开放）：局部检查会覆盖 latest.json，闸门要求一次 --all 全过；test_image_generation 的下载重试用例偶发失败，前端高负载时偶发超时。
- ISS-21（P3，开放）：CI 的 rnd 任务失败时不输出日志尾部，成功时各任务不显示通过数量。
- ISS-22（P3，开放）：开关文件只对当前 checkout 生效，没有跨 checkout 的统一暂停。
- ISS-23（P3，开放）：Hook 的分支跟踪状态在整条命令中共用，跨 worktree 或切换失败的组合命令可能误判当前分支。
- ISS-24（P3，开放）：main 的上游被改写后，部分只快进同步写法仍会放行；功能分支上的只快进合并接受任意目标。
- ISS-25（P3，开放）：worktree 同步 origin/main 后，所有权检查会把上游文件误报为越权修改。
- ISS-27（P2，开放）：`AUTOMATION_COORDINATOR.md` 曾写 paused 时可 `progress.sh boot`，与实测不符。总控 Automation 仍是草稿，未创建、未启用。
- ISS-28（P3，开放）：PR #14 与尚未合并的 PR #12 仍有后续合并冲突风险：`RESUME_TEST_PLAN.md`、`STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`。
- ISS-29（P3，开放）：`STATUS.md` 与 `DELIVERY_REPORT.md` 自动段仍是 2026-12-29 的旧自检摘要。
- ISS-32（P3，开放）：PR #14 CI 三项各有 1 条 annotation，对应既有 Node.js 20 弃用一类提示。
- ISS-33（P3，开放）：独立审查在 detached worktree 中导出时，结论文件 `branch` 字段为 `HEAD`。
- ISS-34（P3，开放）：本轮独立审查未收到审查 ZIP，改为直接检出已推送的被审 HEAD 并复算指纹。
<!-- rnd:auto:end -->
