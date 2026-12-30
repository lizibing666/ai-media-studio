# AI Media Studio Agent 说明

本仓库的内容生产职责仍在 `agents/`，那里不是编排框架。日常研发角色在 `.cursor/agents/`。

## 每次开始

0. **Cursor Cloud（Linux）**：`scripts/rnd/cloud-bootstrap.sh`（幂等；Dashboard 未绑定 environment.json 时必跑）。
1. 读 `docs/rnd/LOOP.md`。用 `scripts/rnd/rnd-state.sh show` 或 `scripts/rnd/status.sh` 读取共享开关和任务；`paused` 时不选新任务。调度前设置 `RND_AGENT_ID`，或使用 Cloud Agent 会话标识 `CURSOR_CONVERSATION_ID`。
2. 任务状态和授权以 `origin/rnd-state` 为准。`docs/rnd/TASK_LEDGER.md` 是镜像。再读 `docs/rnd/STATUS.md` 和 `.cursor/rules/`。
3. 先运行 `scripts/rnd/pack-review-zip.sh --prepare --task <任务编号>`，确认审查包流程可用并记下打包命令。
4. 不读取 `.env`。

## 闭环

完整顺序和分支同步方式见 `docs/rnd/LOOP.md`。独立审查见 `docs/rnd/CODEX_REVIEW.md`：开发 Agent 与审查 Agent 必须分离，审查使用独立上下文，不通过则整改后再独立复审。Codex 与 DeepSeek 审查调用当前暂停。整改时回到提交和检查步骤后重新送审。

普通已授权任务完成后继续推进。需要产品授权、架构变更、正式库迁移、付费调用或发布时暂停。

提交代码时不要在命令行里引用 `.env` 文件名或供应商域名，仓库 Hook 会把这类引用当作访问而拒绝。

## 角色

- 项目经理：`.cursor/agents/project-manager.md`
- 前端：`.cursor/agents/frontend.md`
- 后端：`.cursor/agents/backend.md`
- 测试：`.cursor/agents/test-engineer.md`
- 代码审查：`.cursor/agents/code-reviewer.md`
- 独立审查：`.cursor/agents/independent-reviewer.md`

开发者不能自行充当独立审查者。并行开发遵守 `docs/rnd/WORKTREES.md` 的文件所有权规则。

## 常用命令

```bash
scripts/rnd/status.sh
scripts/rnd/next-task.sh
scripts/rnd/dispatch-plan.sh
scripts/rnd/agent-handoff.sh plan
scripts/rnd/run-checks.sh --all
scripts/rnd/pack-review-zip.sh --prepare --task <编号>
scripts/rnd/record-review.sh fingerprint
scripts/rnd/record-review.sh import <结论文件>
scripts/rnd/record-review.sh verify
scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py
scripts/rnd/prepare-pr.sh --task <编号>
scripts/rnd/pr-pipeline.sh monitor-ci --branch <分支>
scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>
scripts/rnd/bootstrap-from-git.sh
scripts/rnd/inspect.sh
scripts/rnd/rnd-state.sh show
scripts/rnd/invoke-ai-review.sh validate
scripts/rnd/ledger.sh --help
scripts/rnd/set-control.sh init-paused --owner-authorization "所有者授权说明"
scripts/rnd/set-control.sh pause "原因"
scripts/rnd/set-control.sh resume --owner-authorization "所有者授权说明"
```
