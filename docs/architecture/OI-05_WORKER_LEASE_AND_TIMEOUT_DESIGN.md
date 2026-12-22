# OI-05 架构设计：执行租约、心跳、超时回收与旧执行方隔离

状态：**第二轮设计稿，已按 `docs/architecture/OI-05_INDEPENDENT_ARCHITECTURE_REVIEW.md` 整改，待第二轮独立架构审查。未实现，未迁移，OI-05 仍为部分解决。**

日期：2026-12-21。基线：`bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。本轮只新增和修改文档，没有改业务代码、测试、模型、迁移、`workflow_locks.py` 或 `VideoTask`，没有执行 Alembic。

相对第一稿（SHA-256 `37a6bb8e8f4fb260625738ab5ff615357719be1b98278069ba63994822c0506b`）的逐项整改见 `docs/architecture/OI-05_DESIGN_REVIEW_R1_FIXES.md`。

## 1. 当前实现现状与代码证据

以下内容全部来自对基线代码的直接阅读，不依据文件名推断。行号指基线 `bc53f98`。

### 1.1 表、状态与约束

| 对象 | 文件 | 事实 |
| --- | --- | --- |
| attempt 表 `workflow_step_runs` | `apps/api/app/models/workflow_step_run.py:27-126` | 列：`attempt_number`、`idempotency_key`、`status`、`trigger`、`started_at`、`finished_at`、`duration_ms`、`error_code`、`error_message`、`prompt_key`、`prompt_sha256`、`external_ref`，以及 `TimestampMixin` 的 `created_at`、`updated_at`。**没有**租约、心跳、截止时间、执行方或凭证列 |
| attempt 状态 | 同文件 `:74-76` | `ck_workflow_step_runs_status`：`pending`、`running`、`succeeded`、`failed`、`cancelled` |
| attempt 触发 | 同文件 `:78-80` | `ck_workflow_step_runs_trigger`：`manual`、`retry`、`automated` |
| attempt 时间 | `apps/api/app/models/content_checks.py:43-78` | `ck_workflow_step_runs_times`：`running` 要求 `started_at` 非空、`finished_at` 与 `duration_ms` 为空；`failed`/`succeeded` 要求三者非空且 `finished_at >= started_at` |
| 单活动 attempt | `workflow_step_run.py:89-96` | 部分唯一索引 `uq_workflow_step_runs_one_active`，同一实例同一步骤最多一行 `pending`/`running` |
| 幂等 | 同文件 `:52-64` | `uq_workflow_step_runs_attempt`、`uq_workflow_step_runs_idempotency`；另有复合唯一约束 `uq_workflow_step_runs_id_workspace`（迁移 `9c4e7b2a1d60` 第 140 行），可作为审计表复合外键的目标 |
| 实例 | `apps/api/app/models/workflow_instance.py:67-71`、`content_checks.py:19-41` | 状态 `draft`、`running`、`succeeded`、`failed`、`cancelled`；`ck_workflow_instances_times` |
| 执行方类型 | `apps/api/app/models/workflow_step.py:57`、`:76` | `executor_kind IN ('manual','agent','system')`，默认 `manual`。`replace_workflow_steps`（`apps/api/app/services/workflow_definitions.py:391-428`）只允许修改 `draft` 且 `_in_use` 为假（没有实例）的模板，所以某一步骤一旦有 attempt，它的 `executor_kind` 不会再变。没有任何执行方进程读取它 |
| 归档 | `apps/api/app/services/projects.py:144-150`、`content_ideas.py:172-188` | 归档只改 `status`，不使用 `workflow_write`（项目归档也不锁行后之外的资源）；当前没有任何接口能把归档改回非归档 |

全仓库 `apps/api/app` 中检索 `heartbeat`、`lease`、`deadline`、`worker`（不区分大小写），只在 `workflow_step_runs.py:4` 的模块说明里出现 “detect worker loss”，没有任何实现。**当前没有 worker，没有心跳，没有租约。**

### 1.2 执行路径

路由在 `apps/api/app/api/v1/workflow_step_runs.py`，服务在 `apps/api/app/services/workflow_step_runs.py`。

| 操作 | 服务函数 | 关键行为 |
| --- | --- | --- |
| 领取 | `claim_step_run`（`:391-432`） | `_lock_execution`；实例关闭则拒绝；当前步骤已有活动行时同键返回原行、异键 409；失败、取消或成功的最新行不能再领取，必须走 retry；插入 `pending`/`manual`；`_mark_instance_running` 把 `draft` 改为 `running` |
| 开始 | `start_step_run`（`:435-459`） | 条件更新 `status = 'pending'` 改为 `running`，`started_at = datetime.now(UTC)`；0 行则 `StepRunTransitionError` |
| 成功 | `succeed_step_run`（`:463-512`） | 加锁后先检查 `run.status != 'running'` 抛 `StepRunTransitionError`（422），再条件更新 `status = 'running'`；有成果时在同一事务调用 `create_artifact_version`；`_aggregate` 汇总实例 |
| 失败 | `fail_step_run`（`:516-558`） | 与成功相同的前置状态检查 |
| 重试 | `retry_step_run`、`_retry_locked`（`:730-799`、`:845`） | 最新行必须是 `failed` 且仍是当前步骤；插入 `pending`/`retry`；`failed` 实例重开为 `running`；提交在服务内完成 |
| 取消 | `cancel_workflow_instance`、`_cancel_locked`（`:934-1007`） | `draft`/`running` 可取消；活动行改为 `cancelled`、`error_code = user_cancel`；`finished_at` 用 `_finish_at_expr`，`duration_ms` 用 `_duration_ms_expr`；服务内提交 |
| 人工恢复 | `recover_step_run`、`_recover_locked`（`:1011-1162`） | 先裁决键；目标必须是最新 `running`；同一事务把旧行改为 `failed`/`manual_recovery`，插入 `running`/`retry` 新行，新行 `started_at = clock_timestamp()`；服务内提交；归档时只允许同键重放 |
| 汇总 | `_aggregate`（`:344-382`） | 参数 `when: datetime`；有活动行则不动；最新行有 `failed` 则实例 `failed`；全部 `succeeded` 则实例 `succeeded`；`finished_at=when`。成功、失败、恢复当前都传 `datetime.now(UTC)`（`:490`、`:557`、`:1084`） |

状态流转：

```mermaid
stateDiagram-v2
    [*] --> pending: claim / retry
    [*] --> running: recover（直接插入 running）
    pending --> running: start
    pending --> cancelled: cancel
    running --> succeeded: succeed
    running --> failed: fail / recover（旧行）
    running --> cancelled: cancel
    failed --> [*]: retry 产生新 attempt
