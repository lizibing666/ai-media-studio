---
name: rnd-loop
description: 运行 AI Media Studio 自主研发闭环：读状态、选任务、开发、测试、审查包、台账和下一任务。
---

# 自主研发闭环

按 `docs/rnd/LOOP.md` 的顺序执行：

1. `scripts/rnd/status.sh`。`CONTROL.md` 不是 `running` 时停止。
2. `scripts/rnd/next-task.sh`，并自行检查 Open PR。
3. `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
4. 从 `origin/main` 为本任务新建功能分支。建好分支后再写任务状态。
5. 开发并提交代码和流程文档。
6. `scripts/rnd/run-checks.sh --all`。失败则修复、提交后重跑。
7. 用 `scripts/rnd/ledger.sh` 回写状态台账，提交并推送被审提交，然后打包。
8. 远程审查者检出被审提交并导出结论文件，开发侧用 `scripts/rnd/record-review.sh import` 导入。未通过则整改后回到第 5 步。
9. 回写审查结论，提交并推送。
10. `scripts/rnd/prepare-pr.sh --task <编号>`，按结果创建或更新 PR。不要自动合并。
11. 继续下一项时回到第 1 步，使用新分支。需要授权时暂停并写明原因。
