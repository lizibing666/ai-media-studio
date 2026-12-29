# Worktree 与文件所有权

修订：2026-12-29。

## 创建

```bash
scripts/rnd/worktree-add.sh feat/example --owner frontend --paths apps/web/src/views --start HEAD
```

- 只创建新分支。分支名必须是 `前缀/名称`，只含小写字母、数字、`.`、`_`、`-`，符合 `git check-ref-format`，且本地和 `origin` 上都不存在。
- `--owner` 和 `--paths` 必填。路径是仓库相对文件或目录，不接受通配符。
- 默认起点是 `origin/main`。起点中没有 `scripts/rnd/setup-worktree.sh` 时拒绝创建。`--skip-setup` 跳过依赖安装。
- `.cursor/worktrees.json` 使用命令数组 `bash scripts/rnd/setup-worktree.sh`。安装只准备虚拟环境和 npm 依赖，不复制 `.env`，不迁移数据库。

## 并行文件所有权

1. 每个可修改的文件或目录在同一时刻只属于一个 worktree 的所有者。路径相同或存在包含关系即视为冲突，脚本拒绝创建。
2. 登记表保存在 git 公共目录的 `rnd-ownership.json`，不进入提交。worktree 被移除后，其登记自动失效。
3. 共享路径一次只能由一个所有者持有：`AGENTS.md`、`docs/rnd`、`docs/TECHNICAL_ARCHITECTURE.md`、`packages/shared`、`.github`、`.cursor`、`scripts/rnd`、`apps/api/alembic`、`apps/api/app/models`。
4. 前端只持有 `apps/web` 下的文件，后端只持有 `apps/api` 下的文件。跨端接口先确定共享契约的唯一所有者，再并行开发。
5. 提交前在 worktree 内运行 `scripts/rnd/worktree-ownership.sh --check`。修改了未登记路径时退出码为 3。
   - 例外：每个 worktree 都可以在自己的分支上更新四份豁免状态台账 `docs/rnd/STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`、`ISSUE_LEDGER.md`，只写本任务相关条目。
   - 前一个分支合并后，后一个分支用 `git merge origin/main` 同步，状态台账冲突时保留两边的条目，再重新运行 `ledger.sh refresh-status`。
   - `docs/rnd` 中的 `CONTROL.md`、`DECISIONS.md` 和其他流程说明仍按上面的独占规则处理。
   - 权威暂停开关在 `origin/rnd-state`，对所有读取该共享状态的 Agent 生效。`CONTROL.md` 只保留说明。
6. 在同一 checkout 内并行的子 Agent 不经过登记表，由项目经理按同样规则分配互不重叠的文件。测试 Agent 和审查角色不修改业务代码。

这是协作约束，不是文件系统权限隔离。
