# 研发状态

修订：2026-12-30。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`0c3a5423f7a544f674578a04c18475cb5af8c40a`（`origin/main`，合并 PR #11，2026-12-29）
- 未合并 PR **#12**：https://github.com/lizibing666/ai-media-studio/pull/12 ，分支 `cursor/paused-merge-ledger-87b9`，HEAD `12a2ff0f17f525daea3416ba75e9c9a8acac115f`。尚未合入 `main`
- 未合并 PR **#13**：https://github.com/lizibing666/ai-media-studio/pull/13 ，分支 `cursor/cursor-review-loop-87b9`。与 PR #12 在 `RESUME_TEST_PLAN.md`、`STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md` 上有后续合并冲突风险
- 当前开发分支 `cursor/unattended-loop-87b9` 从 PR #13 HEAD `e4e6af2274fae6d0e02f2a95a2c50bab1163cdfe` 分出，作为 PR #12 / PR #13 冲突后的单一合入候选。不关闭 PR #12 或 PR #13
- 历史 PR #7（`cursor/ai-rnd-system-6744`）：任务 **RND-01** 已完成
- PR **#8**（`cursor/rnd-system-verify-6744`）：已合入 `main`（云端闸门、`rnd-state` 共享状态、DeepSeek 桩等）
- PR **#9**（`cursor/rnd-state-paused-init-6744`）：已合入 `main`（`init-paused` 入口）
- PR **#10**（`cursor/rnd-state-paused-ledger-6744`）：已合入 `main`（paused 初始化台账）
- **真实 `origin/rnd-state`**：已按 `paused` 初始化。状态提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`。`rnd-state.sh show` 读到远程 `control.mode: paused`，`active` 为 `null`。循环仍暂停，产品研发未启动
- **macOS 云主机**（非用户本机）：`run-checks --rnd` 与 `pack --prepare` 通过；**无 Docker**，隔离库未跑。详见 Project store `internal/ai-rnd-system/macos-cloud-verify/report.md`

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

首轮体系在 PR #7 上经 Cursor 独立审查；PR #8 的云端可执行性整改、PR #9 的 `init-paused`、PR #10 的 paused 台账与 PR #11 的 paused / fail-closed 台账已合入 `main`。真实 `origin/rnd-state` 已按 `paused` 初始化。**不宣布连续自动研发已上线**：共享开关保持 `paused`，产品研发未启动，恢复研发仍需所有者单独授权。共享状态中 **RND-VERIFY** 仍为待审查，也不把该任务标为已完成。独立审查默认路径仍是 Cursor 独立审查，Codex 与 DeepSeek 审查调用暂停。受控 Resume 方案见 `docs/rnd/RESUME_TEST_PLAN.md`，尚未执行。总控 Automation 草稿未启用。本轮新增只读派发计划脚本 `dispatch-plan.sh`，并按代码事实确认 `pr-pipeline.sh create-or-update` 已能创建或更新 PR。

## 控制

见 `docs/rnd/LOOP.md`、`docs/rnd/CONTROL.md` 与 `scripts/rnd/rnd-state.sh show`。当前远程共享状态为 `paused`（提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`）。`paused` 时 `dispatch.sh once`、`dispatch-plan.sh`、`progress.sh boot`、`next-task.sh` 拒绝派发。恢复为 `running` 只能经带所有者授权说明的 `resume`，本阶段未执行。

## 全新 Cloud Agent 验证（2026-12-29 17:23–17:25 Asia/Shanghai）

环境：Linux Cloud Agent，工作目录 `/agent/repos/ai-media-studio`。先执行 `scripts/rnd/cloud-bootstrap.sh`（退出码 0），再 `git fetch origin main` / `git fetch origin rnd-state`，并在 `main` 上 `git pull --ff-only origin main`。本地快照原先停在 `963ca36`，快进后 HEAD 与 `origin/main` 均为 `a940fe808a8841c124e83fbe1f57126ab0835c13`。

本记录是开发侧真实验证读回，不是独立审查。共享状态中 **RND-VERIFY** 仍为 **待审查**。未执行 `set-control.sh resume`，未改 `docs/rnd/LIMITS.json`，未启动产品研发，未调用付费 API，未触发 DeepSeek 真实调用。

