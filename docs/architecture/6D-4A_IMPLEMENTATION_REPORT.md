# 6D-4A 实施报告

日期：2026-12-18。基线 HEAD：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。本轮没有 commit，没有 reset、clean、stash 或 checkout。

合同以 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` 第 1 节为准。4B 没有编码。没有接入模型或 Agent。没有新迁移。`workflow_locks.py` 没有修改，SHA-256 仍是 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。4C 与 R3 的文件没有在本轮改写。

## 行为

`retry_step_run` 先按工作区、实例、步骤和幂等键做只读查找，这个查找发生在 `_lock_execution` 之前。

- 找到的行是父行的直接后继：提交这次只读事务，返回 `created=false`。路由写 200。已关闭实例和已归档项目也走这里，不插入。
- 找到的行不是直接后继：409 `workflow_step_run_conflict`，不返回该行。父行自己的键、更早的键和跳跃键都在这里。
- 没有这把键才进入写入。写入和 `session.commit()` 都在函数返回之前完成。`get_db()` 之后只可能提交一个已经没有业务写入的事务。

直接后继必须同时满足：同一工作区、实例和步骤，`attempt_number` 等于父行加 1，`trigger` 为 `retry`，键等于请求键，且不是父行自己。

没有键时：

| 实例 | 结果 |
| --- | --- |
| `failed`，最新行仍是这条失败父行 | 201。插入 `pending` / `retry`，同一事务把实例改回 `running` |
| `running`，最新行仍是这条失败父行，且该步骤没有活动 attempt | 201。实例保持 `running` |
| `succeeded` 或 `cancelled` | 422 `workflow_instance_closed` |
| `draft` | 422 `workflow_step_run_transition`。不把 draft 说成已关闭 |
| 最新行已经不是这条父行 | 422 `workflow_step_run_transition` |

`_lock_execution` 抛出归档错误时，服务在 `workflow_write` 回滚之前用同一次事务再读四元组。读到直接后继就回滚锁并返回 200；没有后继就返回原来的归档错误。没有改锁模块。

成功和失败仍按 URL 中的 run id、`workspace_id` 和 `status = 'running'` 更新。旧 attempt 的迟到成功、失败不会改到新行，也不会把成果插到新行上。

## 约束名、40001 和隔离级别

进入写入前执行 `SHOW transaction_isolation`。不是 `read committed` 就返回 500 `isolation_level_unsupported`，不写行，也不重试。没有执行 `SET TRANSACTION`，也没有改 `session.py` 的 engine。

`23505` 只认 psycopg `diag.constraint_name`，不用错误文本猜测：

| 约束名 | 处理 |
| --- | --- |
| `uq_workflow_step_runs_idempotency` | 确认回滚后，新开只读事务。直接后继则 200，否则 409。只读事务不插入 |
| `uq_workflow_step_runs_attempt` | 409 `workflow_step_run_attempt_conflict`。不回查成 200 |
| `uq_workflow_step_runs_one_active` | 409 `workflow_step_run_active_conflict`。不回查成 200 |
| 其它名称，或没有名称 | 500 `database_constraint`。不回查成 200 |

`55P03` 仍是 409 `lock_timeout`，不重试，不做补偿读取。

只有 SQLSTATE 正好是 `40001`、这次 `commit()` 没有成功、并且 `rollback()` 已返回时，才用同一把键再写一次，并包含第二次提交。第二次仍是确认过的 `40001`，返回 409 `serialization_failure`。连接中断、没有 `40001`，或 `rollback()` 自己失败，返回 500 `uncertain_commit`，同一次请求不再写。

领取路径仍把活动、尝试号和幂等冲突映射成原来的 409 文案。OI-49 因此保持未解决。

## 测试

隔离库由 `workflow_pg` 启动，镜像 `postgres:16.16-alpine3.25`。`postgres -V` 为 `postgres (PostgreSQL) 16.16`。夹具对 `select version()` 断言包含 `PostgreSQL 16.16`，并且不连接工作室库、不跑 Alembic。`test_isolated_postgres_is_read_committed` 断言 `SHOW transaction_isolation` 为 `read committed`。

`apps/api/.venv/bin/pytest tests/test_workflow_step_runs.py tests/test_b2_scope.py`：48 passed，1 条既有的 Starlette httpx 弃用警告。其中执行文件 44 条，范围检查 4 条。范围检查确认没有新迁移，锁顺序文件未被改写。

并发和事务用例都打在这套 PostgreSQL 上：

- 同一幂等键连续重放：第二次 `created=false`，id 不变，仍是两行。
- 同一幂等键两个 Session：一个 `created=true`，一个 `created=false`，id 相同，活动 attempt 为 1，实例为 `running`。
- 两把不同新键：一方 201，另一方 `StepRunTransitionError`，只插入胜者那一行。
- 旧 attempt 仍在 `running` 时与重试并发：失败后可以出现一条新的 pending；成功则拒绝重试，只保留一条 succeeded。
- 新 attempt 已经运行后，旧成功对上新失败、旧失败对上新成功、旧成功对上新成功、旧失败对上新失败。旧行终态和原文案不变，成果只挂在新 attempt 上。
- `failed` 实例重试回到 `running`。`running` 实例重试后仍是 `running`。
- `succeeded` 和 `cancelled` 的同键重放为 200，新键为 `WorkflowInstanceClosedError`。
- `draft` 新键为 `StepRunTransitionError`，不插入。
- 归档项目的同键重放为 200，新键为 `WorkflowProjectArchivedError`，不插入。
- 幂等唯一约束：真实 `23505` 之后在新事务读到已提交的直接后继，不留下额外行。父行键的同一种冲突返回 409，不当成 200。
- 尝试号唯一约束和活动 attempt 唯一约束分别返回对应的 409，行数回到冲突前。
- 没有约束名的 `23505` 返回 `UnknownConstraintError`，不回查成 200。
- 确认过的 `40001` 重试一次后提交成功，只有一行新 attempt。连续两次确认过的 `40001` 为 `SerializationConflictError`，没有新行。
- 提交没有 `40001`，以及 `40001` 之后 `rollback()` 失败：都只写了一次，库中没有新 attempt。
- 实例从 `failed` 改回 `running` 的更新影响 0 行时，整笔回滚，没有孤儿 attempt，实例仍是 `failed`，活动数为 0。
- 项目锁被占用时，重试约 2 秒后得到 `StepRunLockTimeoutError`，不插入。

`READ COMMITTED` 不会自然产生 `40001`。40001、不确定提交和回滚失败是在真实 Session 上替换 `commit()` 或 `rollback()`，让驱动异常带上或不带上 SQLSTATE；插入和回滚仍发生在这套 PostgreSQL 里。并发用例没有替换数据库。

幂等约束那一条为了让 PostgreSQL 只报告 `uq_workflow_step_runs_idempotency`，在 flush 前把即将插入的尝试号改成一个不冲突的值。已提交的直接后继仍是原来的尝试号。缺少约束名的那一条，是在真实 flush 之后抛出没有 `constraint_name` 的 `23505`，因为数据库自己的唯一冲突都会带上名称。

路由：首次重试 201，同键再调 200，父行键 409 `workflow_step_run_conflict`。

## 开放事项

关闭：OI-02、OI-23、OI-24。证据在上面的双 Session 和路由用例里。

保持未解决：

- OI-04。取消没有服务和路由。本轮禁止做 4B。
- OI-05。人工恢复和自动超时都没有实现。租约、心跳、崩溃检测也没有。
- OI-41 仍是部分解决。本轮没有改前端。
- OI-08 仍是部分解决。重试锁超时已有用例，领取锁超时还没有。
- OI-22、OI-25 仍开着。
- OI-26 仍开着。重试侧的孤儿 attempt 已回滚，领取侧 `draft -> running` 失败还没有同样的测试。
- OI-49 仍开着。领取和成果版本冲突仍共用原来的 409 文案。

未关闭计数：P0 为 0，P1 为 2，P2 为 27，P3 为 9。

## 本轮没有做

4B 取消和人工恢复、真实模型、Agent、新迁移、锁模块修改、R3 前端、4C 提示词读取的再次改写。
