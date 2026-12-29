# 启动自主研发闭环

按 `.cursor/skills/rnd-loop/SKILL.md` 推进一项已授权任务。

## 前置条件

- `docs/rnd/CONTROL.md` 为 `mode: running`。
- 当前环境有 Python 3.12、Docker、ffmpeg 和 ffprobe。
- 工作区干净。

## 步骤

1. 运行 `scripts/rnd/status.sh`，确认控制开关。
2. 运行 `scripts/rnd/next-task.sh` 取得任务编号。
3. 运行 `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`，记下打包命令。
4. 运行 `scripts/rnd/ledger.sh task-status <编号> 进行中`。
5. 按 `docs/rnd/WORKTREES.md` 分配文件所有权，在功能分支开发。
6. 整理台账和文档后运行 `scripts/rnd/run-checks.sh --all`。
7. 执行第 3 步的打包命令，把审查包交给未参与开发的审查者。
8. 审查者给出结论后，用 `scripts/rnd/record-review.sh record` 按原文登记。
9. 运行 `scripts/rnd/prepare-pr.sh --task <编号>`，按输出创建或更新 PR。
10. 更新台账。控制开关仍为 running 时再选择下一任务。

## 失败处理

- 控制开关暂停或没有可执行任务：停止并报告原因。
- 检查失败：依据 `tmp/rnd-logs/latest.json` 修复后重跑全量。多次无法修复则把任务改为 `阻塞` 并追加问题。
- 审查未通过：整改后重新检查、打包和送审。
- PR 闸门拒绝：按输出逐项处理，不绕过闸门。
- 不自动合并，不自行宣布独立审查通过。
