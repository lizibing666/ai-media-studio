---
name: rnd-status
description: 汇总当前分支、台账、控制开关和下一项任务，不修改业务代码。
---

# 研发状态

1. 运行 `scripts/rnd/status.sh`。它先读 `origin/rnd-state`；共享状态不可读时会报错。查看最近检查和审查指纹是否仍有效。
2. `docs/rnd/TASK_LEDGER.md` 是镜像。权威任务状态和授权以共享状态为准。需要时再读 `docs/rnd/ISSUE_LEDGER.md`、`docs/architecture/PRODUCTION_LOOP_LEDGER.md`。
3. 列出 Open PR。不要读取 `.env`。
4. 用简体中文报告：已完成、进行中、阻塞、下一项、是否暂停。
