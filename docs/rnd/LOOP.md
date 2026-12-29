# 研发闭环顺序

修订：2026-12-29。本文是闭环顺序的唯一依据，其他说明与本文冲突时以本文为准。

## 步骤

1. **读状态。** 运行 `scripts/rnd/status.sh`。`docs/rnd/CONTROL.md` 不是 `running` 时停止。
2. **选任务。** 运行 `scripts/rnd/next-task.sh`。它只返回状态为 `未开始`、授权为 `已授权` 的第一项任务：暂停时退出码 3，没有任务时退出码 4。它不检查 Open PR，需再用 `gh pr list --state open` 确认没有覆盖同一任务的 PR。
3. **准备打包命令。** 运行 `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
4. **建分支。** 从最新 `origin/main` 为本任务新建功能分支：`git fetch origin main && git switch -c feat/<名称> origin/main`，或用 `scripts/rnd/worktree-add.sh`。并行时按 `docs/rnd/WORKTREES.md` 分配文件。
5. **开工。** 建好分支后再运行 `scripts/rnd/ledger.sh task-status <编号> 进行中`，然后开发。新目录或新依赖先写入架构文档，决策写入 `docs/rnd/DECISIONS.md`。
6. **提交。** 提交本任务的代码和流程文档改动。
7. **检查。** 运行 `scripts/rnd/run-checks.sh --all`。失败时依据 `tmp/rnd-logs/latest.json` 修复，回到第 6 步。
8. **回写状态。** `ledger.sh task-status <编号> 待审查`，再运行 `refresh-status` 和 `delivery-report --task <编号>`。
9. **推送并打包。** 提交状态台账并推送被审提交，然后执行第 3 步的打包命令。
10. **独立审查。** 未参与开发的审查者检出被审提交，复算指纹并导出结论文件，见 `docs/rnd/CODEX_REVIEW.md`。开发侧用 `scripts/rnd/record-review.sh import` 导入。
11. **整改或登记结论。** 未通过则整改并回到第 6 步。通过后再次运行 `refresh-status` 和 `delivery-report`，把结论写回状态台账，提交并推送。
12. **准备 PR。** `scripts/rnd/pr-pipeline.sh create-or-update --task <编号>`（内部重新执行 `prepare-pr`；标题/正文须含任务编号）。`monitor-ci` 要求 rnd/backend/frontend 均 SUCCESS 且检查列表非空。`merge-if-ready --task <编号> --match-head-commit`（通过 `--execute` 执行；默认 dry-run）。进度写入 `docs/rnd/PROGRESS.md`；审查结论可恢复自 `docs/rnd/REVIEW_SNAPSHOT.json`。
13. **收尾与下一任务。** PR 由所有者合并后，再把任务标为 `已完成`。继续下一项时重新读取开关，回到第 1 步，并新建独立的功能分支，不在上一项未合并的分支上继续开发。

## 指纹范围

检查和审查使用同一代码树指纹。`docs/rnd/STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`、`ISSUE_LEDGER.md` 四份状态台账不计入指纹，其余文件（包括 `CONTROL.md`、`DECISIONS.md`、本文和其他流程说明）都计入。改动计入指纹的文件后，检查和审查都要重做。

## 分支同步

- 更新当前分支到它自己的远端：`git pull --ff-only`，或 `git fetch origin` 后 `git merge --ff-only origin/<当前分支>`。
- 让功能分支跟上 `main` 并解决冲突：`git fetch origin main` 后 `git merge origin/main`。放弃合并用 `git merge --abort`。
- 更新本地 `main`：在 `main` 上 `git pull --ff-only`。
- 禁止把其他分支合并进 `main`、禁止 `git rebase`、禁止 force push。同步改动了计入指纹的文件后，需要重新检查和审查。
