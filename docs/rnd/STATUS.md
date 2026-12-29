# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`60684a3f1b55ccb73321696be3fcf7bffc588028`（`origin/main`，合并 PR #9，2026-12-29）
- 历史 PR #7（`cursor/ai-rnd-system-6744`）：任务 **RND-01** 已完成
- PR **#8**（`cursor/rnd-system-verify-6744`）：已合入 `main`（云端闸门、`rnd-state` 共享状态、DeepSeek 桩等）
- PR **#9**（`cursor/rnd-state-paused-init-6744`）：已合入 `main`（`init-paused` 入口）
- **真实 `origin/rnd-state`**：已按 `paused` 初始化。状态提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`。`rnd-state.sh show` 读到远程 `control.mode: paused`，`active` 为 `null`。循环仍暂停，产品研发未启动
- **macOS 云主机**（非用户本机）：`run-checks --rnd` 与 `pack --prepare` 通过；**无 Docker**，隔离库未跑。详见 Project store `internal/ai-rnd-system/macos-cloud-verify/report.md`

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

首轮体系在 PR #7 上经 Cursor 独立审查；PR #8 的云端可执行性整改与 PR #9 的 `init-paused` 已合入 `main`。真实 `origin/rnd-state` 已按 `paused` 初始化。**不宣布连续自动研发已上线**：共享开关保持 `paused`，产品研发未启动，恢复研发仍需所有者单独授权。本次台账更新只记录 paused 初始化事实，不是独立审查结论。

## 控制

见 `docs/rnd/LOOP.md`、`docs/rnd/CONTROL.md` 与 `scripts/rnd/rnd-state.sh show`。当前远程共享状态为 `paused`（提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`）。`paused` 时 `dispatch.sh once`、`progress.sh boot`、`next-task.sh` 拒绝派发。恢复为 `running` 只能经带所有者授权说明的 `resume`，本阶段未执行。

<!-- rnd:auto:begin -->
## 自动刷新状态

- 刷新时间：2026-12-29 16:56 Asia/Shanghai（与上文基线手工对齐；非 `ledger refresh-status` 产物）
- 分支：`cursor/rnd-state-paused-ledger-6744`（台账回写：PR #9 已合入，`rnd-state` 已 paused 初始化）
- 对照基线：`main` `60684a3f1b55ccb73321696be3fcf7bffc588028`（PR #9 已合入）
- 控制开关：远程 `origin/rnd-state` 为 `paused`；状态提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`；`active` 为 `null`
- 任务 / 问题 / 独立审查：任务镜像见共享 `state.json` 与 `docs/rnd/TASK_LEDGER.md`。本次未做独立审查，未启动产品任务

### 最近一轮检查（paused 初始化验收读回）

- 范围：远程 `rnd-state` 读回与 paused 拒绝派发；完整 `--all` 不是本台账分支的目标
- 说明：`show` 退出码 0；`progress.sh boot` / `dispatch.sh once` / `next-task.sh` 退出码 3。未执行 `resume`，未把模式设为 `running`
<!-- rnd:auto:end -->