```

### 1.3 时间来源

- 领取、开始、成功、失败使用应用时钟 `datetime.now(UTC)`（`workflow_step_runs.py:416`、`:445`、`:480`、`:534`），实例汇总也使用应用时钟。
- 取消和恢复使用数据库 `clock_timestamp()`（`:897-898`、`:934-939`、`:1068-1081`）。恢复插入的新行 `started_at` 是数据库时钟，而同一函数最后把应用时钟传给 `_aggregate`。
- 任何超时判断都不能依赖这两种时间：它们只记录操作时刻，应用时钟与数据库时钟之间还可能有偏差。

### 1.4 事务与提交边界

- `_write`（`:224-240`）进入 `workflow_write`，出错整体回滚；`lock_timeout`（`55P03`）转成 `StepRunLockTimeoutError`。`_write` 不提交。
- 领取、开始、成功、失败由 `get_db`（`apps/api/app/db/session.py:25-34`）在响应生成之后提交。提交失败时无法再改写响应。
- 重试、取消、恢复在服务内提交（`_commit_write`），提交阶段 `40001` 在确认回滚后返回 409，提交结果不确定返回 500；`_reload_after_commit`（`:827-842`）在提交后重新读取并关闭只读事务。
- 隔离级别保持 `READ COMMITTED`（`_require_read_committed`）。
- 引擎：`create_db_engine` 使用 `create_engine(url, pool_pre_ping=True)`（`session.py:11-15`），即 SQLAlchemy 默认 `QueuePool`。`Session.close()` 把连接归还池中，不终止后端会话。

### 1.5 锁顺序与归档拒绝

`apps/api/app/services/workflow_locks.py:1-28` 规定锁等级：project → content_idea → workflow_definition → workflow_instance → workflow_step_run。`workflow_write` 设置 `lock_timeout = 2s`（`:54`）。`_lock_execution`（`workflow_step_runs.py:276-320`）按此顺序锁定项目、选题、模板、实例，再按 id 升序锁定该实例的**全部** attempt 行。成果写入 `create_artifact_version`（`apps/api/app/services/artifact_versions.py:79-147`）只锁项目和选题。

**归档拒绝发生在加锁之后：** `lock_project`（`workflow_locks.py:158-169`）和 `lock_content_idea`（`:172-188`）先取得 `FOR UPDATE` 行锁，再因 `status == "archived"` 抛出 `WorkflowProjectArchivedError` 或 `WorkflowIdeaArchivedError`。`_lock_execution` 不捕获这两个异常。所以：

- 已有测试 `test_archived_project_and_idea_reject_execution_writes`（`apps/api/tests/test_workflow_step_runs.py:448-468`）和 `test_cancel_and_recover_respect_workspace_and_archive`（`:2567-2600`）确认：实例运行中可以归档项目或选题，归档后 `succeed`、`cancel`、`recover` 都被拒绝，attempt 仍保持 `running`。
- 归档时行锁已经取得，`workflow_write` 回滚时释放。

### 1.6 错误映射

`_map_write`（`workflow_step_runs.py` 路由 `:166-237`）把 `WorkflowProjectArchivedError`、`WorkflowIdeaArchivedError`、`WorkflowInstanceClosedError`、`StepRunTransitionError` 映射为 422，把活动冲突、锁超时、序列化失败映射为 409，把不确定提交映射为 500。

### 1.7 迁移链与迁移测试

`apps/api/alembic/versions/`：`a2b4954af564` → `e6b14c9f2a73` → `9c4e7b2a1d60`（当前 head，创建内容工作流表）。

| 测试 | 与新增迁移的关系 |
| --- | --- |
| `apps/api/tests/test_b2_scope.py:12-16`、`:45-47` | `test_no_new_alembic_migration_was_added` 断言迁移文件集合**精确等于**这三个文件。新增任何迁移都会失败 |
| `apps/api/tests/test_content_workflow_schema.py:3`、`:37-38`、`:109-122`、`:935-939` | 升级到历史修订 `9c4e7b2a1d60`，只读检查工作室库仍停留在 `e6b14c9f2a73`，并在临时库上升级、降级。它验证的是历史修订，不写死“当前 head 等于 9c4e7b2a1d60” |
| `apps/api/tests/test_asset_status_migration.py:89-90` | `test_alembic_version_is_asset_status_head` 断言工作室库版本等于 `e6b14c9f2a73`。它针对更早的修订，本来就依赖“工作室库尚未升级”的前提，不是当前 head 的守卫 |

### 1.8 现有保护对“迟到结果”的覆盖

恢复或取消之后，旧行状态不再是 `running`，旧执行方对**同一行**调用成功或失败会在前置状态检查处被拒绝（已有测试 `test_late_old_failure_after_recover_is_rejected` 等）。但这只覆盖“行已被终态化”的情况。当前没有执行方身份，任何拿到 `run_id` 的调用方都能对 `running` 行提交结果；一旦引入自动回收，就必须同时引入执行凭证。

### 1.9 前端与部署现状

- 控制台 API `apps/web/src/api/workflows.ts:97-126`：`startStep` 发送空对象，`succeedStep`、`failStep` 不携带任何凭证。控制台不读取 `executor_kind`，对任意类型的当前步骤都使用同一组无凭证调用。
- 单机、本地、单工作区；API 单进程；PostgreSQL 与 n8n 由 `docker-compose.yml` 启动，均绑定 `127.0.0.1`。
- `workflows/n8n/` 只有目录，没有流程定义。
- `apps/api/app/main.py` 的 `lifespan` 目前只打开和关闭提示词根目录，没有后台任务。
- 测试夹具 `apps/api/tests/conftest.py:142-162` 的 `workflow_client` 用 `TestClient(app)` 进入 `lifespan`，只覆盖 `get_db`；`get_engine()` 仍按配置指向 `DATABASE_URL`。任何在 `lifespan` 中按默认配置启动的后台任务都会绕过这一覆盖。
- 健康检查 `apps/api/app/api/v1/health.py` 只返回 `status` 和 `service`，不访问数据库，也不描述后台任务。

## 2. 问题定义与目标

问题：attempt 进入 `running` 后，如果执行方（人工操作者离开、未来的 Agent、外部进程）崩溃、卡死、断网或长期无响应，这一行会永久停在 `running`。部分唯一索引使该步骤无法再领取；实例也不会失败。目前只能靠人工恢复或取消，而归档后的运行行连人工恢复和取消也被拒绝（第 1.5 节）。

目标：

1. 识别执行方失联。
2. 识别执行超时。
3. 安全回收过期 attempt，包括项目或选题已归档的情况。
4. 回收后允许重新领取和执行。
5. 旧执行方恢复后提交的迟到结果必须被拒绝。
6. 自动回收与人工取消、人工恢复、成功、失败、归档之间没有竞态。

非目标：不接入模型，不实现 Agent，不引入队列或 Redis，不改 `VideoTask`，不改变现有归档规则。

## 3. 三种方案比较

### 方案 A：只加执行截止时间

attempt 开始时记录 `deadline_at`，后台扫描超时行并回收。

- 识别：`deadline_at <= clock_timestamp()`。
- 长任务：截止时间必须覆盖最长的正常执行，否则会误回收仍在运行的任务；设得太长，崩溃后要等很久才回收。
- 心跳：不需要。
- 崩溃恢复：只能等到截止时间。
- 误回收：很可能。人工步骤可能持续数小时，模型调用时长也难以预先估计。被误回收的执行方随后提交结果会被拒绝，等于白白浪费一次执行。
- 结论：实现简单，但无法区分“还在执行”和“已经失联”。

### 方案 B：租约 + 心跳续租 + 过期回收

执行方开始执行时取得有期限的租约，执行期间定期续租；后台扫描过期租约并回收。另外保留一个不可续的总执行上限 `deadline_at`。

- 字段：在 attempt 行上增加租约列，不需要独立租约表。独立表会多一次加锁和一致性维护，单机单库没有收益。
- 心跳频率与租约时长：见第 5.7 节的参数公式。默认租约 120 秒、心跳 30 秒、扫描 15 秒、余量 10 秒，允许连续丢失两次心跳。参数放在服务端配置，不接受客户端指定。
- 时间与原子性：续租是单条条件 `UPDATE`，以 `clock_timestamp()` 计算新到期时间，并同时校验凭证、租约未过期、未超过总上限。
- 过期回收：扫描到过期行后，在与其他写操作相同的锁顺序下重新读取并再次判断过期，然后终态化。
- 暂停、分区、恢复：执行方暂停期间租约到期被回收；恢复后心跳和提交都因凭证失效被拒绝，执行方必须停止并丢弃结果。
- 重复、延迟心跳与并发回收：延迟到达的心跳在过期后失败；回收与心跳竞争同一组行锁，只有一方成功。
- 结论：能区分失联与长任务，崩溃后约 120 秒即可回收，代价是需要迁移、心跳接口和后台扫描。

### 方案 C：暂时保留人工恢复

- 实现成本：零。
- 运维成本：每次卡住都要人发现并操作。
- 风险：当前完全由人通过控制台推动，卡住的步骤在页面上可见；风险目前可控。接入模型或 Agent 后没有人盯着，卡住会无人发现，风险不可接受。
- 定位：适合作为过渡，也是 6D-4 计划第 2 节目前的选择。

### 推荐

**推荐方案 B，按第 15 节“先停用、再凭证与入口限制、再心跳、再回收”分批实施；在自动回收上线前继续以方案 C 过渡。**

- 项目在真实模型接入前必须解决 OI-05 的自动部分，方案 C 不能作为最终方案。
- 方案 A 在人工长步骤和不可预估的模型调用下容易误回收。
- 方案 B 只需要新列、一个心跳接口和一个进程内扫描循环，不需要新服务、队列或外部依赖。
- 无论选 A 还是 B，旧执行方隔离都必须先做。

## 4. 数据模型设计

### 4.1 `workflow_step_runs` 新增列

| 列 | 类型 | 可空 | 默认 | 含义 |
| --- | --- | --- | --- | --- |
| `lease_generation` | `integer` | 否 | `0` | 栅栏令牌。每次为该行发放凭证加 1 |
| `lease_token_hash` | `char(64)` | 是 | 无 | 当前凭证的 SHA-256 十六进制。明文只在发放时返回一次，不入库、不入日志 |
| `lease_expires_at` | `timestamptz` | 是 | 无 | 租约到期时间，数据库时钟 |
| `heartbeat_at` | `timestamptz` | 是 | 无 | 最近一次续租或发放时间，数据库时钟，仅供审计和展示 |
| `deadline_at` | `timestamptz` | 是 | 无 | 不可续的总执行上限，数据库时钟 |
| `lease_required` | `boolean` | 否 | `false` | 该行是否必须携带凭证、按租约执行。只在插入时写入，之后不修改 |

保留现有 `created_at`、`started_at`、`finished_at`。`started_at` 继续表示开始时刻，不承担租约含义。

### 4.2 约束与索引

终态路径必须在同一条 `UPDATE` 中清空 `lease_token_hash`、`lease_expires_at`、`heartbeat_at`、`deadline_at`。`lease_generation` 和 `lease_required` 保留，便于审计。约束保证漏清时写入直接失败，而不是留下悬空租约。

```sql
ALTER TABLE workflow_step_runs
  ADD CONSTRAINT ck_workflow_step_runs_lease_generation
    CHECK (lease_generation >= 0),
  ADD CONSTRAINT ck_workflow_step_runs_lease_token
    CHECK (lease_token_hash IS NULL OR lease_token_hash ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT ck_workflow_step_runs_lease_state CHECK (
    (
      status = 'running' AND lease_required
      AND lease_generation >= 1
      AND lease_token_hash IS NOT NULL
      AND lease_expires_at IS NOT NULL
      AND heartbeat_at IS NOT NULL
      AND deadline_at IS NOT NULL
      AND lease_expires_at <= deadline_at
    )
    OR (
      lease_token_hash IS NULL
      AND lease_expires_at IS NULL
      AND heartbeat_at IS NULL
      AND deadline_at IS NULL
      AND (status = 'running' OR lease_generation = 0 OR lease_required)
    )
  );

CREATE INDEX ix_workflow_step_runs_lease_expiry
  ON workflow_step_runs (lease_expires_at, id)
  WHERE status = 'running' AND lease_required;

CREATE INDEX ix_workflow_step_runs_deadline
  ON workflow_step_runs (deadline_at, id)
  WHERE status = 'running' AND lease_required;
```

`ck_workflow_step_runs_lease_state` 的含义：

- 租约模式的 `running` 行必须同时具备 generation ≥ 1、凭证哈希、到期时间、心跳时间和非空 `deadline_at`，且 `lease_expires_at <= deadline_at`。因此 `deadline_at` 对租约行是强制非空的。
- 其余情况四个租约时间与凭证列必须全部为空。这包括：`pending`、所有终态、人工模式的 `running` 行。
- 人工模式的 `running` 行（`lease_required = false`）还要求 `lease_generation = 0`，即人工模式不发放凭证。

不需要新增复合唯一约束：审计表外键使用现有 `uq_workflow_step_runs_id_workspace (id, workspace_id)`。

### 4.3 截止时间与租约

同时存在，含义不同：

- `lease_expires_at` 表示“执行方还活着”，可以续。续租只能把到期时间推到 `min(当前时间 + 租约时长, deadline_at)`。
- `deadline_at` 表示“这次执行最多允许跑多久”，不能续。

`deadline_at` 只对租约模式有效。第一阶段不为人工模式设置截止时间；人工卡住仍用人工恢复。这样索引谓词、扫描查询和状态约束三者口径一致（第 10.1 节）。

`deadline_at` 的来源：服务端配置 `WORKFLOW_EXECUTION_LIMIT_SECONDS`，默认 3600 秒，取值范围 60 到 86400。在 start 或恢复发放凭证的同一条更新中写入 `clock_timestamp() + limit`。不接受客户端传入，第一阶段也不提供模板级覆盖。

### 4.4 审计表 `workflow_step_run_lease_events`

只追加。第一阶段只记录改变租约状态的事实事件：`issued`、`expired`、`deadline_exceeded`、`released`。成功续租不逐条记录，只更新 `heartbeat_at`。被 fencing 拒绝的请求**不写入**本表（第 7.7 节），因此事件枚举中没有 `rejected_stale`。

完整 DDL 语义：

```sql
CREATE TABLE workflow_step_run_lease_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL,
  workflow_step_run_id uuid NOT NULL,
  lease_generation integer NOT NULL,
  event text NOT NULL,
  actor text NOT NULL,
  occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  CONSTRAINT ck_workflow_step_run_lease_events_generation
    CHECK (lease_generation >= 0),
  CONSTRAINT ck_workflow_step_run_lease_events_event
    CHECK (event IN ('issued', 'expired', 'deadline_exceeded', 'released')),
  CONSTRAINT ck_workflow_step_run_lease_events_actor
    CHECK (actor IN ('manual', 'agent', 'system', 'reaper')),
  CONSTRAINT ck_workflow_step_run_lease_events_pair CHECK (
    (event = 'issued' AND actor IN ('manual', 'agent', 'system'))
    OR (event IN ('expired', 'deadline_exceeded') AND actor = 'reaper')
    OR (event = 'released' AND actor IN ('manual', 'agent', 'system', 'reaper'))
  ),
  CONSTRAINT ck_workflow_step_run_lease_events_detail
    CHECK (jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 2048),
  CONSTRAINT fk_workflow_step_run_lease_events_workspace
    FOREIGN KEY (workspace_id) REFERENCES workspaces (id)
    ON DELETE RESTRICT MATCH SIMPLE,
  CONSTRAINT fk_workflow_step_run_lease_events_run_workspace
    FOREIGN KEY (workflow_step_run_id, workspace_id)
    REFERENCES workflow_step_runs (id, workspace_id)
    ON DELETE RESTRICT MATCH SIMPLE,
  CONSTRAINT uq_workflow_step_run_lease_events_once
    UNIQUE (workflow_step_run_id, lease_generation, event)
);

