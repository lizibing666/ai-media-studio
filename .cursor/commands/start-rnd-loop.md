# 启动自主研发闭环

按 `docs/rnd/LOOP.md` 推进一项已授权任务。

## 前置条件

- `docs/rnd/CONTROL.md` 为 `mode: running`。
- 当前环境有 Python 3.12、Docker、ffmpeg 和 ffprobe。
- 工作区干净。

## 步骤

1. 运行 `scripts/rnd/status.sh`，确认控制开关。
2. 运行 `scripts/rnd/next-task.sh` 取得任务编号，并用 `gh pr list --state open` 确认没有重复 PR。
3. 运行 `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`，记下打包命令。
4. 运行 `git fetch origin main && git switch -c feat/<名称> origin/main` 新建本任务分支，并按 `docs/rnd/WORKTREES.md` 分配文件。
5. 运行 `scripts/rnd/ledger.sh task-status <编号> 进行中`，开发后提交。
6. 运行 `scripts/rnd/run-checks.sh --all`。
7. 把任务改为 `待审查`，运行 `ledger.sh refresh-status` 和 `ledger.sh delivery-report --task <编号>`，提交并推送被审提交。
8. 执行第 3 步的打包命令，把审查包交给未参与开发的审查者。
9. 用 `scripts/rnd/record-review.sh import <结论文件> --task <编号>` 导入结论，再次回写状态和交付报告，提交并推送。
10. 运行 `scripts/rnd/prepare-pr.sh --task <编号>`，按输出创建或更新 PR。
11. 控制开关仍为 running 时，回到第 1 步并为下一任务新建独立分支。

## 失败处理

- 控制开关暂停或没有可执行任务：停止并报告原因。
- 检查失败：依据 `tmp/rnd-logs/latest.json` 修复后重跑全量。多次无法修复则把任务改为 `阻塞` 并追加问题。
- 与 `main` 冲突：在功能分支上运行 `git fetch origin main && git merge origin/main` 解决冲突，再重跑检查。
- 审查未通过：整改后回到第 5 步重新送审。
- PR 闸门拒绝：按输出逐项处理，不绕过闸门。
- 不自动合并，不自行宣布独立审查通过。
