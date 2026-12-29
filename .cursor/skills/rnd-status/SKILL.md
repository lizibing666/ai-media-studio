---
name: rnd-status
description: 汇总当前分支、台账、控制开关和下一项任务，不修改业务代码。
---

# 研发状态

1. 运行 `scripts/rnd/status.sh`，查看最近检查和审查指纹是否仍有效。
2. 读取 `docs/rnd/TASK_LEDGER.md`、`docs/rnd/ISSUE_LEDGER.md`、`docs/architecture/PRODUCTION_LOOP_LEDGER.md`。
3. 列出 Open PR。不要读取 `.env`。
4. 用简体中文报告：已完成、进行中、阻塞、下一项、是否暂停。
