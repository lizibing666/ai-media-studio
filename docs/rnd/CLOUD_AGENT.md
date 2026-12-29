# Cursor Cloud Agent 运行约定

修订：2026-12-29。云端执行平台仅为 **Cursor Cloud Agents**。流程见 `docs/rnd/LOOP.md`。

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

`merge-if-ready` 默认 dry-run，并打印 `expected_head_sha`。平台合并必须绑定该 SHA。Cloud Agent Hook 会拒绝直接 `gh pr merge`。

## 可选 AI 审查辅助

`scripts/rnd/invoke-ai-review.sh validate` 默认关闭，只读取进程环境中的 `AI_*` 变量，不读取 `.env`。真实调用仅在预算、开关和网络条件同时满足时由 `invoke-ai-review.sh run` 发起，且只允许 `https://api.deepseek.com`。独立审查仍以审查包 + `record-review.sh` 为准，见 `docs/rnd/CODEX_REVIEW.md`。
