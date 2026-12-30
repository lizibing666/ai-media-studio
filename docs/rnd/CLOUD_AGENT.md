# Cursor Cloud Agent 运行约定

修订：2026-12-30。云端执行平台仅为 **Cursor Cloud Agents**。流程见 `docs/rnd/LOOP.md`。

## 环境

- 个人环境若 Dashboard 的 `environmentJsonPath` 为 null，以仓库 `.cursor/environment.json` 为准或手动执行 `scripts/rnd/cloud-bootstrap.sh`（幂等）。
- `.cursor/environment.json` 只有 `install`，内容即 `cloud-bootstrap.sh`：apt 依赖、Docker 组/`setfacl`、socket 就绪、`setup-worktree.sh`。快照恢复后如 Docker 不可用，再跑一次 `cloud-bootstrap.sh`。
- 隔离测试库不在 Build 里常驻。检查时由 `scripts/rnd/with-isolated-test-db.sh` 按需启动临时 PostgreSQL。详见 `docs/TECHNICAL_ARCHITECTURE.md`。

## 重启后恢复状态

| 来源 | 内容 |
| --- | --- |
| `origin/rnd-state` | 权威开关、任务状态与授权、活动任务、租约、重试、日计数、DeepSeek 用量、审查结论 |
| `docs/rnd/TASK_LEDGER.md` | 任务说明镜像。权威状态和授权在 `origin/rnd-state`；状态和授权列不计入指纹 |
| `docs/rnd/STATUS.md` | 自动刷新摘要 |
| `docs/rnd/ISSUE_LEDGER.md`、`DECISIONS.md`、`DELIVERY_REPORT.md` | 问题、决策、交付 |
| `docs/rnd/CONTROL.md` | 开关说明，不是权威状态 |

重启后先运行：

```bash
scripts/rnd/bootstrap-from-git.sh
scripts/rnd/status.sh
```

`bootstrap-from-git.sh` 在 `progress.sh boot` 退出码非 0 时以同一退出码结束。`paused` 时退出码 3，不把 dispatch 写成下一步。不得把该退出码 3 当成只读成功。`paused` 时总控改跑独立只读巡检 `scripts/rnd/inspect.sh`：不执行 boot 或 bootstrap，直接读取开关、活动任务、开放 PR、CI 和遗留任务后停止。

以下目录在 `tmp/` 下，可能为空：

- `tmp/rnd-state/review.json` — 用 `record-review.sh import` 或 `progress.sh recover-review` 重新导入
- `tmp/rnd-logs/latest.json` — 用 `run-checks.sh --all` 重新检查
- `tmp/review-packages/` — 用 `pack-review-zip.sh` 重新打包

`rnd-state` 是 orphan 分支，只存 `state.json`。远程首次创建须用 `scripts/rnd/set-control.sh init-paused`（保持 `paused`）或 `resume`（`running`），均需 `--owner-authorization`；不要手工 push，也不要创建该分支以外的镜像文件。

## PR 与 CI

```bash
scripts/rnd/prepare-pr.sh --task <编号>
scripts/rnd/pr-pipeline.sh create-or-update --task <编号>
scripts/rnd/pr-pipeline.sh monitor-ci --branch <分支>
scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>
```

`create-or-update` 已实现创建或更新 PR，`paused` 时拒绝。`merge-if-ready` 默认 dry-run，并打印 `expected_head_sha`。平台合并必须绑定该 SHA。Cloud Agent Hook 会拒绝直接 `gh pr merge`。

总控在 `running` 时先运行 `scripts/rnd/dispatch-plan.sh` 取得派发计划与 `spawn` 合同，再 `scripts/rnd/agent-handoff.sh plan`，然后 `dispatch.sh once`。`dispatch-plan.sh` 与 `agent-handoff.sh plan` 不创建 Cloud Agent，不 `resume`，不写共享状态。`paused` 时退出码 3。

平台侧创建 Cloud Agent 后，总控执行：

```bash
scripts/rnd/agent-handoff.sh record-spawn --role <developer|independent-reviewer|coordinator> --agent-id <id> --task <编号>
scripts/rnd/agent-handoff.sh collect --role <角色> --agent-id <id> --result-file <json>
scripts/rnd/agent-handoff.sh next
scripts/rnd/agent-handoff.sh heartbeat
scripts/rnd/agent-handoff.sh timeout-recover
```

`record-spawn` 与审查 `collect` 要求审查者 ID 不得等于已登记开发者、`last_result` 中的开发者 ID，以及实际担任开发者的活动任务 owner。`collect` 必须先有对应 `record-spawn`，且 `role`、`agent_id` 与当前登记一致。审查 `approved` 时必须提供 `head`，以及指纹或结论文件路径。`collect` 回收 `head`、`branch`、`pr`、`conclusion`、`ci`、`error`。`timeout-recover` 在可续跑时清除已登记 spawn，避免 `next` 继续等待失联 Agent。`next` 按回收结果给出独立审查、整改复审、PR/CI/`merge-if-ready` 或台账结清。仓库脚本不能调用 Cursor 平台 CreateAgent。`paused` 时写入类子命令拒绝。

## 可选 AI 审查辅助

独立审查默认走 Cursor 独立审查 Agent，使用独立上下文，见 `docs/rnd/CODEX_REVIEW.md`。Codex 与 DeepSeek 审查调用当前暂停。`scripts/rnd/invoke-ai-review.sh validate` 默认关闭，只读取进程环境中的审查开关变量，不读取仓库密钥文件。本阶段不执行 `invoke-ai-review.sh run`。
