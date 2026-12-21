# 6D-4 实施计划：工作流可靠性与安全加固

状态：4A、4C 已依据 `docs/architecture/6D-4A_4C_CONSOLIDATED_INDEPENDENT_AUDIT.md` 正式验收。4B 的人工取消与人工恢复已于 2026-12-21 依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 正式验收。自动超时、租约、心跳和 worker 失联仍待架构决策，不在任何已验收批次内。各节合同不因实现或验收而放宽。

日期：2026-12-18。修订依据：`docs/architecture/6D-3_6D-4_INDEPENDENT_AUDIT.md` 的 O-4A-1、O-4A-2、O-4B-1、O-4B-2、O-4C-1，以及 `docs/architecture/6D-3C_R3_6D-4_FINAL_ADMISSION_AUDIT.md` 的 P2-03、P2-04、P2-05、P3-02。

本阶段不做真实模型调用、Agent 自动执行、自动发布、队列、供应商表、`ai_invocations`、第八张表、`VideoTask` 改造或工作室库迁移。不修改 `workflow_locks.py`。

## 0. 锁顺序结论

取消、人工恢复和重试都从现有 `_lock_execution` 进入。顺序是：先不加锁地读出项目、选题和模板 id，然后 `lock_project`、`lock_content_idea`、`lock_workflow_definition`，再 `lock_instance_chain`，最后把该实例的 step run 按 id 升序交给 `lock_step_runs`。

可以跳过某一级，不能在锁了更后的资源之后再锁一个新的更前资源。新插入的 attempt 在插入前不存在，不能预先锁它。插入发生在旧行已经终态、实例锁仍持有的时候。

因此：

- 不先锁 step run 再回头锁实例或项目。
- 不在恢复事务里锁另一个项目。
- 4A、4B 继续调用 `workflow_write`。`workflow_write` 回滚失败会盖住原异常（OI-43）。那是锁模块里的既有边界，本阶段不改 `workflow_locks.py`。
- 锁等待仍是现有的 2 秒。`55P03` 继续映射为 HTTP 409，`code` 为 `lock_timeout`。这是可重试冲突，不是幂等回放。服务端不为同一次请求循环重试。

4C 不获取业务行锁，也不进入 `workflow_write`。

## 1. 4A 重试幂等

领取和重试不是同一种回放。领取合同不变：活动行的键相同就返回该行，路由仍是 201；键不同返回 409。下面只约束 `POST /api/v1/workflow-step-runs/{run_id}/retry`。

### 1.1 键的归属

幂等键的作用域是一行 attempt，不是“同一步骤上的任意一行”。

| 项 | 合同 |
| --- | --- |
| 作用域 | `workspace_id + workflow_instance_id + workflow_step_id + idempotency_key` |
| 持久化位置 | 现有列 `workflow_step_runs.idempotency_key` |
| 数据库约束 | 已有 `uq_workflow_step_runs_idempotency`。另外仍用 `uq_workflow_step_runs_attempt` 和部分唯一索引 `uq_workflow_step_runs_one_active` |
| 迁移 | 4A 不需要新迁移。现有唯一约束已经能拒绝同一作用域的第二行。服务层不能只靠先查再插 |

键相等只说明“这四元组已经有一行”。它不说明这一行就是本次重试的回放结果。回放还要满足直接后继规则。

直接后继必须同时满足：

1. 与 URL 里的父行属于同一工作区、同一实例、同一步骤。
2. `attempt_number == parent.attempt_number + 1`。
3. `trigger == 'retry'`。
4. `idempotency_key` 等于本次请求体里的键。
5. 这一行不是父行自己，也不是更早的 attempt，也不是跳过父行的更后 attempt。

父行自己的键、更早 attempt 的键、同一步骤上另一把键对应的行、`attempt_number > parent.attempt_number + 1` 的行，全部是 409，不能当成 200。

现有表没有 `parent_attempt_id`。4A 不为此加列。直接后继用“同一步骤、尝试号相邻、`trigger = retry`、键等于请求键”表达。这四条在服务层判定；唯一约束负责不让同一把键插入第二行。不能用模糊查询把同一步骤的其他行当成这把键的回放。

### 1.2 请求参数是否要一致

当前重试体只有 `idempotency_key`。路径里的 `run_id` 是父行。没有成果正文、模型参数或其他可比较字段。

因此“参数一致”在本批就是：键相等，并且路径中的 `run_id` 就是这行直接后继的父行。键相等但父行对不上，返回 409，不返回那一行。以后如果重试体增加字段，字段不一致也是 409，不能静默回放。本批不增加这些字段。

### 1.3 API 与数据库终态

响应体继续用现有 `StepRunResponse`，不另加包装。状态码区分新建和回放。服务返回 `created` 或 `replayed`，路由按结果写 201 或 200。现在路由把重试写死为 201，实现时要改掉。领取路由保持 201。

| 请求 | HTTP | 响应体 | 数据库终态 |
| --- | --- | --- | --- |
| 键等于 URL 父行自己的键 | 409 `workflow_step_run_conflict` | 错误体，不返回 attempt | 不插入，父行不变 |
| 键属于同一步骤更早的 attempt，或属于 `attempt_number > parent + 1` 的行，或属于 `trigger` 不是 `retry` 的行 | 409 `workflow_step_run_conflict` | 错误体 | 不插入，已有行不变 |
| 键属于该父行的直接后继 | 200 | 该后继的 `StepRunResponse`，id 不变 | 不插入第二行 |
| 没有这把键，且该步骤最新行仍是这个 `failed` 父行 | 201 | 新建 attempt | 新增一行：`attempt_number = parent + 1`，`trigger = retry`，`status = pending`，键为请求键。实例若是 `failed`，同一事务改回 `running` |
| 没有这把键，但最新行已经不是这个失败父行 | 422 `workflow_step_run_transition` | 错误体 | 不插入。不得返回另一把键的那一行 |
| 锁等待超过 2 秒 | 409 `lock_timeout` | 错误体 | 本请求不插入。对方事务若已提交，其行保留；若对方回滚，则没有新行 |

`succeeded` 或 `cancelled` 的显式重跑不在本批。那是 OI-06。

### 1.4 同一把新键的并发

两个请求使用同一把新键 `K2`，父行是失败的 attempt 1，键为 `K1`。

```mermaid
sequenceDiagram
  participant A as 请求 A
  participant B as 请求 B
  participant DB as PostgreSQL
  A->>DB: _lock_execution
  B->>DB: _lock_execution，等待 A 的行锁
  A->>DB: 按四元组查找 K2，没有行
  A->>DB: 确认最新行仍是失败父行
  A->>DB: 插入 K2 的直接后继并提交
  A-->>A: 201
  DB-->>B: 获得行锁
  B->>DB: 按四元组查找 K2
  B->>DB: 该行是父行的直接后继
  B-->>B: 200，返回这一行，不插入
```

