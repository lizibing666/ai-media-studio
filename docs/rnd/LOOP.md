# 研发闭环顺序

修订：2026-12-29。本文是闭环顺序的**唯一**依据；`AUTOMATION_COORDINATOR.md`、`CLOUD_AGENT.md`、`CODEX_REVIEW.md` 等只引用本文，不得另写冲突流程。

## 步骤

1. **读状态。** `scripts/rnd/status.sh`；`scripts/rnd/bootstrap-from-git.sh` 拉取 `origin/rnd-state` 并 `progress.sh boot`。`docs/rnd/CONTROL.md` 不是 `running` 时：**禁止** `dispatch.sh once`、禁止 `progress.sh update`、禁止 `merge-if-ready --execute`。
2. **选任务。** `scripts/rnd/next-task.sh`（仅 `未开始` + `已授权`）。Open PR 查重见 `dispatch.sh once`（`gh pr list`）。暂停时退出码 3。
3. **打包准备。** `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
4. **建分支。** `git fetch origin main && git switch -c feat/<名称> origin/main` 或 `scripts/rnd/worktree-add.sh`。
5. **开工。** `ledger.sh task-status <编号> 进行中`；`progress.sh update --task <编号> --phase develop`（写入 `origin/rnd-state`）。开发遵守架构文档与 `DECISIONS.md`。
6. **提交。** 代码与流程文档一并提交。
7. **检查。** `scripts/rnd/run-checks.sh --all`；失败则回到第 6 步。
8. **回写状态。** `ledger.sh task-status <编号> 待审查`；`refresh-status`；`delivery-report --task <编号>`。
9. **推送与打包。** 提交状态台账并推送；执行第 3 步打包。
10. **独立审查。** 见 `docs/rnd/CODEX_REVIEW.md`。结论写入共享 `origin/rnd-state` 的 `review-snapshot.json` 或 PR；开发侧 `record-review.sh import`。
11. **整改。** 未通过回到第 6 步；通过后 `refresh-status`、`delivery-report`，提交并推送 `REVIEW_SNAPSHOT.json`（计入豁免台账）。
12. **PR。** `pr-pipeline.sh create-or-update --task <编号>`（内部 `prepare-pr`）。CI：`monitor-ci --pr <n>`（rnd/backend/frontend 均 SUCCESS，同名检查不得有 FAILURE）。合并：`pr-pipeline.sh merge-if-ready --task <编号> --match-head-commit`（默认 dry-run；仅 `CONTROL=running` 且 `--execute`）。Cloud Agent 创建/合并 PR 用**平台 PR 工具**；CI 等待用平台订阅或有上限轮询，不要无脑长轮询。闸门核对 `commit_fingerprint(HEAD)` 与任务授权绑定（`TASK_LEDGER` 编号|授权|状态）。
13. **收尾。** 所有者或自动合并闸门合并后，任务标 `已完成`；`dispatch.sh once` 会识别已合并 PR 并结清 `progress`。下一任务新建分支，回到第 1 步。

## 指纹范围

与检查/审查共用代码树指纹。下列 **六份** 不计入树哈希：`STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`、`ISSUE_LEDGER.md`、`PROGRESS.md`、`REVIEW_SNAPSHOT.json`。另将 `TASK_LEDGER` 的 **编号|授权|状态** 绑定进指纹（审查后改授权会失效）。`LIMITS.json`、`CONTROL.md`、`DECISIONS.md`、本文等均计入。

## 分支同步

- 功能分支：`git fetch origin main` 后 `git merge origin/main`（禁止 rebase / force push / 本地合入 main）。
- 共享状态：仅 `origin/rnd-state`（普通 push，冲突 pull 重试；禁止 force push）。流程见 `scripts/rnd/rnd-state.sh pull`。
- 同步改动了计入指纹的文件后，须重跑检查与审查。

## 恢复 running

`scripts/rnd/set-control.sh resume --owner-authorization "<说明>"` 仅在 **paused** 且存在 **已授权、可续跑** 任务（见 `progress.sh boot`）时允许；否则拒绝。