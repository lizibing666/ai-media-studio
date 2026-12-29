# Cursor Cloud Agent 运行约定

修订：2026-12-29。云端执行平台仅为 **Cursor Cloud Agents**，不迁移到 Codex Cloud。

## 环境

- 个人环境若 Dashboard 的 `environmentJsonPath` 为 null，**以仓库为准或手动执行** `scripts/rnd/cloud-bootstrap.sh`（幂等）。
- `.cursor/environment.json` 的 `install` 即 `cloud-bootstrap.sh`：apt 依赖、Docker 组/`setfacl`、socket 就绪、`setup-worktree.sh`。
- 隔离测试库：不在 Build 里常驻数据库。`start` 会启动 `dockerd` 并配置本机 socket，供 `scripts/rnd/with-isolated-test-db.sh` 与 `apps/api/tests/conftest.py` 中的 `workflow_pg` 夹具调用 `docker`。详见 `docs/TECHNICAL_ARCHITECTURE.md` 的 Cloud 小节。

## 重启后恢复状态

权威来源是 **已提交的 Git 台账**，不依赖本机磁盘缓存：

| 来源 | 内容 |
| --- | --- |
| `docs/rnd/CONTROL.md` | 暂停 / 运行 |
| `docs/rnd/TASK_LEDGER.md` | 任务状态与授权 |
| `docs/rnd/STATUS.md` | 自动刷新摘要 |
| `docs/rnd/ISSUE_LEDGER.md`、`DECISIONS.md`、`DELIVERY_REPORT.md` | 问题、决策、交付 |

重启后先运行：

```bash
scripts/rnd/bootstrap-from-git.sh
scripts/rnd/status.sh
```

以下目录在 `tmp/` 下，**可能为空**，需要按 `docs/rnd/LOOP.md` 重做：

- `tmp/rnd-state/review.json` — 用 `record-review.sh import` 重新导入审查结论
- `tmp/rnd-logs/latest.json` — 用 `run-checks.sh --all` 重新检查
- `tmp/review-packages/` — 用 `pack-review-zip.sh` 重新打包

## PR 与 CI

```bash
scripts/rnd/prepare-pr.sh --task <编号>
scripts/rnd/pr-pipeline.sh create-or-update --title "..." 
scripts/rnd/pr-pipeline.sh monitor-ci --branch <分支>
scripts/rnd/pr-pipeline.sh merge-if-ready --pr <编号>   # 默认 dry-run
```

`merge-if-ready` 默认只打印拟执行的 `gh pr merge`；Cloud Agent Hook 会拒绝 Agent 自行合并。项目所有者在闸门和 CI 都通过后，可在外部环境使用 `--execute`（仍须遵守仓库策略）。

## 可选 AI 审查辅助

`scripts/rnd/invoke-ai-review.sh` 默认关闭，只读取进程环境中的 `AI_*` 变量，**不读取 `.env`**，**不发起付费调用**。独立审查仍以审查包 + `record-review.sh` 为准，见 `docs/rnd/CODEX_REVIEW.md`。