CREATE INDEX ix_workflow_step_run_lease_events_run_time
  ON workflow_step_run_lease_events (workspace_id, workflow_step_run_id, occurred_at);
```

| 项 | 规则 |
| --- | --- |
| 唯一性 | `UNIQUE (workflow_step_run_id, lease_generation, event)`。第一阶段同一行同一 generation 的同一事件最多发生一次：`issued` 一次；终态事件 `released`、`expired`、`deadline_exceeded` 互斥且各最多一次。重复写入会触发唯一约束，调用方按幂等跳过处理 |
| 跨工作区 | 复合外键 `(workflow_step_run_id, workspace_id)` 保证事件不能引用其他工作区的 attempt |
| 删除策略 | `ON DELETE RESTRICT`。审计行阻止其 attempt 被删除；当前代码没有任何删除 attempt 的路径 |
| `detail` | JSON 对象，序列化后不超过 2048 字节。只允许键：`error_code`、`lease_expires_at`、`deadline_at`、`instance_id`。禁止写入凭证明文、凭证哈希、请求体、错误消息原文 |
| `occurred_at` | 数据库 `clock_timestamp()`，由默认值产生，服务不传入应用时间 |
| 写入时机 | 与引起该事件的状态变更在**同一事务**中插入。事务回滚时事件一起回滚，不会出现“状态没变却有事件” |
| 只追加 | 服务层只执行 `INSERT` 和 `SELECT`，不提供更新或删除接口。第一阶段不增加触发器或独立数据库角色；工作室数据库只有一个应用账号，数据库权限无法区分服务和运维。这一点记为已知限制 |
| 保留 | 第一阶段不自动清理，随 attempt 一起保留。任何清理方案都需要新的设计决定，不在本设计范围内 |

事件与状态的对应：

| 事件 | 何时写入 | actor |
| --- | --- | --- |
| `issued` | 租约模式 start 或恢复发放凭证，与发放更新同一事务 | 该步骤的 `executor_kind` 值（`manual`、`agent`、`system`），表示凭证发给了哪类执行入口，不表示实际操作者身份 |
| `released` | 持有凭证的行通过成功、失败、取消、人工恢复进入终态 | 成功、失败、取消、恢复记该步骤的 `executor_kind`；回收记 `reaper` |
| `expired` | 回收器因租约过期终态化 | `reaper` |
| `deadline_exceeded` | 回收器因超过 `deadline_at` 终态化 | `reaper` |

人工模式（`lease_required = false`）的行没有租约，不写审计事件。

## 5. 时间与参数设计

### 5.1 时钟

1. 发放、续租、过期判断、回收、审计时间全部使用 `clock_timestamp()`。`clock_timestamp()` 是语句执行时的真实时间；`now()` 是事务开始时间，等锁之后不能用后者判断过期。
2. 不使用执行方本机时间做任何最终判定。
3. 终态化时 `finished_at` 使用现有 `_finish_at_expr(started_at)`，即 `GREATEST(clock_timestamp(), started_at)`；`duration_ms` 使用现有 `_duration_ms_expr`；实例汇总使用第 6.3 节的数据库时钟版本。

### 5.2 过期边界

- 租约：`lease_expires_at <= clock_timestamp()` 视为过期。
- 执行方写操作（心跳、成功、失败）：要求 `lease_expires_at > clock_timestamp()` **且** `deadline_at > clock_timestamp()`。
- 回收：`lease_expires_at <= clock_timestamp()` **或** `deadline_at <= clock_timestamp()`。

两侧条件互为否定（`<=` 与 `>`），在租约和截止时间上都不会出现两边都成功或两边都失败的时刻。

### 5.3 续租语句

```sql
UPDATE workflow_step_runs
   SET lease_expires_at = LEAST(clock_timestamp() + :lease_ttl, deadline_at),
       heartbeat_at = clock_timestamp(),
       updated_at = now()
 WHERE id = :id
   AND workspace_id = :workspace_id
   AND status = 'running'
   AND lease_required
   AND lease_generation = :generation
   AND lease_token_hash = :token_hash
   AND lease_expires_at > clock_timestamp()
   AND deadline_at > clock_timestamp();