若两边都通过了应用层检查并都去插入，后插入的一方触发 `uq_workflow_step_runs_idempotency`。处理顺序固定为：

1. `IntegrityError` 使当前 PostgreSQL 事务失败。
2. `workflow_write` 回滚。回滚完成前不得再查询。失败事务上的查询会得到 `InFailedSqlTransaction`，不能拿来做回放。
3. 回滚之后新开一个只读事务，按四元组读取已有行。
4. 读到的行是本次父行的直接后继：返回它，路由 200。
5. 读到的行是父行、更早行或其他键的行：409。
6. 没有读到行：409。补偿读取本身不再插入。

锁超时发生在补偿读取之前。等到 2 秒仍拿不到锁时，映射 409 `lock_timeout`，不做补偿读取。客户端可以用同一把键再请求一次。那次请求若看到胜者已提交的直接后继，得到 200；若胜者已回滚且父行仍是最新失败行，得到 201。

### 1.7 已关闭实例和已归档项目

只读回放和写入创建是两条路径。已有键的重放只读取那一行，不插入、不更新、不把实例从关闭状态改开。当前状态变化不能让这次重放再去创建 attempt。

顺序：

1. 在调用会因归档而拒绝的 `_lock_execution` 之前，按四元组做一次只读查找。不修改 `workflow_locks.py`。`lock_project` 和 `lock_content_idea` 仍会在归档时抛出既有错误，重放路径不靠改锁模块绕过它们。
2. 找到的行是 URL 父行的直接后继：返回 200 和该行。实例已经是 `succeeded`、`failed` 或 `cancelled` 时仍然返回。项目或选题已经归档时仍然返回。这是读取原结果，不是新的业务写入。
3. 找到的行不是直接后继：返回 409，不返回那一行的正文，也不插入。归档或实例关闭不把这条改成 422，也不改成创建。
4. 没有这把键：进入写入路径，调用 `_lock_execution`。归档项目返回现有 422 `project_archived`，归档选题返回 422 `content_idea_archived`。实例已是 `succeeded` 或 `cancelled` 时返回 422 `workflow_instance_closed`，不插入。`failed` 和 `draft` 都不是这里的“已关闭”；没有键时是否创建，以 1.9 为准。
5. 写入路径拿到锁之后再按四元组读一次。此时若另一事务已经提交了直接后继，改为 200，不插入。若 `_lock_execution` 先抛出归档错误，在回滚前用同一次事务再读四元组：读到直接后继就按第 2 步返回 200 并回滚锁；仍然没有直接后继，就把归档错误返回给客户端。

因此：已关闭实例上的同键重放是 200；已归档项目上的同键重放是 200；这两处的新键请求分别是 422 `workflow_instance_closed` 和 422 `project_archived` 或 `content_idea_archived`。重放不会因为实例随后成功或项目随后归档而变成一次新的执行。

### 1.8 隔离级别和 SQLSTATE 40001

4A 依赖 PostgreSQL 的默认隔离级别 `READ COMMITTED`。`apps/api/app/db/session.py` 的 engine 不设置别的隔离级别，实现时也不要改成 `REPEATABLE READ` 或 `SERIALIZABLE`。

在 `READ COMMITTED` 下，行锁把同一父行上的两个重试串成先后。后到的事务在对方提交后能看到已提交的行。唯一约束是最后一道防线。冲突后的补偿读取必须是回滚之后的新事务，这样才看得见胜者提交的行。

`40001`（`serialization_failure`）不是 `READ COMMITTED` 的常规结果。处理它的位置必须包住本次写入的提交，并且发生在 HTTP 响应构造之前。现在的 `get_db()` 在端点返回之后才 `session.commit()`，响应已经离开服务端，那个提交点既不能重试，也不能把结果改成 409。4A 不能把重试放在那里。

4A 的重试边界：

1. 进入写入前执行 `SHOW transaction_isolation`。结果必须是 `read committed`。不是这个值就返回 500 `isolation_level_unsupported`，不写行，也不套用下面的重试。不执行 `SET TRANSACTION ISOLATION LEVEL`，也不改 `session.py` 里的 engine。部署把默认隔离级别改掉时，请求失败而不是悄悄换规则。
2. 同一次请求里的业务写入和 `session.commit()` 都在这个边界内完成。成功提交之后，端点才构造 200 或 201。`get_db()` 后面那次提交不得再带有未提交的业务写入；它只能遇到一个已经结束的事务。
3. 只有同时满足下面三条，才允许用同一把幂等键自动再做一次：异常的 SQLSTATE 是 `40001`；这次提交没有成功；失败事务的 `rollback()` 已经返回，连接上的事务状态不再是未知。自动重试最多一次，仍然使用客户端原来的键，并包含它自己的提交。
4. 提交结果不确定时不得自动重放。连接中断、驱动没有给出 `40001`、提交应答丢失，或者 `rollback()` 自己失败，都算不确定。同一次请求在这里停止，返回 500，不插入，也不再发一次写入。客户端之后可以另起一个 HTTP 请求，仍用同一把键。那是新请求：先按 1.7 做只读查找，找到直接后继就 200；找不到才进入写入。这不是服务端对不确定提交的盲放。
5. 那一次自动重试若再次得到 `40001`，并且回滚同样已经确认、提交仍未成功，返回 409 `serialization_failure`。不得进行第三次，不得换一把新键。

`23505` 不能只看 SQLSTATE。实现必须读取驱动诊断里的约束名（psycopg 的 `diag.constraint_name`）。读不到约束名时，回滚已确认的失败事务，返回 500，不做只读回查，也不把任何已有行当成 200。

不是所有数据库异常都变成 409：

| 条件 | 处理 |
| --- | --- |
| `23505` 且约束名正好是 `uq_workflow_step_runs_idempotency` | 先确认当前事务已回滚，再新开只读事务，按四元组决定 200 或 409。只读事务不插入 |
| `23505` 且约束名是 `uq_workflow_step_runs_attempt` | 回滚。409 `workflow_step_run_attempt_conflict`。不把冲突行当成幂等成功 |
| `23505` 且约束名是 `uq_workflow_step_runs_one_active` | 回滚。409 `workflow_step_run_active_conflict`。不把冲突行当成幂等成功 |
| 其它约束名的 `23505` | 回滚。500。不得只读回查后返回 200 |
| `55P03` | 409 `lock_timeout`。服务端不重试，不做补偿读取 |
| `40001`，提交未成功且回滚已确认 | 同一把键最多自动再试 1 次；第二次仍如此则 409 `serialization_failure` |
| `40001` 但提交结果不确定，或回滚没有成功 | 500。同一次请求不重放 |
| 归档、`succeeded` / `cancelled`、状态不允许 | 保持现有 422，不重试 |
| 其它数据库错误 | 500，不重试，不改写成 409 |

