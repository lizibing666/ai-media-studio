---
name: rnd-loop
description: 运行 AI Media Studio 自主研发闭环：读状态、选任务、开发、测试、审查包、台账和下一任务。
---

# 自主研发闭环

1. 运行 `scripts/rnd/status.sh`，并阅读 `docs/rnd/CONTROL.md`。若 `mode` 不是 `running`，停止并报告原因。
2. 检查 Open PR，避免重复创建已有功能的 PR。
3. 运行 `scripts/rnd/next-task.sh` 选择已授权任务。
4. 运行 `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
5. 需要新目录或新依赖时，先更新架构文档。并行开发前按 `docs/rnd/WORKTREES.md` 分配文件。
6. 开发后运行 `scripts/rnd/run-checks.sh --all`。失败则依据 `tmp/rnd-logs/latest.json` 修复并重跑。
7. 需要随代码提交的台账更新用 `scripts/rnd/ledger.sh` 完成，然后再跑一次全量检查，使检查指纹与最终代码树一致。
8. 执行准备好的打包命令，把独立审查交给未参与开发的审查者。
9. 登记审查结论后运行 `scripts/rnd/prepare-pr.sh --task <编号>`，按结果创建或更新 PR。不要自动合并。
10. 若仍在运行且下一项无需新授权，继续下一任务。需要授权时暂停并写明原因。
