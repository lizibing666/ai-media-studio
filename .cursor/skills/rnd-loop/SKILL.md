---
name: rnd-loop
description: 运行 AI Media Studio 自主研发闭环：读状态、选任务、开发、测试、审查包、台账和下一任务。
---

# 自主研发闭环

1. 运行 `scripts/rnd/status.sh`，并阅读 `docs/rnd/CONTROL.md`。
2. 若 `mode: paused`，停止并报告暂停原因。
3. 检查 Open PR，避免重复创建已有功能的 PR。
4. 从 `docs/rnd/TASK_LEDGER.md` 选择下一项已授权任务。
5. 需要新目录或新依赖时，先更新架构文档。
6. 开发后运行 `scripts/rnd/run-checks.sh --all`。失败则修复并重跑。
7. 运行 `scripts/rnd/pack-review-zip.sh`。
8. 把独立审查交给未参与开发的审查者，并提供 ZIP 路径。
9. 更新 `docs/rnd/` 台账。不要自动合并。
10. 若仍在运行且下一项无需新授权，继续下一任务。需要授权时暂停并写明原因。