### 1.5 两把不同键的并发

请求 A 使用新键 `K2`。请求 B 使用另一把新键 `K3`。父行键是 `K1`。

```mermaid
sequenceDiagram
  participant A as 请求 A / K2
  participant B as 请求 B / K3
  participant DB as PostgreSQL
  A->>DB: 获得 _lock_execution
  B->>DB: 等待同一组行锁
  A->>DB: K2 不存在，父行仍是最新失败行
  A->>DB: 插入 K2 的直接后继并提交
  A-->>A: 201
  DB-->>B: 获得行锁
  B->>DB: K3 不存在
  B->>DB: 最新行已经是 K2 的后继，不再是失败父行
  B-->>B: 422，不返回 K2 那一行
```

若 B 提交的是父行键 `K1`，查找命中父行，返回 409，同样不返回 K2 的行。

### 1.6 事务边界

查找、插入和实例从 `failed` 回到 `running` 都在同一个 `workflow_write` 里，并且已经持有 `_lock_execution` 的锁。任一步 `rowcount` 不是 1 就抛错，整笔回滚。

唯一冲突后的补偿读取是另一个事务。它只读，不持有为了插入而新取的锁，也不在已失败的事务里执行。

### 1.9 实例状态

已关闭只指 `succeeded` 和 `cancelled`。`failed` 可以回到 `running`。`draft` 既不是已关闭，也不能靠重试接口把它当成失败实例重新打开。

只读回放优先于这张表。键已经是该父行的直接后继时，无论实例后来是哪一种状态，都返回 200，不插入，也不改实例状态。

没有这把键时：

| 实例状态 | 父行条件 | 结果 |
| --- | --- | --- |
| `failed` | 该步骤最新行仍是 URL 上的这条 `failed` 父行，项目和选题都未归档 | 201。插入直接后继，并把实例在同一事务里改回 `running` |
| `failed` | 最新行已经不是这条父行 | 422 `workflow_step_run_transition`。不插入，不返回另一行 |
| `running` | 该步骤最新行仍是这条 `failed` 父行，且没有别的活动 attempt 挡住这次插入 | 201。实例保持 `running` |
| `running` | 最新行不是这条失败父行，或活动槽已被占用 | 422。不插入 |
| `succeeded` | 无键 | 422 `workflow_instance_closed`。不插入 |
| `cancelled` | 无键 | 422 `workflow_instance_closed`。不插入 |
| `draft` | 无键。即便历史上能看到一条 `failed` 行，也不在本接口上创建 | 422 `workflow_step_run_transition`。不插入。不把 `draft` 改成 `workflow_instance_closed` |

`draft` 与一条失败父行同时存在，视为不一致的历史，不是正常重试入口。4A 不写迁移去修理这种历史。

### 1.10 旧 attempt 与新 attempt 并发

成功和失败都先走 `_lock_execution`，与重试、领取使用同一组锁，因此同一实例上的这两类写入会串行，不会交叉持锁。

身份以 URL 里的 `run_id` 为准。条件更新必须同时带上这个 run id、`workspace_id` 和 `status = 'running'`。现有 `succeed_step_run` 与 `fail_step_run` 已经是这个谓词。4A 不得改成“同一步骤上当前正在运行的那一行”，否则旧请求会落到新 attempt 上。

| 先后 | 旧 run | 新 run | 结果 |
| --- | --- | --- | --- |
| 旧行已经不是 `running`，迟到的成功或失败才到达 | 保持原终态 | 不被这条语句修改 | 条件更新 0 行，422。不插入成果，不改新行 |
| 旧行仍是 `running`，重试还在等锁 | 成功或失败可以先提交 | 拿到锁后发现父行已不是失败行 | 旧行按自己的 run id 结束。重试 422，不插入 |
| 重试已提交，旧行已是 `failed`，新行是 `running` | 迟到成功或失败匹配 0 行 | 只有自己的 run id 仍是 `running` 时才能写入 | 旧请求 422。新请求不接收旧请求的正文、错误或成果 |
| 两边都指向新 run id | 不适用 | 锁串行后只有一个 `status = 'running'` 更新能得到 1 行 | 后到的一方 422 |

成果插入必须和“这一行 run id 的状态更新”在同一个事务里。更新行数不是 1 时，不得插入成果，整笔回滚。旧 attempt 的迟到成功或失败不能把成果写到新 attempt 的 id 上，也不能把新 attempt 的 `running` 改成旧请求里的终态。

已经发到数据库并提交的写入不在应用层撤销。拒绝的是后到的、不再匹配 `status = 'running'` 的那一次更新。

## 2. 4B 取消、超时、失联和人工恢复

这五件事不能都叫恢复。

| 情况 | 第一阶段 | 做什么 |
| --- | --- | --- |
| 用户主动取消 | 实现 | 取消实例。不插入新 attempt |
| 执行超时 | 不实现 | 待架构决策。没有调度器时，数据库不会自己把行改掉 |
| 进程崩溃 | 不自动检测 | 行留在 `running`。人可以随后调用人工恢复。这不叫超时 |
| worker 失联 | 不实现 | 待架构决策。当前没有 worker，也没有心跳 |
| 人工恢复 | 实现 | 显式 API。调用方声明放弃当前 `running` 行并打开下一次尝试 |

### 2.1 三种机制

1. 数据库时间上的执行超时。用 `statement_timestamp()` 比较 `started_at` 加一个期限。现有表有 `started_at`，没有期限列。期限若放进配置，仍要有人调用接口或有调度器扫描；PostgreSQL 不会到点自动更新。没有调用方时，活动槽位继续被占用。
2. 租约和心跳。需要新列，例如租约到期时间，以及一个会刷新它的执行方。当前没有分布式队列，也没有这样的执行方。要做就先有迁移，并且该迁移单独做架构审查。
3. 人工触发恢复。由控制台或 API 调用方显式发起。不推断“已经超时”。适合现在这条仍由人推动的执行路径。

第一阶段采用第 3 种，加上用户取消。事务里写入的 `started_at`、`finished_at` 使用数据库的 `clock_timestamp()`，不用应用服务器时钟。这个时钟只记录人在什么时候操作，不是执行期限，也不能用来宣布某行已经超时。

自动超时和 worker 失联仍阻断真实模型接入。它们不阻断“4A 验收之后实现人工取消和人工恢复”。在列、期限和触发方确定之前，不能写自动恢复代码，也不能把人工恢复称作自动超时恢复。

人工恢复和将来的自动恢复共用同一个服务函数：先按下面的顺序裁决键，再在同一事务里终态化旧行并插入新行。调用方传入原因码。第一阶段只注册人工入口，原因码固定为 `manual_recovery`。自动入口在架构决策之前不注册。