```

因为 `deadline_at > clock_timestamp()`，`LEAST(...)` 的结果仍然严格大于当前时间。影响行数为 0 时按第 8.3 节判定原因。

### 5.4 执行方终态语句的时间条件

成功和失败的条件更新除状态与凭证外，还必须包含第 5.2 节的两个时间条件（完整语句见第 7.3 节）。因此即使回收循环停摆，超过截止时间的成功或失败也会被拒绝。

### 5.5 时钟跳变

PostgreSQL 使用操作系统时钟。向后跳可能让已过期租约短暂显得有效，向前跳可能提前回收。判定、续租、回收都读同一个数据库时钟，不会出现双方判断不一致。运维要求：本机开启系统时间同步。

### 5.6 数据库不可用

- 所有写操作失败，API 返回 5xx。
- 执行方心跳失败时退避重试；到本地估计的租约到期仍未续上，就主动停止执行并丢弃结果。本地估计只用于“提前放弃”，最终判定仍以数据库为准。
- 扫描循环记录错误，下一轮重试。
- 数据库恢复后，过期行在下一轮被回收，不需要补偿逻辑。

### 5.7 参数公式与默认值

```text
lease_ttl >= (max_missed_heartbeats + 1) * heartbeat_interval + scan_interval + margin
```

推导：最后一次成功心跳在时刻 0。之后最多连续丢失 `max_missed_heartbeats` 次，下一次心跳在 `(max_missed_heartbeats + 1) * heartbeat_interval`。这次心跳可能因为网络和调度再延迟 `margin`。扫描最多晚 `scan_interval` 才发现过期。租约必须长于这个总和，活跃执行方才不会被回收。

| 参数 | 配置名 | 默认 | 范围 |
| --- | --- | --- | --- |
| 租约时长 | `WORKFLOW_LEASE_TTL_SECONDS` | 120 | 30–3600 |
| 心跳间隔 | `WORKFLOW_HEARTBEAT_INTERVAL_SECONDS` | 30 | 5–600 |
| 允许连续丢失次数 | 固定 | 2 | — |
| 扫描间隔 | `WORKFLOW_REAPER_INTERVAL_SECONDS` | 15 | 5–300 |
| 余量 | `WORKFLOW_LEASE_MARGIN_SECONDS` | 10 | 1–300 |
| 总执行上限 | `WORKFLOW_EXECUTION_LIMIT_SECONDS` | 3600 | 60–86400 |

默认值校验：`(2 + 1) × 30 + 15 + 10 = 115 ≤ 120`。另外要求 `execution_limit >= lease_ttl`，否则 start 时就要把租约截断到上限。

第一稿的“租约 90 秒、心跳 30 秒、允许丢失两次”不满足公式：第三次心跳落在 90 秒，正好是严格过期边界。配置校验在应用启动时执行，不满足时拒绝启动回收器并在日志中报错；API 仍可启动，但回收器状态记为 `config_invalid`。

## 6. 状态机、终态原因与模式

### 6.1 原因码

不新增状态枚举。自动回收把 attempt 终态化为 `failed`，用 `error_code` 区分原因：

| 原因码 | 含义 | 触发 | 固定消息 |
| --- | --- | --- | --- |
| `user_cancel` | 用户取消 | 已有 | 无 |
| `manual_recovery` | 人工恢复放弃 | 已有 | 已有 |
| `worker_lost` | 租约过期，执行方失联 | 回收器 | `lease expired before the executor reported a result` |
| `execution_timeout` | 超过总执行上限，即使心跳正常 | 回收器 | `execution exceeded its deadline` |
| `retry_exhausted` | 自动重试次数用尽 | **第一阶段不使用** | — |

回收时若 `deadline_at <= clock_timestamp()`，原因记 `execution_timeout`；否则记 `worker_lost`。两个条件同时成立时优先记 `execution_timeout`，因为此时续租本来就不可能成功。

### 6.2 回收后的状态变化

- attempt：`running` → `failed`，写入 `finished_at`、`duration_ms`、`error_code`、固定 `error_message`，清空第 4.2 节列出的租约列。
- 实例：数据库时钟汇总把实例改为 `failed`，`finished_at` 为汇总时刻。
- 自动重试：第一阶段不做。实例 `failed` 后沿用现有 retry 接口。
- 超时或失联后：行已是 `failed`，人工恢复不适用，应使用 retry。
- 取消与回收的先后：以行锁串行化。取消先提交，行已 `cancelled`，回收跳过；回收先提交，实例 `failed`，之后取消返回 422 `workflow_instance_closed`，与现有“failed 不能取消”一致。
- 审计：attempt 的 `error_code`、`finished_at` 加上审计表中的 `expired` 或 `deadline_exceeded` 事件。

### 6.3 数据库时钟汇总

新增服务内部函数 `_aggregate_at_db_clock(session, instance, steps)`，语义与现有 `_aggregate` 相同，只是把实例 `UPDATE` 的 `finished_at` 改为 SQL 表达式：

```python
finished = case(
    (WorkflowInstance.started_at.is_(None), func.clock_timestamp()),
    else_=func.greatest(func.clock_timestamp(), WorkflowInstance.started_at),
)
```

回收路径只调用这个版本。现有成功、失败、恢复继续使用应用时钟汇总，本设计不改它们；这是已有行为，记入第 16 节。

### 6.4 模式

| 模式 | 判定 | 凭证 | 心跳 | 截止时间 | 回收 |
| --- | --- | --- | --- | --- | --- |
| 人工 | 行的 `lease_required = false` | 不发放，响应 `lease: null` | 不需要；对人工行调用心跳返回 422 `lease_not_required` | 无 | 不回收，卡住用人工恢复 |
| 租约 | 行的 `lease_required = true` | start 或恢复时发放一次 | 必须，按心跳间隔 | start 或恢复时写入 | 过期或超时后回收 |

模式只看行上持久化的 `lease_required`，不看请求参数，也不在请求处理时重新读取 `executor_kind`。

## 7. 执行凭证与栅栏（fencing）

### 7.1 `lease_required` 的赋值与切换

**赋值规则：** `lease_required` 只在 attempt 行插入时写入一次，之后任何路径都不修改。插入点是领取、重试和人工恢复插入新行。

**`lease_mode_enabled` 开关：** 服务端布尔配置 `WORKFLOW_LEASE_MODE_ENABLED`。迁移后默认 `false`。只有第 15 节的启用门槛全部满足后才能在一次受控重启中改为 `true`。

插入时的取值：

| 开关 | 步骤 `executor_kind` | 新行 `lease_required` |
| --- | --- | --- |
| `false` | 任意 | `false` |
| `true` | `manual` | `false` |
| `true` | `agent` 或 `system` | `true` |

步骤的 `executor_kind` 在步骤有 attempt 后不可变（第 1.1 节），所以取值依据是稳定的。

**历史行与在途行：**

- 迁移把所有现有行置为 `lease_required = false`，不根据 `executor_kind` 推断。现有数据库允许 `agent`/`system` 步骤，服务也不限制人工执行它们，所以不能假设“现有行都是人工模式”。
- 开关切换时已经存在的行保持原值。`false` 的在途行按人工模式完成：不需要凭证，不回收。
- 永远不把已有行从 `false` 改为 `true`。在途执行方没有凭证也没有心跳，翻转会导致它立刻失去提交能力。
- 开关从 `true` 改回 `false` 时，已经是 `true` 的在途行继续按租约模式执行，直到终态；回收器只要数据库里存在 `lease_required = true` 且 `running` 的行就必须继续运行。

**切换期间的安全边界：**

1. 开关为 `false` 时，所有新行都是人工模式，行为与当前完全一致，旧控制台可用。
2. 开关为 `true` 时，未带凭证能力的调用方不能执行 `agent`/`system` 步骤：成功和失败要求凭证（第 8.3 节）。这要求新控制台已经上线，这是启用门槛之一。
3. 旧控制台在开关开启后尝试 `agent`/`system` 步骤，会在 start 之后的成功或失败处被拒绝，行最终被回收。为缩短这种卡住，开关只能在新控制台部署并点验之后打开。
4. 回收器只处理 `lease_required = true` 的行，因此开关开启前回收器即使运行也找不到候选。

### 7.2 凭证发放

只对 `lease_required = true` 的行发放：

- 服务端生成 32 字节随机值（`secrets.token_urlsafe(32)`），只保存 SHA-256。
- start：`lease_generation` 从 0 变为 1。
- 人工恢复：插入的新行在同一事务中直接以 `running`、`lease_generation = 1` 写入凭证、租约和截止时间。新行天然与旧行隔离。
- 如果未来允许同一行重新发放凭证，必须把 generation 加 1，旧凭证立即失效。第一阶段没有这条路径：start 只能作用于 `pending` 行。

start 与恢复都在同一条条件更新或同一条插入中原子写入 generation、哈希、到期时间、心跳时间和截止时间：

```sql
UPDATE workflow_step_runs
   SET status = 'running',
       started_at = clock_timestamp(),
       lease_generation = lease_generation + 1,
       lease_token_hash = :token_hash,
       heartbeat_at = clock_timestamp(),
       deadline_at = clock_timestamp() + :execution_limit,
       lease_expires_at = clock_timestamp() + LEAST(:lease_ttl, :execution_limit),
       updated_at = now()
 WHERE id = :id AND workspace_id = :workspace_id
   AND status = 'pending' AND lease_required AND lease_generation = 0;
