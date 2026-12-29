# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`963ca36`（`origin/main`，合并 PR #8，2026-12-29）
- 历史 PR #7（`cursor/ai-rnd-system-6744`）：任务 **RND-01** 已完成
- PR **#8**（`cursor/rnd-system-verify-6744`）：已合入 `main`（云端闸门、`rnd-state` 共享状态、DeepSeek 桩等）
- **真实 `origin/rnd-state`**：截至本文件修订，GitHub 远程孤儿分支可能仍不存在；`rnd-state.sh show` 在缺失时合成为 `paused`。`init-paused` 入口合入后，须经独立审查与所有者验收步骤再在真实远程执行，不要写成已初始化完成
- **macOS 云主机**（非用户本机）：`run-checks --rnd` 与 `pack --prepare` 通过；**无 Docker**，隔离库未跑。详见 Project store `internal/ai-rnd-system/macos-cloud-verify/report.md`

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

首轮体系在 PR #7 上经 Cursor 独立审查；PR #8 的云端可执行性整改已合入 `main`。**不宣布连续自动研发已上线**：共享分支可能尚未在真实 GitHub 创建，总控 Automation 与 AMS-19 验收仍待后续步骤；`init-paused` 能力以合入 `main` 的脚本为准。

## 控制

见 `docs/rnd/LOOP.md`、`docs/rnd/CONTROL.md` 与 `scripts/rnd/rnd-state.sh show`。共享分支不存在时视为 `paused`。远程首次创建：`init-paused`（`paused`）或 `resume`（`running`），均需 `--owner-authorization`。

<!-- rnd:auto:begin -->
## 自动刷新状态

- 刷新时间：2026-12-29 16:45 Asia/Shanghai（与上文基线手工对齐；非 `ledger refresh-status` 产物）
- 分支：`cursor/rnd-state-paused-init-6744`（PR **#9**，`init-paused` 整改中）
- 对照基线：`main` `963ca36`（PR #8 已合入）
- 控制开关：`paused`（真实 `origin/rnd-state` **尚未创建**时为合成状态；不得以本节推断已初始化）
- 任务 / 问题 / 独立审查：见 `docs/rnd/TASK_LEDGER.md` 与 `docs/rnd/ISSUE_LEDGER.md` 镜像；共享权威状态待远程分支创建后生效

### 最近一轮检查（本分支开发自测）

- 范围：`rnd`（`run-checks.sh --rnd`）；完整 `--all` 以 PR CI 为准
- 说明：整改轮在合入前于本地 bare 远程验证 `init-paused` create-only；未对 GitHub 执行 `init-paused` / `resume`
<!-- rnd:auto:end -->