原因码写入旧行已有的 `error_code`。第一阶段约定的值是 `user_cancel` 和 `manual_recovery`。不新增 CHECK，因此不为此做迁移。`execution_timeout` 和 `worker_lost` 先不要写入生产路径。

### 2.2 活动槽位

`uq_workflow_step_runs_one_active` 不是可延迟的。`pending` 或 `running` 会占住同一步骤的活动槽。

第一阶段释放槽位的办法只有两个：用户取消把活动行改成 `cancelled`，或人工恢复先把 `running` 改成 `failed` 再插入新的 `running`。没有人调用时，崩溃后的 `running` 会一直占着槽位。这是第一阶段的已知边界，必须写进验收，不能说成已经防止永久占用。

### 2.3 用户取消

取消不插入 attempt，不写成果，不调用模型。

1. `_lock_execution`。项目或选题已归档则拒绝。
2. 实例已是 `cancelled`：返回当前实例，HTTP 200，不再改 attempt。
3. 实例是 `succeeded` 或 `failed`：422。`failed` 没有到 `cancelled` 的边。
4. 实例是 `draft` 或 `running`：条件更新 `status IN ('pending', 'running')` 的 attempt 为 `cancelled`，写 `finished_at`、`duration_ms` 和 `error_code = user_cancel`。`pending` 没有 `started_at` 时，时间字段必须满足现有 CHECK，不能造非法时间。
5. 这一步更新 0 行是合法的。两步流程在第 1 步成功后、第 2 步领取前，实例可以是 `running` 而活动 attempt 数为 0。取消必须允许 0 到多条活动行。不能把“行数不是 1 就回滚”用在 attempt 更新上。
6. `failed` 和 `succeeded` 的旧 attempt 不动。
7. 实例改为 `cancelled`。实例行的时间也必须满足 `ck_workflow_instances_times`，不能只改步骤行。已有 `started_at` 的实例（包括正在 `running` 的实例）写 `finished_at = GREATEST(clock_timestamp(), started_at)`，不改写原来的 `started_at`。`draft` 取消时 `started_at` 保持为空，`finished_at = clock_timestamp()`。实例更新必须正好 1 行。不是 1 行则整笔回滚，包括前面的 attempt 更新。
8. 一次提交。

和成功并发时，两边锁同一组行。先提交的一方决定终态。这里的“成功先提交后取消得到 422”只指最后一步成功并且实例已经变成 `succeeded`。前面的步骤成功后实例仍是 `running`、活动 attempt 可以是 0，这时取消仍然按第 4 到第 7 步执行，不会因为已经有成功步骤就拒绝。取消先提交后，后到的成功请求用 `status = 'running'` 条件更新匹配 0 行，返回 422，不补成果。

### 2.4 人工恢复

写入创建只接受“目标行仍是 `running`，并且是该步骤最新行”的请求。只读重放不要求后继现在仍是 `running`。键的裁决在任何状态拒绝之前做完，并且还没修改旧行。顺序见 2.8。写入路径在键不存在、目标仍是最新的 `running` 行、实例未关闭、项目和选题未归档时：

1. 条件更新父行 `status = 'running'` 为 `failed`，写 `error_code = manual_recovery`、固定的 `error_message`、`finished_at`、`duration_ms`。完成时间按 2.10，不能让 `finished_at` 早于已保存的 `started_at`。更新行数不是 1 就回滚。

`error_message` 只有这一句，大小写和标点都固定：`manual recovery abandoned this running attempt`。它不包含密钥样式，也不由客户端传入。请求体仍然只有 `idempotency_key` 和 `confirm_not_running`。出现 `error_message` 或任何其它字段时，422 `recovery_message_not_allowed`，不读业务行，不插入。服务端不得把这句话改成空值，也不得改成调用方带来的文本。
2. 插入新行：新 id、`attempt_number = max + 1`、请求中的新键、`trigger = retry`、`status = running`、`started_at = clock_timestamp()`。不复用旧键。
3. 按现有汇总规则更新实例。新行是 `running`，实例保持或回到 `running`，不能在这个事务里变成 `succeeded`。
4. 提交。事务里不读提示词，不调用模型。

插入或汇总失败：整笔回滚。旧行仍是 `running`，不留下“旧行已失败、没有新活动行”。唯一冲突的补偿读取沿用 4A：先回滚，再开新事务只读；只有读到的行是本次父行的直接后继时才 200。

两个恢复请求：

```mermaid
sequenceDiagram
  participant A as 恢复 A / 新键 R1
  participant B as 恢复 B / 新键 R2
  participant DB as PostgreSQL
  A->>DB: 获得行锁，R1 不存在
  B->>DB: 等待行锁
  A->>DB: 旧 running 改为 failed，插入 R1 的新 running，提交
  A-->>A: 201
  DB-->>B: 获得行锁
  B->>DB: 旧行已不是 running
  B->>DB: R2 不是已有的直接后继
  B-->>B: 422，不再终态化，不插入
```

同一把新键的第二个请求按 2.8 认出直接后继，返回 200。后继后来不再是 `running` 时，重放仍然返回这一行。

| 时刻 | 旧行 | 新行 | 实例 |
| --- | --- | --- | --- |
| 恢复前 | `running`，键 K1 | 无 | `running` |
| 键冲突或父行已变化，回滚后 | 仍是 `running` | 无 | 不变 |
| 插入失败，回滚后 | 仍是 `running` | 无 | 不变 |
| 提交后 | `failed`，`error_code = manual_recovery` | `running`，新键，`trigger = retry` | `running` |
| 同键重放 | 保持上表终态 | 不插入第二行 | 不变 |

迟到的旧执行结果仍调用原来的 run id。`succeed` / `fail` 的条件更新要求 `status = 'running'`。旧行已经是 `failed` 时匹配 0 行，返回 422。不改终态，不补成果。新行只有自己仍是 `running` 时才能落库。

取消和成功并发只有一个终态，见 2.3。恢复和取消并发的写入路径同样串行在这组锁上：取消先提交则实例已是 `cancelled`，尚不存在的恢复键按 2.8 返回 422；已经存在的直接后继仍按 2.8 返回 200。恢复先提交则取消看到的活动行可能是新的 `running`，取消会取消这行和新实例状态，不会把已经 `failed` 的旧行再改一次。

### 2.5 迁移

人工取消和人工恢复不需要新列，也不需要新迁移。

自动超时或租约需要新的时间列和触发方。列名、期限和谁来扫描都还是待架构决策。在那次决策通过独立架构审查之前，不写迁移，也不写自动恢复。

4B 依赖 4A 的直接后继规则。实现和验收都必须排在 4A 之后。不能把 4B 放在 4A 前面。

### 2.6 恢复和取消的 API

取消：