```

租约模式的 start 使用数据库时钟写 `started_at`。人工模式的 start 保持现有应用时钟写法。

### 7.3 写操作校验

心跳、成功、失败，以及随成功写入的成果，都在同一事务、持有 `_lock_execution` 全部行锁之后，以条件更新同时校验并写入。成功的条件更新：

```sql
UPDATE workflow_step_runs
   SET status = 'succeeded',
       finished_at = GREATEST(clock_timestamp(), started_at),
       duration_ms = GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (GREATEST(clock_timestamp(), started_at) - started_at)) * 1000))::bigint,
       lease_token_hash = NULL,
       lease_expires_at = NULL,
       heartbeat_at = NULL,
       deadline_at = NULL,
       updated_at = now()
 WHERE id = :id AND workspace_id = :workspace_id
   AND status = 'running'
   AND (
     NOT lease_required
     OR (
       lease_generation = :generation
       AND lease_token_hash = :token_hash
       AND lease_expires_at > clock_timestamp()
       AND deadline_at > clock_timestamp()
     )
   );
```

失败的条件更新相同，只是终态列改为 `failed`、`error_code`、`error_message`。

规则：

- `lease_required` 从数据库行读取，不从请求传入。人工行携带凭证时忽略凭证，保持现有控制台行为。
- `:generation` 和 `:token_hash` 在租约行缺少凭证时为 `NULL`，比较结果为未知，条件不成立，更新影响 0 行。服务在更新前按第 8.3 节先给出明确错误。
- 影响行数不是 1 则回滚整个事务，成果不会写入，实例不会汇总。校验与写入是同一条 `UPDATE`，没有先校验后写入的间隙。
- 成功写成果发生在这条更新之后、同一事务之中，所以受同一条件保护。

### 7.4 不能只在入口校验

- 成果写入在 `succeed_step_run` 的同一事务中，受第 7.3 节条件更新保护。
- 审核提交、成果新版本等后续操作针对成果版本，不接受执行凭证。旧执行方无法通过成功接口创建成果，因此无法影响审核链路。
- 将来如果执行方在成功之外单独写成果，该接口也必须要求凭证并在同一事务内校验。

### 7.5 旧执行方场景

```mermaid
sequenceDiagram
    participant A as 执行方 A
    participant API
    participant DB
    participant R as 回收循环
    participant B as 执行方 B
    A->>API: start（取得凭证 g=1）
    API->>DB: 条件更新写入哈希与租约
    API->>DB: 提交成功
    API-->>A: 返回凭证
    A--xAPI: 卡死，停止心跳
    R->>DB: 加锁，确认租约过期
    R->>DB: 旧行 failed/worker_lost，实例 failed，提交
    B->>API: retry + start（新行，新凭证 g=1）
    B->>API: succeed（新行凭证）
    API->>DB: 新行 succeeded
    A->>API: succeed / fail / heartbeat（旧行，旧凭证）
    API->>DB: 前置检查：旧行已非 running
    API-->>A: 422 workflow_step_run_transition，结果丢弃
```

若 A 在回收提交之前、租约刚过期时提交：前置检查看到行仍是 `running`，条件更新因 `lease_expires_at > clock_timestamp()` 不成立而影响 0 行，返回 409 `lease_expired`。两种情况都不会写入。

旧执行方重复请求同样被拒绝；重复请求不产生新的状态变化。

### 7.6 归档与凭证

项目或选题归档后，成功、失败、心跳走 `_lock_execution`，在加锁后因归档被拒绝（422 `project_archived` 或 `content_idea_archived`）。租约行因此无法再续租或提交，租约到期后由回收器终态化（第 10.3 节）。旧执行方之后的任何提交都被归档拒绝或被终态拒绝，不会写入。

### 7.7 被拒绝请求的记录

第一阶段不把被 fencing 拒绝的请求写入审计表。原因：拒绝发生在将被回滚的事务中，若与主事务同写会被一起回滚；另开事务写入又会让一次重复提交产生多次审计写入，并可能被恶意放大。拒绝通过结构化应用日志记录：`run_id`、`workspace_id`、请求中的 generation、拒绝原因码，不记录凭证或哈希。审计表只记录第 4.4 节的事实事件。

## 8. API 合同（设计，未实现）

### 8.1 接口变化

| 接口 | 变化 |
| --- | --- |
| `POST /workflow-step-runs/{id}/start` | 在服务内提交后响应。租约行响应增加 `lease: {generation, token, expires_at, deadline_at, heartbeat_interval_seconds}`，`token` 只在这一次 200 响应中返回；人工行 `lease: null` |
| `POST /workflow-step-runs/{id}/heartbeat` | 新增。请求 `{generation, token}`；成功 200 返回新的 `expires_at` |
| `POST /workflow-step-runs/{id}/succeed`、`/fail` | 请求增加可选 `lease: {generation, token}` |
| `POST /workflow-step-runs/{id}/recover` | 新行是租约模式时，提交后在响应中返回新凭证；人工模式 `lease: null`。同键重放返回 200，`lease: null`，不再次发放凭证 |
| 执行详情 `GET .../execution` | attempt 增加 `lease_required`、`lease_generation`、`lease_expires_at`、`heartbeat_at`、`deadline_at`，不返回凭证或哈希 |

错误体沿用现有 `{code, message}` 结构。

### 8.2 start 的事务与提交顺序

start 改为与重试、取消、恢复相同的服务内提交，凭证只在持久化确认之后返回：

```text
1. 在事务外生成明文凭证和哈希；明文只保存在本次调用的局部变量中。
2. 开启事务，_lock_execution 加锁；实例已关闭则 422。
3. 读取行：状态不是 pending 则 422 workflow_step_run_transition。
4. 行 lease_required = false：执行现有 start 更新，lease 为空。
   行 lease_required = true：执行第 7.2 节条件更新；影响行数不是 1 则回滚并 422。