### 1. 读取 main 与 rnd-state

| 命令 | 退出码 | 关键输出 |
| --- | --- | --- |
| `git rev-parse origin/main` | 0 | `a940fe808a8841c124e83fbe1f57126ab0835c13` |
| `git ls-remote --heads origin rnd-state` | 0 | `44be8a3378cfc5bfea822ccdc35a4afa40896857	refs/heads/rnd-state` |
| `scripts/rnd/rnd-state.sh show` | 0 | `control.mode: paused`；`active: null`；`tasks_started_today: 0`；`usage.calls: 0`；`RND-VERIFY.status: 待审查` |
| `scripts/rnd/bootstrap-from-git.sh` | 0 | 先输出 `=== Shared rnd-state (authoritative tasks and control) ===`，再标明 `TASK_LEDGER.md (mirror, not authoritative)`；内部 `progress.sh boot` 的 `boot_exit: 3` |
| `scripts/rnd/status.sh` | 0 | 先输出 `=== CONTROL AND TASKS (shared rnd-state) ===`，再输出 `TASK_LEDGER.md (mirror, not authoritative)`；末尾 `next-task` 因 paused 退出 3，脚本本身退出 0 |

结论：本环境能读到共享状态和 paused 开关。权威来源是 `origin/rnd-state`，仓库 `TASK_LEDGER.md` 只作为镜像展示。

### 2. paused 阻止模拟调度

调度前设置 `RND_AGENT_ID=cloud-verify-f074`。`scripts/rnd/pack-review-zip.sh --prepare --task RND-VERIFY` 退出码 0，`prepare: ok`。

| 命令 | 退出码 | 关键输出 |
| --- | --- | --- |
| `scripts/rnd/dispatch.sh once` | 3 | `{"action":"refuse","reason":"CONTROL 为 paused，调度与续跑均已停止"}` |
| `scripts/rnd/progress.sh boot` | 3 | `{"action":"refuse","control":"paused","active":null,"reason":"CONTROL 为 paused，禁止调度与续跑"}`；limits 含 `extra_budget_usd: 0`、`deepseek_real_calls: false` |
| `scripts/rnd/next-task.sh` | 3 | `拒绝：CONTROL 为 paused，不选择新任务。` |

调度前后对比：

- `git ls-remote --heads origin rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`
- `active` 仍为 `null`
- `tasks_started_today` 仍为 `0`
- 任务状态未写成「进行中」；`RND-VERIFY` 仍为 `待审查`
- 调度前后 `state.json` 内容一致

### 3. 费用开关与调用痕迹

- `docs/rnd/LIMITS.json` 未改：`extra_budget_usd: 0`，`deepseek_real_calls: false`；SHA256 `75cf23443879d49c0877ac478ed4f9df368e5252fb229b0e1571a681fad7f13d`
- 共享 `usage.calls` 仍为 `0`，`spent_usd` 仍为 `0.0`
- `scripts/rnd/invoke-ai-review.sh validate` 退出码 2：`拒绝：RND_AI_REVIEW_ENABLED 未开启。默认关闭；请使用审查包 + record-review.sh。` 未执行 `invoke-ai-review.sh run`
- 产品任务仍为待授权；本轮未创建产品研发任务

### 4. fail-closed 本地探针

探针只用本地临时 remote / 改坏的 origin URL，未改 GitHub 上的真实 `rnd-state`。探针结束后已恢复 origin。

**探针 A：origin 指向不存在的本地路径** `/tmp/rnd-cloud-verify/missing-origin.git`

| 命令 | 退出码 | 关键输出 |
| --- | --- | --- |
| `scripts/rnd/rnd-state.sh show` | 2 | `拒绝：无法获取 origin/rnd-state` |
| `scripts/rnd/status.sh` | 2 | `拒绝：共享状态不可读。` |
| `scripts/rnd/bootstrap-from-git.sh` | 2 | `拒绝：共享状态不可读。` |
| `scripts/rnd/dispatch.sh once` | 2 | `拒绝：无法获取 origin/rnd-state` |
| `scripts/rnd/next-task.sh` | 2 | `拒绝：无法获取 origin/rnd-state` |
| `scripts/rnd/progress.sh boot` | 2 | `拒绝：无法获取 origin/rnd-state` |