- `POST /api/v1/workflow-instances/{instance_id}/cancel`
- 请求体为空。不需要幂等键，因为取消不插入 attempt。重复调用在实例已经是 `cancelled` 时返回当前实例。
- 响应使用现有实例表示，至少包含实例 id、`status` 和 `finished_at`。不另加包装。
- 200：本次取消成功，或实例本来就是 `cancelled`。
- 404：实例不在本地工作区。
- 422 `project_archived`、`content_idea_archived`：项目或选题已归档，不改行。
- 422 `workflow_instance_closed`：实例已是 `succeeded` 或 `failed`。
- 409 `lock_timeout`：2 秒内没有拿到锁。
- 没有 403。当前没有用户、成员或角色。

恢复：

- `POST /api/v1/workflow-step-runs/{run_id}/recover`
- 请求体只有两个字段：`idempotency_key`（新恢复 attempt 的键，规则与 4A 相同）和 `confirm_not_running`（必须是 JSON `true`）。
- 响应在 200 和 201 时使用现有 `StepRunResponse`，201 返回新插入的 `running` 行，200 返回已存在的直接后继。
- 422 `recovery_not_confirmed`：字段缺失或不是 `true`。不读业务行，不插入。
- 404：run 不在本地工作区。
- 409：键属于父行或同一步骤上其它 attempt；或 `lock_timeout`；或重试后仍是 `40001`。`code` 与 4A 相同。
- 422：键不存在，但目标已不是最新的 `running` 行、实例已关闭，或项目、选题已归档。
- 503 `local_workspace_missing`：本地工作区还没有初始化。

恢复的响应和数据库状态：

| 结果 | HTTP | 响应体 | 数据库 |
| --- | --- | --- | --- |
| 首次恢复提交成功 | 201 | 新插入的 `StepRunResponse`，`status = running` | 父行 `failed`，`error_code = manual_recovery`，`error_message` 为上面的固定句子；新行 `running`，`trigger = retry`，尝试号是父行加 1，键是请求里的新键；实例 `running` |
| 同一把键再次请求，且该行是父行的直接后继 | 200 | 已存在的那一行，id 不变 | 不插入第二行，不改父行，不改实例 |
| 直接后继后来已经成功、失败或取消，或实例已经取消、项目已经归档 | 200 | 仍是这一行 | 只读。不插入，不把 200 改成 422 |
| 键是父行自己的键，或同一步骤上其它 attempt 的键 | 409 | 错误体，不返回 attempt 正文 | 不修改 |
| 提交未成功的第二次 `40001` | 409 `serialization_failure` | 错误体 | 不插入。规则与 1.8 相同，包含“提交结果不确定时不自动重放” |
| 锁等待超过 2 秒 | 409 `lock_timeout` | 错误体 | 本请求不修改 |
| 未确认、多了字段，或 `error_message` 由客户端传入 | 422 `recovery_not_confirmed` 或 `recovery_message_not_allowed` | 错误体 | 不读业务行，不修改 |
| 键不存在，但目标已不是最新 `running` 行、实例已关闭，或项目、选题已归档 | 422 | 错误体，code 与 2.8 相同 | 不插入 |
| run 不在本地工作区 | 404 | 错误体 | 不修改 |
| 本地工作区还没有初始化 | 503 `local_workspace_missing` | 错误体 | 不修改 |
| 更新行数不是 1、插入失败或实例汇总失败 | 该错误对应的 4xx/5xx，事务回滚 | 错误体 | 父行仍是 `running`，没有新行 |

同键重放是 200，不是 201。失败并回滚之后，数据库与请求前一致。已经提交的恢复不在应用层撤销；后到的另一把键按 2.8 得到 422，迟到的旧 run 成功或失败按 1.10 得到 422。

### 2.7 人工确认和操作者

`confirm_not_running: true` 表示调用方确认原执行已经不再运行，或者确认可以安全放弃它。接口没有这个字段就拒绝。以后控制台按钮要先显示：“确认当前这次执行已经不再运行，可以放弃并恢复。数据库里的状态不能证明模型调用或 worker 已经停止。”本次不实现这个按钮。

数据库把旧行从 `running` 改成 `failed`，只说明这一行不再占活动槽位。它不能证明进程、模型请求或外部副作用已经结束。

第一阶段没有用户表，也没有登录。操作者就是能够访问这台机器本地 API 的那一个本地使用者。操作时刻记在旧行的 `finished_at`，使用 2.10 的数据库时钟。不新增操作者列，不记录用户 id，也不提供多用户审计。确认本身留在请求里，作为本次调用的门闩，不另做一张审计表。

跨工作区的 id 按现有约定返回 404。归档和已关闭实例在写入路径返回 422。这两种都不是 403，因为没有角色权限可以拒绝。

### 2.8 恢复键的重放优先级

与 4A 一样，先做只读四元组查找，再决定要不要写入。

| 情况 | 结果 |
| --- | --- |
| 键是该父行的直接后继 | 200，返回这一行。后继后来变成 `succeeded`、`failed` 或 `cancelled` 也仍然返回。实例随后被取消或项目被归档，也不改成 422，更不插入新行 |
| 键是父行自己的键，或同一步骤上其它 attempt 的键 | 409，不修改任何行 |
| 键不存在，目标仍是该步骤最新的 `running` 行，实例未关闭，项目和选题未归档 | 201，执行 2.4 的同一事务 |
| 键不存在，但该步骤已经有别的活动 attempt，或目标已不是最新 `running` 行 | 422，不插入 |
| 键不存在，实例已是 `succeeded`、`failed` 或 `cancelled` | 422 `workflow_instance_closed`，不插入 |
| 键不存在，项目或选题已归档 | 422，使用现有归档 code，不插入 |

恢复请求和取消请求并发时仍用同一组行锁。取消先提交：恢复的写入路径看到实例已关闭，返回 422。恢复先提交：取消接着把新的 `running` 行和实例改为 `cancelled`，已经是 `failed` 的父行保持不动。若取消发生在重放之前，而直接后继已经存在，重放走第一行，返回 200，不再创建第三次尝试。

### 2.9 多个步骤时的实例状态

取消作用在整个实例上，不是只取消一个步骤。

- 用户取消后，实例变为 `cancelled`。已经 `succeeded` 或 `failed` 的步骤保持原状态。
- 仍是 `pending` 或 `running` 的 attempt 变为 `cancelled`。还没有 attempt 的步骤保持没有 attempt。
- 部分步骤成功、实例却被取消，这两件事同时成立：步骤行是 `succeeded`，实例行是 `cancelled`。不能把实例取消理解成那些步骤也失败了。
- 恢复只处理请求里的那一个 `running` 父行。其它步骤的行不改。
- 恢复提交后，该步骤有一条新的 `running` attempt，实例汇总为 `running`。恢复本身不把实例写成 `succeeded`。
- 前面的步骤已经成功、后面的步骤还没有领取时，实例可以仍是 `running` 且活动 attempt 为 0。这时取消成功，不要求至少有一条活动行。