5. 租约行在同一事务插入 issued 审计事件。
6. 提交。提交阶段 40001 且确认已回滚：409 serialization_failure。提交结果不确定：500 uncertain_commit，不返回凭证。
7. 重新读取已提交的行并关闭只读事务（_reload_after_commit）。重新读取失败：500 uncertain_commit，不返回凭证。
8. 以上全部成功后，路由才构造响应并放入明文凭证。
```

失败处理：

| 失败点 | 数据库状态 | 客户端看到 | 后续 |
| --- | --- | --- | --- |
| 第 2–5 步出错 | 回滚，行仍 `pending`，generation 仍为 0 | 对应 4xx/5xx | 可以重新 start，产生新凭证 |
| 第 6 步提交失败且确认回滚 | 行仍 `pending` | 409 或 500 | 可以重新 start |
| 第 6 步提交结果不确定 | 可能已提交，也可能未提交 | 500 `uncertain_commit`，无凭证 | 客户端重新 start。若已提交，start 返回 422 `workflow_step_run_transition`。租约行随后租约到期被回收；人工行用人工恢复 |
| 第 6 步已提交，第 7 步失败 | 已 `running`，哈希已保存 | 500，无凭证 | 同上 |
| 响应在网络中丢失 | 已 `running` | 客户端未拿到凭证 | 同上 |

凭证丢失后不重新发放：重新发放需要改变 generation 并作废可能已经送达的凭证，属于新的恢复语义，第一阶段不做。租约模式的丢失凭证由租约到期自动回收，这正是租约机制的用途。

`get_db` 在服务内已提交的会话上再次提交是空操作；如果路由在服务返回后抛错，`get_db` 的回滚只影响之后的只读事务。

恢复发放凭证使用同样的顺序：`_recover_write_once` 已经在服务内提交并重新读取，只在这两步成功后把凭证放入返回结果；同键重放路径不生成凭证。

### 8.3 成功、失败、心跳的判定顺序

服务在持锁并读取行之后，按以下顺序判定，命中即返回，不再继续：

| 顺序 | 条件 | 成功/失败 | 心跳 |
| --- | --- | --- | --- |
| 1 | 请求体形状错误（字段类型、多余字段） | 422（Pydantic） | 422 |
| 2 | 请求体不是合法 UTF-8 | 400 | 400 |
| 3 | 行不存在或不属于当前工作区 | 404 `workflow_step_run_not_found` | 404 |
| 4 | 项目已归档 | 422 `project_archived` | 422 |
| 5 | 选题已归档 | 422 `content_idea_archived` | 422 |
| 6 | 实例已关闭 | 422 `workflow_instance_closed` | 422 |
| 7 | 行状态不是 `running`（含重复提交、回收后迟到、取消后迟到、恢复后迟到） | 422 `workflow_step_run_transition` | 422 `workflow_step_run_transition` |
| 8 | 人工行 | 成功/失败：忽略 `lease`，按现有规则执行 | 422 `lease_not_required` |
| 9 | 租约行未携带 `lease` | 422 `lease_required` | 422 `lease_required` |
| 10 | generation 或令牌哈希与行不一致 | 409 `lease_lost` | 409 `lease_lost` |
| 11 | `deadline_at <= clock_timestamp()` | 409 `deadline_exceeded` | 409 `deadline_exceeded` |
| 12 | `lease_expires_at <= clock_timestamp()` | 409 `lease_expired` | 409 `lease_expired` |
| 13 | 条件更新影响 0 行（并发下状态或时间在检查后变化） | 重新读取并按本表从第 6 步重新判定一次；仍不满足则 409 `lease_lost` | 同左 |

说明：

- 终态行按第 4.2 节清空了凭证哈希，所以服务无法再区分“重复提交”和“旧凭证迟到”。第 7 步统一先于凭证检查，二者都返回 422 `workflow_step_run_transition`，与现有重复提交的合同一致。客户端收到 422 后必须重新读取执行详情，不能当作可重试错误。
- 凭证哈希仍保留在 `lease_generation` 供诊断，但不用于终态行的错误区分。
- 第 11 步先于第 12 步：截止时间已过时，租约通常也已过期，原因以截止时间为准。

## 9. 事务与锁顺序

### 9.1 业务路径

| 操作 | 锁 | 归档 | 提交 |
| --- | --- | --- | --- |
| start | `_lock_execution` | 归档拒绝，维持现状 | 服务内提交（第 8.2 节） |
| 心跳 | `_lock_execution` | 归档拒绝 | 服务内提交 |
| 成功、失败 | `_lock_execution` | 归档拒绝，维持现状 | 维持现状，由 `get_db` 在响应后提交 |
| 回收单行 | 候选查询不加锁；处理时使用第 9.2 节清理锁 | 归档不拒绝 | 服务内提交 |

心跳和回收锁定的资源与成功、失败相同且顺序一致，不产生新的锁环。候选查询只读，不使用 `FOR UPDATE SKIP LOCKED`，因为那会跳过项目到实例的锁等级。

如果未来要求心跳不加全链路锁，需要修改锁模块，允许只锁单个 attempt 行。本设计不采用。

### 9.2 锁模块的最小改造（设计要求，本轮不实施）

现有 `lock_project` 和 `lock_content_idea` 在取得行锁后对归档抛错（第 1.5 节）。回收必须能处理归档项目或选题下的过期行，所以第一稿“完全不修改 `workflow_locks.py`”的结论撤回。最小改造在实施批次 OI-05-L 中单独完成并单独审查：

- 在 `workflow_locks.py` 新增两个函数，例如 `lock_project_for_cleanup` 和 `lock_content_idea_for_cleanup`：
  - 与现有函数使用相同的等级检查、相同的 `_lock_project_row` / `_lock_idea_row`（`FOR UPDATE`）、相同的 `workflow_write` 事务和 `lock_timeout`。
  - 行不存在时抛出与现有函数相同的 NotFound 错误。
  - **不**因 `status == "archived"` 抛错，而是返回该行，由调用方决定。
- 不修改现有 `lock_project`、`lock_content_idea`、`lock_instance_chain` 的行为。现有业务路径继续拒绝归档。
- 新增服务内部函数 `_lock_execution_for_cleanup`，锁顺序与 `_lock_execution` 完全一致，只是前两步改用清理函数。它只被回收路径调用。
- 锁等级不变：清理函数取得的仍是 project 和 content_idea 等级的同一把行锁，因此归档操作（项目归档锁项目行，选题归档先锁项目再锁选题）与回收仍然串行。

## 10. 回收流程

### 10.1 候选查询

```sql
SELECT id, workflow_instance_id
  FROM workflow_step_runs
 WHERE workspace_id = :workspace_id
   AND status = 'running'
   AND lease_required
   AND (lease_expires_at <= clock_timestamp() OR deadline_at <= clock_timestamp())
 ORDER BY LEAST(lease_expires_at, deadline_at), id
 LIMIT 50;
```

- 谓词与第 4.2 节两个部分索引一致。
- `deadline_at` 对租约行强制非空，所以 `LEAST` 不会遇到空值。
- `id` 作为稳定的并列排序键，保证同一批候选顺序可重复。

### 10.2 单行处理

每个候选使用独立会话和独立事务：

```text
1. 开启事务，进入 workflow_write（lock_timeout 2s）。
2. _lock_execution_for_cleanup：项目 → 选题 → 模板 → 实例 → 该实例全部 attempt。
3. 以 populate_existing 重新读取目标行。
4. 重新判断：status = 'running' AND lease_required AND (lease_expires_at <= clock_timestamp() OR deadline_at <= clock_timestamp())。
   不满足：回滚，记为 skipped。
5. 条件更新：
   UPDATE workflow_step_runs
      SET status = 'failed',
          finished_at = GREATEST(clock_timestamp(), started_at),
          duration_ms = GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (GREATEST(clock_timestamp(), started_at) - started_at)) * 1000))::bigint,
          error_code = CASE WHEN deadline_at <= clock_timestamp() THEN 'execution_timeout' ELSE 'worker_lost' END,
          error_message = 对应固定消息,
          lease_token_hash = NULL, lease_expires_at = NULL, heartbeat_at = NULL, deadline_at = NULL,
          updated_at = now()
    WHERE id = :id AND workspace_id = :workspace_id AND status = 'running' AND lease_required
      AND (lease_expires_at <= clock_timestamp() OR deadline_at <= clock_timestamp());
   影响行数不是 1：回滚，记为 skipped。
6. 实例状态为 running 时，调用 _aggregate_at_db_clock。实例已 failed 或其他状态时不改实例。
7. 插入审计事件：deadline 已过记 deadline_exceeded，否则记 expired；actor = reaper；detail 含 error_code、回收前的 lease_expires_at、deadline_at、instance_id。
8. 提交。提交阶段错误按现有 _commit_write 规则处理：确认回滚则记为 failed_candidate，下一轮重试。
```

这里的时间表达式与现有 `_finish_at_expr`、`_duration_ms_expr` 等价，实施时直接复用这两个函数。

```mermaid
flowchart TD
    S[回收循环每 15 秒] --> K{本轮取得咨询锁？}
    K -- 否 --> W[跳过本轮]
    K -- 是 --> Q[第 10.1 节只读候选查询，限 50 行]
    Q --> C[逐个候选，每个独立事务]
    C --> L[清理锁：项目→选题→模板→实例→全部 attempt]
    L --> R{锁内重读仍 running 且仍过期？}
    R -- 否 --> N[skipped]
    R -- 是 --> U[条件更新 failed，清空租约列]
    U --> A[_aggregate_at_db_clock]
    A --> E[审计事件，提交]
    L -- 锁超时 --> T[记 lock_timeout，继续下一个]
    L -- 行缺失或其他错误 --> X[记录错误，回滚，继续下一个]
    C --> F[释放咨询锁]