结论：读取失败时拒绝派工，没有把失败当成空状态或可调度状态。

**探针 B：origin 指向本地空 bare 仓库（可达，但没有 `rnd-state` 分支）**

| 命令 | 退出码 | 关键输出 |
| --- | --- | --- |
| `git ls-remote --heads origin rnd-state` | 0 | stdout 为空 |
| `scripts/rnd/rnd-state.sh show` | 0 | 按 LOOP：分支不存在时视为默认 `paused`（`last_reason: default paused until shared state exists`，`tasks: {}`） |
| `scripts/rnd/status.sh` | 0 | 展示上述默认 paused；末尾 `next-task exit: 3` |
| `scripts/rnd/dispatch.sh once` | 3 | `action: refuse`，`CONTROL 为 paused` |
| `scripts/rnd/next-task.sh` | 3 | `拒绝：CONTROL 为 paused，不选择新任务。` |
| `scripts/rnd/progress.sh boot` | 3 | `action: refuse`，`control: paused` |

结论：分支不可用时没有进入可调度状态。`dispatch` / `boot` / `next-task` 拒绝派工。`show` / `status.sh` 按现行 LOOP 把缺失分支显示为默认 paused，这不是 `running`。

**恢复 origin 后**

- origin 已回到 `https://github.com/lizibing666/ai-media-studio`
- `origin/main` 仍为 `a940fe808a8841c124e83fbe1f57126ab0835c13`
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`
- `control.mode` 仍为 `paused`，`active` 仍为 `null`，`usage.calls` 仍为 `0`
- 再次 `dispatch.sh once` / `progress.sh boot` / `next-task.sh` 退出码均为 3

### 5. 总控 Automation 评估

结论：**不可以**安全启用总控 Automation。

依据：

- 共享开关仍为 `paused`，所有者尚未授权 `resume`
- `paused` 已挡住 `dispatch.sh once` 与 `progress.sh boot`
- 共享状态读取失败时 fail-closed 成立
- `extra_budget_usd` 仍为 0，`deepseek_real_calls` 仍为 false，`usage.calls` 仍为 0
- PR #11 已获 Cursor 独立审查 approved，但这不表示可以 resume、合并或启用 Automation
- `docs/rnd/AUTOMATIONS.md` 与 D-06 要求所有者在 Automations 页面确认；本环境不能创建或改写 Automation
- 产品任务仍待授权
- 共享状态中 **RND-VERIFY** 仍为待审查；审查结论未 import 到 `origin/rnd-state`

还缺：所有者对恢复研发和启用总控 Automation 的明确确认；产品批次授权。本次未创建、未打开 Automation。

### 6. CI、独立审查与合并闸门（2026-12-29 17:29–17:32 Asia/Shanghai）

被审提交：`5b267010ef755ab077aaedb7a7bed257526541ab`。PR：https://github.com/lizibing666/ai-media-studio/pull/11 。未合并。

| 项 | 结果 |
| --- | --- |
| CI `rnd-checks / rnd` | SUCCESS |
| CI `rnd-checks / frontend` | SUCCESS |
| CI `rnd-checks / backend` | SUCCESS |
| 独立审查 | **approved**。审查者 `bc-92914332-c8d5-5a7b-95f1-6bcc99ffe40d`。性质为 Cursor 独立审查，不是 DeepSeek Codex。被审 HEAD `5b26701`。结论未写入共享状态 |
| `scripts/rnd/pr-pipeline.sh merge-if-ready --task RND-VERIFY --pr 11` | 退出码 2。输出：`拒绝：CONTROL 为 paused，禁止合并。` 未加 `--execute` |
| `origin/rnd-state` | 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`；`control.mode` 仍为 `paused`；`review` 仍为 `null`；RND-VERIFY 仍为待审查 |

CI 通过和独立审查 approved 都不表示可以合并。本轮未 resume，未改 `rnd-state`，未 import 审查结论，未改 LIMITS，未启用 Automation，未启动产品开发。

### 7. 不需要 Resume 的云端基础设施（2026-12-29 17:59 Asia/Shanghai）

这是开发侧记录，不是独立审查，也不是真实验收通过。