### 2.10 数据库时钟

取消和恢复写入的 `finished_at`，以及恢复插入的新行 `started_at`，使用数据库的 `clock_timestamp()`。这个时间只记录本次操作发生的时刻。它不是执行超时，也不是 worker 失联的证据。

已有行的 `started_at` 可能是应用进程的 `datetime.now(UTC)` 写入的。若应用时钟比数据库快，直接用数据库的当前时间做 `finished_at` 会小于 `started_at`，触发 `ck_workflow_step_runs_times`。因此结束一条已有行时：

- `finished_at = GREATEST(clock_timestamp(), started_at)`。`started_at` 为空时，`finished_at = clock_timestamp()`。
- 有 `started_at` 时，`duration_ms` 取这段间隔的毫秒数，并且不小于 0。
- `pending` 被取消时没有 `started_at`，`duration_ms` 保持为空，以符合现有 CHECK。
- 不改写历史行原来的 `started_at`，也不为此做迁移。

实例行使用同一原则，约束是 `ck_workflow_instances_times`。取消一个已经 `running` 的实例时，实例 `started_at` 也可能来自应用时钟。因此：

- 实例已有 `started_at`：`finished_at = GREATEST(clock_timestamp(), started_at)`，并且 `finished_at >= started_at`。
- 实例是 `draft`：`started_at` 保持为空，`finished_at = clock_timestamp()`。取消后的状态是 `cancelled`，不能留下 `finished_at` 为空，也不能给 draft 补一个 `started_at`。
- 不改写实例原来的 `started_at`。应用时钟快于数据库时钟时，取消运行中的实例仍然成功，而不是触发 CHECK 后变成 500。

本阶段不增加租约、心跳、崩溃检测或过期时间字段。自动超时仍待单独的架构决策。将来要这些字段，必须单独提交架构设计，审查通过后再迁移。4B 的人工取消和人工恢复必须等 4A 实现并完成正式验收之后才能编码，不能与 4A 并行。

## 3. 4C 提示词可信根和 HTTP 读取

本节是读取行为的合同。实现和测试记录在 `docs/architecture/6D-3C_R3_FINAL_6D-4C_IMPLEMENTATION_REPORT.md`。合同不因代码已经落地而放宽。

4C 不依赖 4A 的幂等实现。它不改 `workflow_locks.py`，也不做数据库迁移。离开第 3.4 节的本机、单工作区边界后，这条路由不能继续使用。

### 3.1 可信根

根目录只来自服务端配置 `prompt_root`。默认值是由应用包路径算出的仓库 `prompts/` 绝对路径。请求、查询参数和请求体都不能另给根，也不能给 `path` 或 `prompt_root`。

不要先 `realpath()` 再按解析后的字符串打开。替换窗口就在这两步之间。

启动算法放在 FastAPI lifespan 里，不放在 `create_app()` 的导入期。`main.py` 现在于导入时调用 `create_app()`，导入本身不得打开或泄漏 FD。

1. 用 `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC` 打开文件系统根。
2. 按配置绝对路径的每一段 `openat`，标志同样是 `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC`。
3. 任一段是符号链接、不是目录或打不开：关闭本次已经打开的全部 FD，抛出 `PromptRootError`，进程不对外服务。
4. 成功后只把最终根目录 FD 放在 `app.state`。中间 FD 在打开下一级后关闭。
5. 进程关闭时由 lifespan 关闭这个缓存 FD。请求处理函数不得关闭它。

现有 `load_prompt_text(root: Path)` 继续给临时目录测试使用。HTTP 路径不调用它。新增 `load_prompt_text_at(dir_fd, prompt_key)`，复用现有的分段、`_open_child_directory`、`_open_regular_file` 和 `_read_limited`。

每个请求用 `F_DUPFD_CLOEXEC` 复制缓存根 FD，把副本传进读取函数。请求的 `finally` 只关闭副本和它打开的子 FD。这样不会沿用当前“读完就关闭传入根 FD”的行为把缓存根关掉。

### 3.2 读取防护

- 键使用与 `PROMPT_KEY_CHECK` 相同的整段规则。不 URL 解码，不只看 `prompts/` 前缀。去掉这个前缀后，剩余段从复制出的根 FD 逐级 `openat`。
- `..`、绝对路径、反斜杠和空段在打开前拒绝。
- 最后一段用 `O_NOFOLLOW` 打开，只从返回的文件 FD 读取。`fstat` 必须是普通文件。
- 大小上限保持现有 `MAX_PROMPT_BYTES`，1 MiB。超过则 `PromptTooLargeError`。
- `os.stat` 的 `OSError` 按 errno 分开：符号链接、不存在、权限或资源不足。关闭 FD 失败时保留原来的异常。这是 OI-44，跟本批一起做，因为改动在 `prompt_files.py`。

目录在打开之后被换成符号链接时，已经拿到的 FD 仍指向打开时的目录。后续只从 FD 向下走，不回到路径字符串。

### 3.3 HTTP 合同

路由：`GET /api/v1/prompt-files/{prompt_key:path}`。

提示词是本地工作区的共享库，不是项目私有目录。当前没有成员表，也不做按项目的授权。请求若带 `project_id`，与带根目录一样拒绝。这不是隐藏的项目权限检查。

检查顺序：

1. 查询参数里的 `workspace_id`：沿用 `reject_client_workspace_id`，422 `workspace_id_not_allowed`。
2. 查询或请求里的 `root`、`path`、`prompt_root`、`project_id`：422 `prompt_root_not_allowed`。
3. `get_local_workspace`：没有本地工作区则 503 `local_workspace_missing`。
4. 键不符合 `PROMPT_KEY_CHECK`：422 `prompt_path_invalid`。
5. 缓存根 FD 不可用：503 `prompt_root_unavailable`。此时不打开调用方传来的路径。
6. 通过 FD 读取。

响应体只有这三项，不返回绝对路径：

```json
{ "prompt_key": "prompts/writing/outline.md", "content": "文本", "byte_size": 6 }
```

错误映射：

| 异常 | HTTP | code |
| --- | --- | --- |
| `PromptPathInvalidError` | 422 | `prompt_path_invalid` |
| `PromptNotFoundError` | 404 | `prompt_not_found` |
| `PromptSymlinkError` | 422 | `prompt_symlink` |
| `PromptFileTypeError` | 422 | `prompt_not_file` |
| `PromptEncodingError` | 422 | `prompt_encoding` |
| `PromptTooLargeError` | 413 | `prompt_too_large` |
| `PromptRootError` | 503 | `prompt_root_unavailable` |
| `PromptAccessError` | 503 | `prompt_unavailable` |

权限、编码和资源耗尽不能报成 404，也不能报成符号链接。响应和日志都不写入文件内容、绝对路径或 API 密钥。