```

### 10.3 归档项目或选题下的回收

- 回收不受归档状态影响。清理锁取得项目和选题行锁但不拒绝归档，保证与归档操作串行，并阻止回收期间状态变化。
- 归档先提交：回收照常终态化过期的租约行，实例汇总为 `failed`。
- 回收先提交：归档照常进行。
- 归档后仍未过期的租约行：执行方的心跳已被归档拒绝，租约到期后下一轮回收。
- 归档项目或选题下的人工模式运行行：维持现状，本设计不自动回收，也不提供新的人工恢复入口。这是现有归档规则的已知缺口，记入第 16 节，不在 OI-05 范围内扩大处理。

### 10.4 单个候选的错误隔离

| 错误 | 处理 |
| --- | --- |
| `lock_timeout`（55P03） | 回滚，计数加一，继续下一个候选 |
| 实例、项目或选题不存在 | 回滚，记录错误，继续下一个 |
| 审计唯一约束冲突 | 说明该事件已记录；回滚并重新读取行，行已非 `running` 则记 skipped |
| 其他数据库错误或连接断开 | 回滚，记录错误，继续下一个；连接断开时本轮剩余候选停止，下一轮重新查询 |
| 未预期异常 | 记录堆栈，继续下一个候选；单个候选的异常不终止本轮 |

### 10.5 幂等

- 两个回收者处理同一行：第二个在行锁上等待，锁内重读发现已非 `running`，跳过。
- 回收重复执行：候选查询不再选中已终态的行。
- 回收后重新执行：使用现有 retry，产生新 attempt。

## 11. 故障场景矩阵

| 场景 | 结果 |
| --- | --- |
| 回收与成功同时 | 同一组行锁串行。成功先提交：回收锁内重读发现非 `running`，跳过。回收先提交：成功在第 8.3 节第 7 步返回 422 `workflow_step_run_transition`，成果不写入 |
| 回收与失败同时 | 同上 |
| 成功晚于租约或截止时间，回收尚未运行 | 成功在第 11 或 12 步返回 409 `deadline_exceeded` 或 `lease_expired`；回收随后终态化 |
| 成功晚于截止时间，租约因续租仍有效，回收停摆 | 条件更新的 `deadline_at > clock_timestamp()` 不成立，409 `deadline_exceeded` |
| 回收与取消同时 | 同一实例锁串行。取消先：行已 `cancelled`，回收跳过。回收先：实例 `failed`，取消 422 `workflow_instance_closed` |
| 回收与人工恢复同时 | 恢复先：旧行已 `failed`/`manual_recovery`，回收跳过；恢复产生的新租约行持有新凭证。回收先：旧行 `failed`/`worker_lost`，恢复 422，调用方改用 retry |
| 旧执行方与新执行方同时提交 | 针对不同的行，各自受行状态和凭证保护；旧行已终态，旧提交返回 422 |
| 旧执行方在租约过期后恢复并提交成功、失败、心跳、成果 | 回收前：409 `lease_expired` 或 `deadline_exceeded`。回收后或新执行方已完成后：422 `workflow_step_run_transition`。任何情况成果数不变，新行状态不变 |
| 凭证错误但行仍在运行 | 409 `lease_lost` |
| 项目或选题归档后租约过期 | 心跳、成功、失败被归档拒绝；回收使用清理锁终态化，实例 `failed`；归档状态不变 |
| 归档与回收同时 | 项目或选题行锁串行，二者都成功，最终归档且过期行已终态化 |
| 两个 API 实例或多轮回收 | 咨询锁保证同一时刻只有一轮回收；即使咨询锁失效，行锁和条件更新仍保证同一行只被终态化一次 |
| 心跳与回收同时 | 行锁串行。心跳先：回收重读发现未过期，跳过。回收先：心跳 422。两者在过期边界上只有一方满足条件 |
| 心跳恰在 `deadline_at` 之后到达 | 409 `deadline_exceeded`，不续租 |
| start 提交失败或结果不确定 | 不返回凭证；行保持 `pending` 或已 `running` 但无人持有凭证；后者租约到期被回收（第 8.2 节） |
| start 已提交、响应丢失后客户端重发 start | 422 `workflow_step_run_transition`，不产生第二份凭证 |
| API 进程重启 | 租约和状态都在数据库中；咨询锁随连接断开释放；重启后回收循环继续；执行方在租约内恢复心跳即可 |
| 数据库暂时不可用 | 心跳失败，执行方退避重试，超过本地估计租约后停止；恢复后过期行被回收 |
| 回收器持锁后进程崩溃 | 数据库检测到连接断开，会话结束，会话级咨询锁自动释放；下一个实例或重启后的进程可以取得锁 |
| 连接池复用 | 咨询锁只在专用连接上持有，轮末显式解锁；解锁失败则废弃该连接，锁随连接关闭释放（第 12.2 节） |
| 执行方长时间暂停后恢复 | 租约已过期并被回收；恢复后的心跳和提交返回 422 或 409，执行方丢弃结果 |
| 同一请求重复发送 | 成功、失败重复：行已非 `running`，422。心跳重复：凭证有效且未过期时再次续租，幂等。回收重复：跳过 |

## 12. 后台调度

### 12.1 方案比较

| 方案 | 评价 |
| --- | --- |
| FastAPI 进程内后台循环 | 最简单；当前单进程部署足够；随 API 一起启停 |
| 独立调度进程 | 多一层部署和守护；单机阶段收益小 |
| 数据库轮询 | 无论哪种进程都需要轮询；关键是条件更新和锁，不是进程形态 |
| n8n | 当前没有任何流程定义；把核心状态回收交给外部编排工具会让事务和锁边界跨进程，难以测试。不建议承担回收 |

**第一阶段推荐：API 进程内的后台循环。** 不使用会话级锁加普通连接池的组合，改为下面的专用连接方案。

### 12.2 咨询锁：专用连接与生命周期

第一稿的会话级 `pg_try_advisory_lock` 没有规定连接归属和释放。普通池化连接上取得的会话锁不会因 `Session.commit()` 或 `Session.close()` 释放，连接带着锁回到池中后，后续轮次可能永远取不到锁（审查 P1-04）。

改为：

1. 回收器在启动时从引擎 `connect()` 检出**一条专用连接**，整个进程生命周期内只由回收器使用，不用于任何业务查询。
2. 每轮开始：在该连接上执行 `SELECT pg_try_advisory_lock(:key)`，`:key` 为固定的 64 位常量（由 `"ai-media-studio:workflow-reaper"` 的哈希确定，写入代码常量）。
   - 返回 false：本轮跳过，记录 `lock_busy`。
   - 返回 true：执行第 10 节。
3. 每轮结束（包括异常）：在 `finally` 中执行 `SELECT pg_advisory_unlock(:key)`。
   - 解锁返回 true：本轮结束。
   - 解锁抛错或返回 false：调用 `connection.invalidate()`，连接被关闭并丢弃，锁随数据库会话结束而释放；下一轮重新检出连接。
4. 候选处理使用**另外的**普通会话（第 10.2 节），咨询锁连接只负责互斥，不参与业务事务。因此候选事务的提交、回滚与咨询锁无关。

故障行为：

| 情况 | 结果 |
| --- | --- |
| 某轮中途抛异常 | `finally` 解锁；连接仍可用则继续下一轮 |
| 数据库断开 | 连接失效，会话结束，锁自动释放；下一轮重连，重连失败则记录错误并等待下一轮 |
| 应用关闭 | 停止循环，等待当前候选事务结束，解锁，关闭专用连接 |
| 进程被强杀 | 数据库检测到 TCP 断开后结束会话，锁释放 |
| 多个 API 实例 | 只有一个实例取得锁并回收；其他实例每轮记录 `lock_busy` |
| 锁被遗留连接持有 | 专用连接在 `pool_pre_ping` 之外由回收器自己检测；解锁失败即废弃连接，不会把持锁连接交回任何池 |

不采用事务级 `pg_try_advisory_xact_lock`：每个候选是独立事务，事务级锁只能覆盖单个候选，无法表达“同一时刻只有一轮回收”，而且锁会占用候选事务的连接。会话级锁加专用连接更直接。

### 12.3 启动、注入与测试隔离

- 回收器通过应用工厂注入：会话工厂、专用连接的引擎、启用开关、轮询参数。`lifespan` 不直接调用全局 `get_engine()`。
- 配置 `WORKFLOW_REAPER_ENABLED` 默认 `false`。只有显式开启且第 5.7 节参数校验通过时才启动。
- 测试配置默认关闭回收器。`TestClient` 进入 `lifespan` 时不启动任何访问 `DATABASE_URL` 的后台任务。测试回收器的用例显式传入隔离 PostgreSQL 夹具的会话工厂和引擎。
- 增加探针测试：在测试配置下启动应用，断言回收器未启动，并断言没有建立到工作室库的连接。

### 12.4 运行参数

- 重启：循环随进程启动，无需持久化游标。
- 积压：每轮最多处理 50 行，剩余下一轮继续。
- 频率与压力：默认 15 秒一轮；部分索引使查询只扫租约模式的运行行。
- 调度器失联：执行方在租约或截止时间之后的写入仍被第 7.3 节的条件拒绝，调度器停摆不会导致错误写入，只延迟状态更新。状态通过第 12.5 节观测。

### 12.5 可观测性（OI-05-F）

回收器在进程内存中维护：`state`（`disabled`、`config_invalid`、`running`、`stopping`）、`started_at`、`last_attempt_at`、`last_success_at`、`last_error`（脱敏）、`last_reclaimed_count`、`lock_busy_count`。

- 启动宽限：`started_at` 之后的前 3 个扫描周期内不告警。
- 告警条件：超过 3 个扫描周期没有 `last_success_at` 更新。
- 暴露方式：新增只读接口返回上述摘要，不放进现有健康检查；健康检查保持只返回存活状态。设置页通过该接口读取。
- 事件循环整体被阻塞时，进程内状态无法自报；这种情况通过前端请求超时发现，记为已知限制。

## 13. 测试计划

### 13.1 单元测试（不连数据库）

- 参数公式校验：默认值通过；90 秒租约配 30 秒心跳被拒绝；边界值。
- 凭证哈希与常量时间比较。
- 第 8.3 节判定顺序函数：按顺序命中各错误码。
- 候选排序表达式在两个时间相等时按 `id` 稳定排序。

### 13.2 真实 PostgreSQL 集成测试

1. 租约正常续约，`lease_expires_at` 前移且不超过 `deadline_at`，`heartbeat_at` 更新。
2. 租约过期后回收：行 `failed`/`worker_lost`，实例 `failed`，租约列清空，审计事件存在。
3. 未过期租约不能被回收。
4. 回收后通过 retry 重新领取并执行成功。
5. 旧执行方迟到成功被拒，成果数为 0。
6. 旧执行方迟到失败被拒。
7. 超过 `deadline_at`、租约仍因续租有效时，成功、失败、心跳都被拒；回收原因 `execution_timeout`。
8. `deadline_at` 恰好等于数据库当前时间的边界：写入被拒，回收选中。
9. 凭证错误、缺失、旧 generation 的心跳和提交分别返回第 8.3 节规定的错误码。
10. 重复心跳幂等；重复回收幂等；重复成功返回 422。
11. 成果随成功写入受凭证保护；审核链路不受旧执行方影响。
12. 项目归档、选题归档后，过期租约行被回收；归档状态不变；归档后心跳和提交仍被拒绝。
13. 同一批候选中混合正常行、归档行、锁被占用的行，每个候选独立处理，其他候选不受影响。
14. start 提交失败（注入提交异常）：不返回凭证，行仍 `pending`，重新 start 成功。
15. start 提交结果不确定或响应前重新读取失败：返回 500，不返回凭证，不产生第二份凭证。
16. 开关为 `false` 时新行全部 `lease_required = false`，旧控制台调用方式行为不变；开关为 `true` 时 `agent`/`system` 步骤的无凭证成功被 422 `lease_required` 拒绝。
17. 开关切换前任一行保持原 `lease_required`，在途 `false` 行可以无凭证完成。
18. 应用时钟比数据库快或慢时，回收后 attempt 和实例都满足时间约束。
19. 迁移升级、降级、再升级；存在 `lease_required = true` 的 `pending` 或 `running` 行时降级被拒绝。
20. 审计表约束：跨工作区外键被拒，重复事件被唯一约束拒绝，`detail` 超过 2048 字节被拒。

### 13.3 并发测试（双 Session、真实锁等待）

21. 心跳与回收并发。
22. 成功与回收并发。
23. 失败与回收并发。
24. 取消与回收并发。
25. 人工恢复与回收并发。
26. 归档与回收并发。
27. 两个回收循环并发处理同一行。
28. 旧执行方与新执行方同时提交。

### 13.4 故障与压力测试

29. 回收器在某轮取得咨询锁后注入异常：连接归还或保持后，下一轮仍能取得锁并继续回收。
30. 解锁失败时专用连接被废弃，锁被释放。
31. 模拟数据库断开：心跳返回错误，回收器记录错误，恢复后正常。
32. 模拟 API 重启：重建应用后过期行被回收。
33. 测试配置下启动应用，回收器不启动，不连接工作室库。
34. 压力：数百个活动行下扫描耗时和锁等待在可接受范围。

## 14. 数据库迁移方案

独立迁移，单独审查，不与业务代码同一批提交。

- 新修订号 `<new>`，`down_revision = '9c4e7b2a1d60'`。
- 升级顺序：
  1. `workflow_step_runs` 增加第 4.1 节各列，带默认值。现有行 `lease_generation = 0`、`lease_required = false`，其余列为空。
  2. 增加第 4.2 节约束和两个部分索引。
  3. 创建 `workflow_step_run_lease_events` 表、约束和索引（第 4.4 节）。
  4. 不修改 `ck_workflow_step_runs_times`。
- 兼容合同：
  - 所有迁移前的行一律按 `lease_required = false` 处理，不推断执行类型。
  - 迁移后、OI-05-B 之前的旧应用代码不读取新列，行为不变；但旧代码的成功、失败不会清空租约列，所以一旦 OI-05-B 以后的代码已经产生租约行，就不能回退到旧代码（见回滚顺序）。
- 测试变更：
  - `apps/api/tests/test_b2_scope.py`：`_MIGRATIONS` 和 `test_no_new_alembic_migration_was_added` 是 B2-1 阶段“没有新增迁移”的守卫，新增迁移后必然失败。OI-05-A 中把这个断言改为当前阶段的迁移集合，或在确认 B2-1 守卫已完成历史使命后，把该测试移出常规回归并在迁移审查记录中说明。不能直接删除而不留记录。
  - `apps/api/tests/test_content_workflow_schema.py`：它验证历史修订 `9c4e7b2a1d60` 的升级和降级，以及对工作室库停在 `e6b14c9f2a73` 的只读检查。OI-05-A 不修改它的历史断言；如果工作室库届时已升级，该只读前提由人工确认。
  - `apps/api/tests/test_asset_status_migration.py`：验证更早修订 `e6b14c9f2a73`，与本次迁移无关，不修改。
  - 新增 OI-05 迁移测试：在临时库上从 `9c4e7b2a1d60` 升级到 `<new>`，校验列、默认值、约束、索引、审计表外键和唯一约束；降级回 `9c4e7b2a1d60` 后校验新列、新表消失且原有数据不变；再次升级；插入 `lease_required = true` 的 `pending` 行和 `running` 行时分别验证降级被拒绝；已有业务数据在升级后保持原状态且 `lease_required = false`。
- 回滚前置条件，按顺序执行：
  1. 停止回收器并确认没有正在运行的回收事务。
  2. 把应用回退到不引用新列和新表的版本（OI-05-A 对应的版本），并确认所有 API 进程已重启。
  3. 确认不存在 `status IN ('pending', 'running') AND lease_required` 的行。
  4. 确认接受删除审计表中的全部历史事件；需要保留时先导出。
  5. 以上任一条件不满足则拒绝降级。
- 降级顺序：删除审计表及其索引，删除两个部分索引，删除第 4.2 节约束，删除第 4.1 节各列。
- 执行：先在隔离测试库验证升级、降级和再升级；工作室库迁移需要单独批准，本设计不执行。

## 15. 分阶段实施计划

| 批次 | 修改范围 | 数据库影响 | 风险 | 测试要求 | 独立审查 | 验收标准 |
| --- | --- | --- | --- | --- | --- | --- |
| OI-05-A 迁移与模型 | 新列、约束、索引、审计表、模型、迁移测试调整 | 新增迁移 | 中 | 13.2 第 19、20 项；现有全部测试不回归 | 必须 | 升级、降级、再升级通过；有租约活动行时降级被拒；现有行为不变 |
| OI-05-B 凭证、fencing 与入口 | start 服务内提交并发放凭证；成功、失败按第 8.3 节校验；`lease_required` 赋值规则与开关（默认关闭）；所有终态路径清空租约列 | 无 | 高 | 13.2 第 5、6、7、9、11、14–17 项 | 必须 | 开关关闭时旧控制台行为不变；开关开启的测试中旧凭证和过期写入无法改变 attempt、实例或成果 |
| OI-05-C 心跳与续租 | 心跳接口、第 5.3 节续租、参数校验 | 无 | 中 | 13.2 第 1、8、9、10 项 | 必须 | 过期与截止边界正确，续租原子，租约不超过截止时间 |
| OI-05-L 锁模块清理接口 | `workflow_locks.py` 新增两个清理锁函数，不改现有函数 | 无 | 中 | 锁顺序、归档行可加锁、现有归档拒绝不变的锁测试 | 必须 | 现有锁测试全部通过；清理函数遵守相同等级 |
| OI-05-D 自动回收 | 回收器、专用连接咨询锁、清理锁、数据库时钟汇总、审计、注入与测试开关 | 无 | 高 | 13.2 第 2–4、12、13、18 项；13.3 全部；13.4 第 29–33 项 | 必须 | 过期行（含归档下）被回收，未过期不被回收，并发只有一方生效，咨询锁不泄漏 |
| OI-05-E 控制台接入 | start 后保存凭证，成功、失败携带凭证，按间隔心跳，显示租约 | 无 | 中 | Vitest、浏览器点验 | 必须 | 新控制台能完成 `agent`/`system` 步骤；旧页面流程不回归 |
| 启用门槛 | 受控重启，打开 `WORKFLOW_LEASE_MODE_ENABLED` 和 `WORKFLOW_REAPER_ENABLED` | 无 | 高 | 启用后冒烟：新步骤发放凭证、心跳续租、停止心跳后被回收 | 必须 | E 已验收；数据库中不存在旧应用进程；回收器状态为 `running` |
| OI-05-F 监控与运维 | 第 12.5 节状态接口、日志 | 无 | 低 | 13.4 第 31、32 项 | 可选 | 调度停摆可见，启动宽限内不误报 |
| OI-05-G 全链路回归 | 全部后端、前端、并发、压力 | 无 | 中 | 全部 | 必须 | OI-05 关闭条件全部满足 |

依赖顺序：A → B → C → L → D → E → 启用门槛 → F → G。B 和 C 在开关关闭期间不影响现有控制台；D 在启用前可以部署但默认关闭。每批结束即停，等待验收。没有 fencing（B）和锁清理接口（L）就不能部署回收（D）。

## 16. 风险、成本与暂不处理

- 成本：一次迁移、一个锁模块小批次、约 5 个后端批次、1 个前端批次、一次启用操作，外加各批审查。
- 风险：参数不当导致误回收；本机时钟跳变；开关切换时新旧控制台并存；start 响应丢失后要等租约到期才回收。
- 暂不处理：自动重试与 `retry_exhausted`；模板级最大尝试次数和模板级截止时间；Agent 执行方；多实例部署（只预留咨询锁）；外部告警；人工步骤的截止时间；被拒绝请求写入审计表；审计表自动清理。
- 已知缺口，不在本设计范围内修改：
  1. 归档项目或选题下的人工模式运行行，取消和恢复都被归档拒绝，会一直保持 `running`。这是现有归档规则的结果，需要单独决定。
  2. 成功、失败、人工恢复的实例汇总仍使用应用时钟。回收路径使用数据库时钟，现有路径保持不变。
  3. 成功和失败仍由 `get_db` 在响应后提交。它们不返回一次性秘密，保持现状。
- 已在本轮定稿的参数：租约 120 秒、心跳 30 秒、扫描 15 秒、余量 10 秒、总执行上限 3600 秒，均可通过配置调整并受第 5.7 节公式约束。未来模型调用时长确认后只需调整配置。