- 分支：`cursor/cursor-review-loop-87b9`，基于 `origin/main` `0c3a5423f7a544f674578a04c18475cb5af8c40a`
- 实测：`progress.sh boot` 在 paused 时退出码 3，`action: refuse`。`dispatch.sh once` 退出码 3。`origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`paused`
- 独立审查流程改为 Cursor 独立审查、整改、复审。Codex 与 DeepSeek 审查调用暂停
- `docs/rnd/AUTOMATION_COORDINATOR.md` 已按 LOOP 与实测改正 paused 时 boot 的写法
- 受控 Resume 方案写入 `docs/rnd/RESUME_TEST_PLAN.md`。已并入 PR #12 方案内容，并写明 PR #12 尚未合入 `main`。方案尚未执行
- 总控 Automation 核对见 `docs/rnd/AUTOMATIONS.md`。草稿未启用。本环境只能读已有 Automation 元数据
- 模拟结果不得写成真实验收通过。RND-VERIFY 仍为待审查
- 检查：`scripts/rnd/run-checks.sh --rnd` 与 `--all` 均为 PASS，`simulated: false`。rnd 88 项通过；backend 543 passed；vitest 111 passed；typecheck 与 build 通过。检查 HEAD `3ecbf80460db487643057f5fa6e71dd0c0d632d1`。这是开发自测，不是独立审查，也不是真实验收通过
- 开发自测和模拟都不是真实验收通过

### 8. PR #13 独立审查回写（2026-12-29 18:13 Asia/Shanghai）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不是复审通过。

- PR：https://github.com/lizibing666/ai-media-studio/pull/13 。未合并
- 被审 HEAD：`68be2ae86f6b8549baf2a0ce187f18db3dca4220`
- 指纹：`sha256:3286dc473de6f0c0c85d5c2e3ed490f9e3c6b7e58917ef36cceaa9bffcfb454c`
- 独立审查：**approved**。审查者 `bc-517aeb96-ab19-55fe-99fa-b1334d13b0c6`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- approved 不表示可以合并、resume 或启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`paused`
- RND-VERIFY 仍为待审查，未标为已完成
- 与尚未合并的 PR #12 在 `docs/rnd/RESUME_TEST_PLAN.md`、`docs/rnd/STATUS.md`、`docs/rnd/DELIVERY_REPORT.md`、`docs/rnd/TASK_LEDGER.md` 上有后续合并冲突风险
- 开发自测和模拟都不是真实验收通过

### 9. 无人值守闭环基础设施（2026-12-30 Asia/Shanghai）

这是开发侧记录，不是独立审查，也不是真实验收通过。RND-VERIFY 仍为待审查。

- 分支：`cursor/unattended-loop-87b9`，基于 PR #13 HEAD `e4e6af2274fae6d0e02f2a95a2c50bab1163cdfe`
- 本 PR 包含 PR #13 内容，作为 PR #12 / PR #13 在豁免台账上冲突后的单一合入候选。未关闭、未改写 PR #12 / PR #13 分支
- 新增 `scripts/rnd/dispatch-plan.sh`。`paused` 时拒绝；`running` 时只输出开发/审查分离、整改复审和下一步计划。不创建 Cloud Agent，不 resume，不写共享状态
- `pr-pipeline.sh create-or-update` 已存在。交付报告不再把“自动创建 PR”写成未实现
- Resume 方案写入基础设施测试任务 RND-LOOP-SMOKE，最多 1 个真实任务，LIMITS 不变。方案未执行。该任务未写入 `origin/rnd-state`
- 未 resume，未启用总控 Automation，未做产品功能，未调用 Codex / DeepSeek / 付费 API
- 开发自测：`scripts/rnd/run-checks.sh --rnd` PASS（95 tests）；`--all` PASS（rnd 95、backend 543、vitest 111、typecheck、build）。检查 HEAD `89e397178179a1d2115f87bdd51fb0522978511a`，指纹 `sha256:b8defdcfeb510e272780be6dfdad68a417f90d84901df180c796c7e543d4a66f`，`simulated: false`。这是开发自测，不是独立审查
- paused 探针：`dispatch.sh once` 退出码 3；`dispatch-plan.sh` 退出码 3 且 `creates_cloud_agents: false`；`progress.sh boot` 退出码 3；`next-task.sh` 退出码 3；`merge-if-ready --task RND-VERIFY --pr 13` 退出码 2，`拒绝：CONTROL 为 paused，禁止合并。`
- 探针后 `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 仍为 `paused`，RND-VERIFY 仍为待审查
- 开发自测和模拟都不是真实验收通过