### 3.4 第一阶段的运行边界

4C 只适用于下面这个边界：

- 一个本地工作区，slug 为 `local`。
- 一台机器上的一个部署，API 只绑定 `127.0.0.1`。
- 提示词放在这台机器的本地文件系统。
- 不是 SaaS，也不是多租户。
- 没有多个用户之间的提示词授权。能访问本机 API 的调用方都能读取这个根下面的提示词。

这是共享的本地文件库，不是已经实现的 workspace 级权限隔离，也不是项目级授权。拒绝客户端传来的 `project_id` 只是不让请求自己选择范围，不能当成身份检查。

在这个边界里，不新增权限中间件、不新增依赖、也不做迁移。离开这个边界就不能启用 4C。

### 3.5 以后若要扩大范围

如果要引入多用户、多个 workspace、SaaS、可以从局域网或公网访问的 HTTP，或多租户提示词库，必须先有真实身份认证、workspace 授权，以及按 workspace 选择的可信根 FD，然后才能开放读取接口。不能只靠“请求里没有 `project_id`”来保证安全，也不能继续共用一个进程级根 FD。

### 3.6 路径错误映射

客户端错误和服务器错误分开。响应里不出现服务器上的真实绝对路径。

| 条件 | 类别 | HTTP | code |
| --- | --- | --- | --- |
| `ENAMETOOLONG`、`EINVAL`、空段、超长单段 | 客户端路径 | 422 | `prompt_path_invalid` |
| `ENOENT` | 客户端路径 | 404 | `prompt_not_found` |
| `ELOOP`，或确定是符号链接 | 客户端路径 | 422 | `prompt_symlink` |
| `ENOTDIR` | 客户端路径 | 422 | `prompt_path_invalid` |
| 超过 1 MiB | 客户端内容 | 413 | `prompt_too_large` |
| 不是合法 UTF-8 | 客户端内容 | 422 | `prompt_encoding` |
| `EACCES`、`EPERM` | 服务器环境 | 503 | `prompt_unavailable` |
| `EMFILE`、`ENFILE`、`EIO`、`EBADF`，或缓存根 FD 已失效、读取失败 | 服务器环境 | 503 | `prompt_unavailable` |

`ENAMETOOLONG` 不能再落进 `PromptAccessError` 然后报成 503。

### 3.7 FD 在多个进程里的生命周期

- 根 FD 只由该进程的 lifespan 打开和持有。导入 `create_app()` 时不打开。
- `prompt_root` 必须是服务端配置的绝对路径。默认值按应用包所在位置拼接 `prompts/`，不得先用 `Path.resolve()` 把祖先符号链接解析掉再当字符串打开。配置只在该进程启动时读一次。
- 请求用 `F_DUPFD_CLOEXEC` 取得副本，读取结束只关闭副本和这次打开的子 FD。
- 请求不得关闭 `app.state` 里的共享根 FD，也不得关闭其它请求还在使用的副本。
- 应用关闭时由 lifespan 关闭本进程的共享根 FD。启动中途失败时，关闭这一次已经打开的全部 FD，然后拒绝对外服务。
- 多个 worker 是多个进程。每个进程在自己的 lifespan 里打开自己的根 FD，并在自己退出时关闭。父进程的 FD 不传给子进程，`O_CLOEXEC` 保持这个边界。

测试继续用临时目录，不用工作室素材。必须覆盖：祖先目录是符号链接、根目录在打开后被换成目录符号链接、`..`、绝对路径、反斜杠、超限、关闭失败不吞原异常，以及请求不能指定根。

## 4. 回归测试

全部使用现有隔离方式。业务用例库名保持 `wf6d3b_`。不要把锁测试的 `wf_lock` 写成 `wf6d3b_`。不连接工作室库，不跑会建在工作室服务器上的 Alembic 用例。

| 用例 | 批次 |
| --- | --- |
| 同键并发领取，只一行 | 4A |
| 旧键、更早键和跳跃键都是 409；直接后继同键重放 200；首次新键 201 | 4A |
| 同一把新键并发只留一行；两把不同新键并发时，第二把 422 且不返回第一把的行 | 4A |
| 唯一冲突后再查询发生在新事务；失败事务内不查询 | 4A |
| 锁等待超过 2 秒得到 409 `lock_timeout`，补偿读取不会在这次请求里发生 | 4A |
| 已关闭实例的同键重放返回 200；同一实例的新键返回 422 | 4A |
| 已归档项目的同键重放返回 200；同一项目的新键返回 422，且不插入 | 4A |
| `40001` 只在提交未成功且回滚已确认时用同一把键再试一次；提交结果不确定则不重放；第二次仍是 `40001` 则 409 | 4A |
| `23505` 按约束名处理；只有幂等唯一约束能只读回查，其它唯一约束不能返回 200 | 4A |
| 旧、新 attempt 的成功和失败并发交错 | 4A |
| 成果插入之后汇总失败，整笔回滚 | 4A |
| 领取或重试后实例汇总失败，没有孤儿 attempt | 4A |
| 同一选题两个实例同时成功，版本链连续 | 4A |
| 归档项目和选题下 start、succeed、fail、retry 都拒绝；跨工作区同样拒绝 | 4A |
| 活动 attempt 为 0 时取消仍成功，实例更新必须命中 1 行 | 4B |
| 取消与成功并发，只有一方的终态留下 | 4B |
| 重复取消不新增行，`succeeded` 不能取消 | 4B |
| 人工恢复先裁决键再改旧行；同键重放 200；另一把键 422 | 4B |
| 恢复插入失败后旧行仍是 `running` | 4B |
| 迟到的旧 run 成功被拒绝 | 4B |
| 恢复键在后继已经成功或实例已经取消时仍返回 200；父行键返回 409 | 4B |
| `confirm_not_running` 不是 true 时 422，且数据库不变 | 4B |
| 多步骤实例：前面的步骤已成功、活动 attempt 为 0 时取消成功；最后一步成功使实例变成 `succeeded` 后取消得到 422 | 4B |
| 应用时钟快于数据库时钟时，取消运行中的实例仍满足实例行 `finished_at >= started_at`；步骤行同样满足 | 4B |
| `manual_recovery` 的 `error_message` 只有固定句子，客户端传入文案被拒绝 | 4B |
| 祖先符号链接、目录替换、路径穿越、请求不能指定根 | 4C |
| `ENAMETOOLONG` 返回 422，不返回绝对路径；`ENOENT` 为 404；权限和 FD 失效为 503 | 4C |
| 每个 worker 进程各自打开并关闭根 FD；请求只关闭副本 | 4C |

执行路径的锁超时（OI-08）放在 4A。它只补用例，不改锁等待时间。

## 5. 批次与准入

### 6D-4A 重试幂等与执行回归

