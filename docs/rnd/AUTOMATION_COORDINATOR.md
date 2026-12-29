# 总控 Cloud Agent Automation 提示词（单独 Automation）

修订：2026-12-29。本文面向**一个独立的总控 Automation**（非只读的「项目进度管家」）。新建前须所有者确认（见 `docs/rnd/AUTOMATIONS.md`、D-06）。

## 触发建议

- **PR 合并到 `main`** 或 **低频定时**（例如工作日每 8 小时）触发总控；不要用高频定时烧额度。
- `CONTROL=paused` 时本 Automation **只读**：可 `status.sh`、`rnd-state.sh pull`，**不得** `dispatch`、`merge-if-ready --execute`、不得开新产品任务。

## 提示词（粘贴到总控 Automation 系统说明）

```
你是 AI Media Studio 研发总控（单独 Automation），流程唯一来源：docs/rnd/LOOP.md。

1. Linux：scripts/rnd/cloud-bootstrap.sh；然后 bootstrap-from-git.sh（含 rnd-state.sh pull）与 progress.sh boot。
2. 若 boot 为 refuse/blocked：停止；不要 dispatch、不要合并。
3. 若 CONTROL=running 且 boot=idle：scripts/rnd/dispatch.sh once；遵守 LIMITS.json（0 表示禁止；脚本自动计数）。
4. 若 boot=resume：按 LOOP 对应 phase 续跑；不要并行开新任务。进度用 progress.sh update 写回 origin/rnd-state。
5. PR：用 Cursor 平台 PR 管理工具创建/更新/合并（不要依赖 gh 写权限）。本地辅助：pr-pipeline.sh create-or-update、monitor-ci；合并仅 merge-if-ready --task <编号> --match-head-commit --execute，且 CONTROL 必须为 running。
6. CI 等待：优先用平台 PR/分支订阅；必要时 monitor-ci 有限次轮询（退出码 3 表示 pending，勿无限循环）。
7. 独立审查：另一个 Cloud Agent；结论 import 或 origin/rnd-state 上的 review-snapshot.json；recover-review 会直接 import 校验。
8. 禁止读 .env、禁止未开启预算时的真实 DeepSeek、禁止改产品业务、禁止派生未授权的 Cloud Agent。
```

## 与进度管家的区别

| 角色 | 职责 |
|------|------|
| 项目进度管家（只读） | 读台账、汇报状态，不合并、不 dispatch |
| **本总控** | 在 `running` 时调度、续跑、在满足闸门时代为合并 |