### 10. PR #14 独立审查回写（2026-12-30 09:34 Asia/Shanghai）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不是复审通过，也不把 RND-VERIFY 标为已完成。

- PR：https://github.com/lizibing666/ai-media-studio/pull/14 。未合并
- 被审 HEAD：`5fe5ebcbc897adbbcbb4c1abc02b537447510a83`
- 指纹：`sha256:b8defdcfeb510e272780be6dfdad68a417f90d84901df180c796c7e543d4a66f`
- 独立审查：**approved**。审查者 `bc-c1fbfa2b-e656-5720-8058-fef6f138c364`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- 该结论只是审查建议，不是验收通过。不能合并，不能 resume，不能启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`paused`
- RND-VERIFY 仍为待审查，未标为已完成
- 审查残留 P3 见 `docs/rnd/ISSUE_LEDGER.md` ISS-28 至 ISS-34。本轮不为 P3 改非豁免文件
- 开发自测和模拟都不是真实验收通过

### 11. bootstrap fail-closed 与独立审查回写（2026-12-30 10:05 Asia/Shanghai）

这是开发侧按独立审查结论回写豁免台账，不是开发者自行宣布通过，也不把 RND-VERIFY 标为已完成。

- 被审 HEAD：`1b4ad3daf9720684ae219edd0225148cca64fa0a`。相对 `2086387` 改了非豁免文件，旧 approved 不能覆盖该提交
- 指纹：`sha256:bda2f6aaf756841989171800795458be2c70b4fd8dc8ee6156794cad2cf665b9`
- 独立审查：**approved**。审查者 `bc-c1fbfa2b-e656-5720-8058-fef6f138c364`。这是 Cursor 独立审查，不是 DeepSeek Codex 审查
- 该结论只是审查建议，不是验收通过。不能合并，不能 resume，不能启用总控
- 结论未写入 `origin/rnd-state`，共享 `review` 仍为 `null`。本轮未 import
- `origin/rnd-state` 仍为 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`paused`
- RND-VERIFY 仍为待审查，未标为已完成
- 开发自测（被审 HEAD）：`--rnd` PASS（97 tests）；`--all` PASS（rnd 97、backend 543、vitest 111、typecheck、build）。`simulated: false`。GitHub CI `rnd` / `backend` / `frontend` 均为 SUCCESS
- paused 探针（被审 HEAD）：`bootstrap-from-git.sh` 退出码 3，`boot_exit: 3`，不再列出 dispatch 下一步；`dispatch.sh once` / `dispatch-plan.sh` / `progress.sh boot` / `next-task.sh` 退出码 3；`merge-if-ready --task RND-VERIFY --pr 14` 退出码 2
- 审查残留 P3 见 ISS-28、ISS-29、ISS-32 至 ISS-37。本轮不为 P3 改非豁免文件
- 开发自测和模拟都不是真实验收通过

<!-- rnd:auto:begin -->
## 自动刷新状态

- 刷新时间：2026-12-30 15:45:02 Asia/Shanghai
- 分支：`cursor/p03-film-mvp-defc`；刷新时 HEAD：`003a0bce1fd6ccd42efdb5ce9760f75c11c256f3`
- 控制开关：`running`
- 任务：待审查 4，待授权 6，已完成 2
- 问题：开放 21，已关闭 16
- 独立审查记录：RND-PAUSED-INSPECT，开发者 bc-e35d0142-d7c3-52dd-ba81-0b589e8e6910，审查者 bc-e64f5aa2-2306-504e-9c81-2caa663716de，结论 approved，指纹 `sha256:ab4c4bb29addfe6ec64bbd84974be76d223df6122e746614890fde10ff81e9cc`，回写时校验为无效（代码在审查后已改动，审查失效；当前 HEAD 必须等于被审提交，或处于只修改豁免文件的后代）。身份为自报。

### 最近一轮检查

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
<!-- rnd:auto:end -->