准入：直接后继、200/201、唯一冲突后的新事务、2 秒锁超时、只读重放与归档或已关闭实例的先后顺序已经写明。1.8 写明 `40001` 的提交边界和不确定提交不得重放。1.8 的表按约束名处理 `23505`。1.9 写明 `failed` 与已关闭的差别。1.10 写明旧 attempt 与新 attempt 的锁、事务和 run id。4A 不需要迁移。实现已按本节落地，不改隔离级别，也不新增字段。正式验收前合同仍然有效。

范围：第 1 节，以及第 4 节里标成 4A 的测试。不实现取消和恢复。

文件：`apps/api/app/services/workflow_step_runs.py`、`apps/api/app/api/v1/workflow_step_runs.py`、必要时 `apps/api/app/schemas/workflow_step_run.py`、`apps/api/tests/test_workflow_step_runs.py`。不改模型、迁移、`workflow_locks.py`、成果表。

验收：父行键、更早键和跳跃键都是 409；直接后继同键重放 200 且 id 不变；首次新键 201；两把不同新键不会互相回放；并发只有一行；失败事务不会被后续查询污染。已关闭实例和已归档项目上的同键重放仍是 200，新键仍是 422。`failed` 实例上的新键可以 201 并回到 `running`；`succeeded` 和 `cancelled` 上的新键是 422。`40001` 只有在提交未成功且回滚已确认时自动重试一次，第二次为 409；提交结果不确定时同一次请求不重放。只有幂等约束名的 `23505` 可以只读回查。旧 attempt 的迟到成功或失败不得修改新 attempt。

### 6D-4C 提示词根与读取接口

准入：单本机、单本地工作区、本地文件库的边界，以及 errno、FD 和多 worker 约束已经写明。本轮已按这些条件实现只读路由。它只在这个边界内可用，不能写成多用户、多工作区或非本机能力。不需要等 4A 的幂等实现，不新增权限中间件，不改 `workflow_locks.py`。

文件：`apps/api/app/services/prompt_files.py`、`app/main.py` 的 lifespan、配置里的 `prompt_root`、新的只读路由、`apps/api/tests/test_prompt_files.py`、`apps/api/tests/test_prompt_http.py`。

验收：导入应用不打开根 FD；启动失败会关闭已打开的 FD；请求只关闭 FD 副本；祖先符号链接拒绝启动；请求不能选择根；错误码按第 3.3 节映射。

### 6D-4B 取消、人工恢复，以及尚未决定的自动超时

准入：人工取消、人工恢复的路由、确认字段、只读重放优先级、多步骤口径和数据库时钟已经写明。运行中实例的取消也使用满足 `ck_workflow_instances_times` 的数据库时间。`manual_recovery` 的 `error_message` 固定为 `manual recovery abandoned this running attempt`，客户端不能传入。必须先完成 4A 的实现和正式验收，因为恢复复用直接后继规则，并且两批都改同一服务和路由。自动超时、租约、心跳、进程崩溃检测和 worker 失联仍是待架构决策；若采用租约或期限列，迁移要先经过独立架构审查，不能和人工恢复混在同一次未审查的迁移里。4B 排在 4A 正式验收之后。2026-12-21 已按本节实现人工取消与人工恢复，见 `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md`；经两轮独立审查（`6D-4B_INDEPENDENT_REVIEW.md`、`6D-4B_INDEPENDENT_REVIEW_R2.md`）后正式验收通过。验收不含自动超时。

第一阶段文件与 4A 相同的服务和路由，再加测试。不改锁模块。第一阶段不改模型、不加迁移。前端取消按钮已落地于 `WorkflowConsoleView.vue` 和对应 Vitest；恢复确认按钮按 2.7 仍留待后续界面接入，API 客户端已提供 `recoverStep`。

验收：零活动行的取消成功；实例更新不是 1 行则整笔回滚；重复取消不写新行；成功与取消只有一方提交；运行中实例在应用时钟快于数据库时钟时仍能取消，实例 `finished_at >= started_at`。人工恢复先查键再改旧行；同键重放 200；首次成功 201；插入失败后旧行仍是 `running`；`error_message` 等于固定句子；客户端传入文案得到 422 且数据库不变。迟到成功 422。不验收自动超时、租约、心跳或崩溃检测。

### 6D-4D 可延后项

不放进 4A–4C 的实现，也不默认送审：

- OI-01 模板版本并发 409。
- OI-06 已成功步骤的显式重跑。先有产品决定再设计。
- 分页和 100/20 条上限：OI-10、OI-11、OI-33 到 OI-36、OI-39。
- OI-13 移动布局浏览器复验。
- OI-14 CHECK 全量对照。
- OI-43 锁模块回滚失败。要单独立项，因为必须改 `workflow_locks.py`。
- OI-16、OI-17、OI-18 等待评估，不删除。

任何一批都不得接入真实模型。

## 6. 依赖

| 目标 | 必须先有 | 可以并行 | 不能提前做 |
| --- | --- | --- | --- |
| 4A 编码 | 本文件 1.7、1.8 已写明重放优先级和 `READ COMMITTED` / `40001` | 同一边界内的 4C | 取消、恢复、模型，以及把隔离级别改成可串行化 |
| 4C 编码 | 本文件 3.4 至 3.7 已写明，并且部署保持单本机、单工作区 | 4A | 多用户、多工作区、SaaS 或非本机暴露；离开该边界后继续使用这条路由 |
| 4B 人工取消和人工恢复 | 4A 已实现并验收 | 无。与 4A 同文件，不能并行 | 排在 4A 之前；未审查的自动超时迁移 |
| 自动超时或租约 | 单独的架构决策和迁移审查 | 无 | 在决策前写迁移或写扫描器 |
| 真实模型 | 4A、人工 4B、4C 都验收，并且自动超时或租约的决策已经落地。事务内仍然不能调用模型 | 无 | 分页、模板编辑页、移动布局 |
| Agent 自动执行 | 真实模型的前置项，再加上 OI-06 的范围决定 | 无 | 本阶段全部不做 |
| 视频生产和成片 | 不在 6D-4。`VideoTask` 保持现状 | 无 | 整个视频状态机 |

数据库拒绝迟到结果，不等于事务外的模型调用没有发生。真实模型接入前还要另定执行令牌或供应商侧去重。那不是本文件已经决定的合同。

## 7. 审查

4A、4C 已正式验收，见 `docs/architecture/6D-4A_4C_CONSOLIDATED_INDEPENDENT_AUDIT.md`。4B 在 4A 正式验收之后另开一轮实施，2026-12-21 依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 正式验收，回滚 4B 时仍保留 4A。4B 没有新增迁移。自动超时或租约若要新增迁移，先单独审查迁移。

4D 的普通页面和低风险测试不默认占用审查额度。

每批结束即停，等待人工验收。不自动开始下一批，也不开始模型接入。
