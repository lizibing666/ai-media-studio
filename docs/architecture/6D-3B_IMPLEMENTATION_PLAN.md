# 6D-3B 实施计划：业务服务层与工作流基础能力

状态：待技术负责人确认。确认前不修改业务代码、模型、迁移、测试或工作室数据库。

日期：2026-12-18

依据：

- `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`（最高依据）
- `docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`
- `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md`
- `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md`
- `docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md`
- `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md`

6D-3A 已验收。代码迁移 head 是 `9c4e7b2a1d60`。本计划不改变已批准的表、列、约束和历史迁移。

## 0. 需要先确认的补齐规则

正式设计第 14 节写明：实例何时汇总为 `succeeded` 或 `failed`、取消时如何处理活动子尝试、向已归档项目或选题写入，数据库都不能跨行保证，也还没有完整算法。下面四条是本计划为 6D-3B 补上的服务算法。它们不新增表或列。若确认时要改，只改本文，不先写代码。

1. **步骤按 `position` 线性推进。** 数据库允许多个不同步骤同时处于活动状态，正式设计也没有步骤依赖图。6D-3B 的服务只允许领取「前序步骤的最新尝试都已 `succeeded`」的下一步。不实现并行分支。
2. **实例汇总只看每个步骤的最新尝试。** 全部最新尝试为 `succeeded` 时，实例从 `running` 变为 `succeeded`。存在 `failed` 且没有 `pending`/`running` 时，实例从 `running` 变为 `failed`。`succeeded` 和 `cancelled` 没有出边。`failed -> running` 只发生在显式重试插入新尝试的同一事务。
3. **取消不是恢复事务。** 取消 `draft` 或 `running` 实例时，把该实例上仍为 `pending`/`running` 的尝试终态化为 `cancelled`，不插入新尝试。`failed` 不能改成 `cancelled`，因为状态图没有这条边。`succeeded` 不能取消。
4. **归档检查分两层。** 已归档项目拒绝该项目下选题、实例、节点执行、成果和审核的一切写入。已归档选题拒绝新实例、新节点执行、新成果和成果状态迁移。工作流模板属于工作区，不因项目或选题归档而冻结。模板自身仍按发布规则冻结。

另外两条实现选择也请一并确认：

- 只有 `published` 模板可以创建实例。`draft` 仍可编辑；`archived` 不能作为新实例的模板。已有实例继续指向创建时的 `workflow_definition_id`。
- 本阶段审核接口只接受 `reviewer_kind = human`、`reviewer_ref = local`、来源节点为空。`submitted` 上的 `approve` 把成果改为 `accepted`；`request_changes` 把成果改为 `rejected`。两者都和审核插入在同一事务。`apply = false` 时只留痕，不改成果状态。不创建 AI 审核，也不调用模型。

## 1. 当前目录结构

后端在 `apps/api`。没有独立的 repository 包，也没有通用异常框架。

| 位置 | 现状 |
| --- | --- |
| `app/main.py` | FastAPI 应用。CORS 允许 `GET`、`POST`、`PATCH`、`DELETE` |
| `app/api/v1/router.py` | 前缀来自配置，默认 `/api/v1`。挂载 health、projects、tasks、executions、assets |
| `app/api/deps.py` | 工作区只取 `slug = local`。客户端若传 `workspace_id` 查询参数，返回 422 |
| `app/db/session.py` | 一个请求一个 `Session`。无异常则 `commit`，有异常则 `rollback` |
| `app/services/` | `projects.py`、`video_tasks.py`、`executions.py`、`assets.py`。领域异常定义在各自模块，服务 `flush`，路由把异常映射成 HTTP |
| `app/schemas/` | Pydantic 2 请求和响应 |
| `app/models/` | 五张既有表加七张工作流表。新表没有 ORM relationship |
| `alembic/versions/` | `a2b4954af564`、`e6b14c9f2a73`、`9c4e7b2a1d60` |
| `tests/` | pytest。业务测试走 FastAPI TestClient；6D-3A 结构测试使用临时 PostgreSQL 库 |

前端 `apps/web` 只有工作室首页和模拟数据，没有工作流页面。`prompts/` 只有 `.gitkeep`。`agents/` 只有职责目录占位。没有登录、用户表或行级安全。

现有服务约定，6D-3B 继续沿用：

- 路由不写 SQL。服务不抛 `HTTPException`。
- 错误体是 `{"code": "...", "message": "..."}`。
- 找不到资源为 404，唯一约束和活动冲突为 409，状态与归属不合法为 422，本地工作区未初始化为 503。
- 写操作使用 `SELECT ... FOR UPDATE`，并加 `populate_existing=True`。
- 列表默认 `page=1`、`page_size=20`，最大 100。未指定状态时，项目列表默认隐藏 `archived`。工作流列表同样默认隐藏已归档选题和已归档模板；显式传入状态时只查该状态。
- 不引入新的服务框架、依赖注入容器或 Repository 基类。

计划中的新文件仍放在现有目录：

- `app/services/content_ideas.py`
- `app/services/workflow_definitions.py`
- `app/services/workflow_instances.py`
- `app/services/workflow_step_runs.py`
- `app/services/artifact_versions.py`
- `app/services/review_records.py`
- `app/services/workflow_locks.py`（唯一的锁顺序实现）
- `app/services/prompt_files.py`
- 对应的 `app/schemas/` 与 `app/api/v1/` 模块
- `tests/test_content_ideas.py` 等业务测试，以及 `tests/workflow_db.py` 隔离库夹具

## 2. 已有能力与待建设能力

已有：

- 本地工作区、项目、视频任务、任务执行、素材元数据。
- 项目行锁、任务行锁、素材版本分配和归档锁。
- 任务执行的活动唯一、尝试号和终态不可回退。这是节点执行的既有参照，但 6D-3B 不修改这条状态机。
- 七张工作流表和全部已批准约束。成果不可变、父版本必须是直接前驱、已发布模板不可改、节点恢复，都还不是数据库行为。

待建设：

- 选题、模板、实例、节点执行、成果版本、人工审核的服务和人工操作接口。
- 第 5.6 节十项成果验收。
- 第 5.2 节已发布模板冻结。
- 第 8.1 节短事务恢复。本阶段恢复之后不调用模型，事务外工作为空，由人工再次调用完成接口。
- 第 0 节补齐的汇总、取消和归档规则。
- 提示词路径打开时的符号链接和 TOCTOU 防护。

明确不做：真实模型调用、Agent 自动执行、自动发布、队列、供应商表、`ai_invocations`、第八张表、`VideoTask` 改造、前端页面、工作室库迁移。

## 3. 接口设计

所有路径都在 `/api/v1` 下。工作区来自 `get_local_workspace`。路径和请求体都不接受 `workspace_id`。资源查询一律带 `workspace_id`，跨项目返回 404，避免泄露另一项目的存在。

### 3.1 选题

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/projects/{project_id}/content-ideas` | 创建。状态只允许 `draft` 或 `active` |
| GET | `/projects/{project_id}/content-ideas` | 分页列表 |
| GET | `/content-ideas/{idea_id}` | 详情 |
| PATCH | `/content-ideas/{idea_id}` | 只改 `title`、`brief`。已归档拒绝 |
| POST | `/content-ideas/{idea_id}/archive` | `draft` 或 `active` 改为 `archived`。重复归档返回当前行 |

### 3.2 模板

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/workflow-definitions` | 创建 `draft`。`version` 由服务分配，客户端不能指定 |
| GET | `/workflow-definitions` | 按 slug、状态分页 |
| GET | `/workflow-definitions/{definition_id}` | 定义和步骤 |
| PATCH | `/workflow-definitions/{definition_id}` | 仅 `draft` 可改 `title`、`description` |
| PUT | `/workflow-definitions/{definition_id}/steps` | 仅 `draft` 可整体替换步骤。步骤 `id` 由服务生成 |
| POST | `/workflow-definitions/{definition_id}/publish` | `draft -> published`。至少一步。第二个已发布版本由部分唯一索引拒绝 |
| POST | `/workflow-definitions/{definition_id}/archive` | 仅 `published -> archived` |
| POST | `/workflow-definitions/{definition_id}/new-version` | 复制为同一 slug 的下一个 `draft`，步骤使用新 `id` |

### 3.3 实例

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/content-ideas/{idea_id}/workflow-instances` | 绑定一个 `published` 定义，状态 `draft` |
| GET | `/content-ideas/{idea_id}/workflow-instances` | 列表 |
| GET | `/workflow-instances/{instance_id}` | 详情，含步骤最新尝试 |
| POST | `/workflow-instances/{instance_id}/cancel` | 按第 9 节取消 |

不提供修改 `workflow_definition_id` 的接口。

### 3.4 节点执行

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/workflow-instances/{instance_id}/step-runs` | 领取下一步或按幂等键返回已有活动尝试 |
| POST | `/workflow-step-runs/{run_id}/start` | `pending -> running`。短事务后立即提交 |
| POST | `/workflow-step-runs/{run_id}/succeed` | 仅当前仍为 `running` 时写终态；可同时创建成果 |
| POST | `/workflow-step-runs/{run_id}/fail` | 仅 `running -> failed` |
| POST | `/workflow-step-runs/{run_id}/retry` | 旧行已是终态时只插入新尝试 |
| POST | `/workflow-step-runs/{run_id}/recover` | 旧行仍为 `running` 时执行第 8.1 节 |

`trigger = automated` 不由这些人工接口写入。领取使用 `manual`，重试和恢复使用 `retry`。

### 3.5 成果

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/content-ideas/{idea_id}/artifact-versions` | 创建新版本。不接受客户端指定的 `version` 和 `parent_version_id` |
| GET | `/content-ideas/{idea_id}/artifact-versions` | 可按 `artifact_type`、`artifact_key` 过滤 |
| GET | `/artifact-versions/{artifact_id}` | 详情 |
| POST | `/artifact-versions/{artifact_id}/submit` | `draft -> submitted`。只更新 `status`、`updated_at` |

没有内容 PATCH。更换正文只能再调用创建接口。

### 3.6 审核

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/artifact-versions/{artifact_id}/reviews` | 人工审核。`apply=true` 时按第 0 节迁移状态；`apply=false` 时只插入记录 |
| GET | `/artifact-versions/{artifact_id}/reviews` | 该版本的审核历史 |

创建新版本后，旧审核仍指向旧 `artifact_version_id`。

### 3.7 提示词读取

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| GET | `/prompt-files/{prompt_key:path}` | 按第 10 节读取。路径非法为 422，文件不存在为 404，符号链接为 422 |

该接口只读文件，不写数据库。

## 4. 服务层设计

每个聚合一个模块，函数签名与现有服务相同：`session`、`workspace_id`、资源 id、Pydantic 载荷。路由只做异常到 HTTP 的映射。

共享模块只做两件事：

- `workflow_locks.py`：按固定顺序加锁，并在锁内检查项目和选题是否已归档。
- `prompt_files.py`：校验并打开提示词。数据库 CHECK 不能代替这次打开。

服务拒绝的写入不会先改对象再抛异常。状态变更使用条件更新，受影响行数不是 1 就回滚。`IntegrityError` 只映射已知约束名；未知约束继续抛出。映射前先 `rollback`，与现有执行记录服务一致。

成果创建只有 `create_artifact_version` 一个入口。人工接口和节点成功接口都调用它。节点成功、成果插入、实例汇总在同一个事务。

审核状态变更只有 `review_records` 服务能做，并且更新语句的白名单只有 `status` 和 `updated_at`。

模板内容修改只有定义服务能做，并且先确认状态仍是 `draft`。发布和归档是单独函数，不接受标题或步骤字段。

本阶段不给七张新表补 ORM relationship。服务使用显式查询，避免加载闭环和隐式写入。

## 5. 事务与锁策略

锁顺序固定为：

1. `projects`
2. `content_ideas`
3. `workflow_definitions`（仅模板写入或创建实例时）
4. `workflow_instances`
5. `workflow_step_runs`（多行时按 `id` 排序）
6. 成果版本分配使用选题锁，不再回头锁项目

已经持有后面的锁时，不再获取前面的锁。模板写入不锁项目和选题。实例写入不在锁住实例之后再锁模板内容行；创建实例时，模板锁发生在实例插入之前。

每次写事务开始时设置本地 `lock_timeout = 2s`。锁等待超时映射为 409，错误码 `lock_timeout`。不使用咨询锁，也不使用 Redis。

版本分配：

1. 锁项目，确认未归档。
2. 锁选题，确认未归档。
3. 在锁内读取该逻辑成果的 `max(version)` 和对应行。
4. 没有行则版本为 1、父版本为空。已有行则版本为 `max + 1`，父版本只能是该行。
5. 插入后提交。`uq_artifact_versions_logical` 冲突则整笔回滚并返回 409，不把冲突改成更新。

节点尝试号在实例锁内取 `max(attempt_number) + 1`。活动唯一索引和幂等唯一约束是最后防线。

`get_db` 在请求成功时提交。服务里的 `flush` 失败必须先回滚，避免半成品留到外层提交。一个请求只做一段短事务。领取、开始、成功、失败、重试、恢复、取消各自独立提交。任何路径都不在持锁期间调用模型、读大文件或等待外部系统。提示词读取接口本身不持有业务行锁。

## 6. 状态机

四套状态保持正式设计第 6 节，不增加状态值。

模板：

- `draft` 可改标题、说明和步骤。
- `draft -> published` 之后只能 `published -> archived`。
- 归档不改步骤，也不改已有实例的定义外键。

实例：

- 新建为 `draft`，`started_at` 和 `finished_at` 都为空。
- 第一次成功领取把 `draft` 改为 `running`，并写入 `started_at`。
- `running -> succeeded`、`running -> failed`、`running -> cancelled` 按第 0 节和第 9 节。
- `failed -> running` 只和显式重试插入新尝试在同一事务发生。
- `succeeded`、`cancelled` 拒绝领取、开始、成功、失败、重试和恢复。

节点：

- 领取新的第一次尝试时写入 `pending`。
- `pending -> running` 由开始接口完成，写入 `started_at`，`finished_at` 和 `duration_ms` 仍为空。
- `running` 才能进入 `succeeded`、`failed` 或 `cancelled`。
- 终态行不能改回 `pending` 或 `running`。
- 恢复事务插入的新行直接是 `running`，因为提交后就允许人工完成。这与第 8.1 节一致。
- 时间字段必须满足现有 `ck_workflow_step_runs_times` 和 `ck_workflow_instances_times`。服务在写入前组装合法组合，不靠数据库报错来试探。

成果：

- 新行一律 `draft`，不继承旧版本的 `accepted` 或 `rejected`。
- `draft -> submitted` 由提交接口完成。
- `submitted -> accepted` 和 `submitted -> rejected` 只由审核事务完成。
- `accepted` 和 `rejected` 不能回到 `draft`。
- 所有状态的内容列都不可更新。

审核记录没有状态字段。插入后不更新 `artifact_version_id`、`project_id`、`workflow_instance_id`、`source_step_run_id`、`decision` 和 `comment`。

## 7. 成果版本链

逻辑成果是 `(workspace_id, content_idea_id, artifact_type, artifact_key)`。不同组合从 1 各自编号。

创建规则：

- 服务生成 `version` 和 `parent_version_id`。请求里出现这两个字段则 422。
- v1 的父版本为空。vN 的父版本必须是 vN-1 的 `id`，不能是更早版本，也不能是自身。
- 父版本的选题、类型和逻辑键与新行相同。数据库外键还会拒绝跨选题和跨工作区。
- 新行 `status = draft`。
- 正文和附件满足现有载荷 CHECK：有 `body` 时必须有 `content_format`，或者提供同一项目的 `asset_id`。
- 若请求带 `content_sha256`，服务按正文重新计算并比对。不一致则 422，不写入。

不可变：

- 不提供内容更新函数，路由也不注册内容 PATCH。
- 测试会直接检查服务模块没有更新 `title`、`body`、`content_format`、`content_sha256`、`asset_id`、身份列和 `parent_version_id` 的路径。
- `submitted`、`accepted`、`rejected` 同样不能改这些列。
- 提交和审核的 SQL 只设置 `status`、`updated_at`，并带 `AND status = :expected`。

并发：

- 两个事务为同一逻辑成果创建版本时，选题行锁使它们串行。
- 成功结果必须是连续版本，例如 1 和 2，不能都是 1，也不能出现 1 和 3。
- 先成功的正文在后一个事务提交后保持不变。
- 测试另开一条不拿选题锁的插入，证明 `uq_artifact_versions_logical` 仍会拒绝重复版本号。

审核绑定：

- 审核插入时写入当时的 `artifact_version_id`。
- 之后创建 v2，v1 的审核行仍指向 v1。

## 8. 模板版本管理

- 新建 slug 的第一个版本是 1，状态 `draft`。
- 新版本在同一工作区和 slug 的行锁内取 `max(version) + 1`。客户端不能指定版本。
- `draft` 可以改标题、说明，也可以整体替换步骤。替换时删除旧步骤并插入新步骤，旧步骤 `id` 不保留。
- 若该定义已经被实例引用，拒绝替换和内容修改。正常路径下只有 `published` 能被引用，因此草稿没有实例。
- 发布使用条件更新 `status = 'draft'`。部分唯一索引保证同一 slug 只有一个 `published`。
- 发布后拒绝修改标题、说明、`position`、`step_key`、`title`、`role`、`executor_kind`、`prompt_key`。
- 要改流程必须调用新版本接口。新定义和新步骤都是新 `id`。
- 已有实例的 `workflow_definition_id` 不变。归档旧的已发布版本不影响这些实例。
- 步骤 `prompt_key` 在写入前用与数据库相同的规则校验。不先做 URL 解码。

`executor_kind` 可以保存 `agent` 或 `system`，但本阶段不会因为这个值自动执行。领取仍是人工接口。

## 9. 节点恢复和取消传播

领取：

1. 锁项目、选题、实例。
2. 项目或选题已归档则拒绝。
3. 实例是 `succeeded` 或 `cancelled` 则拒绝。
4. 目标步骤必须属于实例创建时的定义，并且前序步骤的最新尝试都是 `succeeded`。
5. 该步骤已有 `pending` 或 `running`：幂等键相同则返回该行；不同则 409。
6. 最新尝试已 `succeeded`：普通领取拒绝。只有显式重试才分配新尝试和新幂等键。
7. 没有历史尝试：插入 `attempt_number = 1`、`trigger = manual`、`status = pending`。幂等键由客户端提供，空字符串由数据库 CHECK 拒绝。
8. 若实例仍是 `draft`，同一事务改为 `running`。
9. 提交并释放锁。此事务不读提示词文件，不调用模型。

开始、成功、失败：

- 重新按同一顺序加锁。
- 条件更新限定当前状态。行数不是 1 就回滚。
- 成功时可以调用 `create_artifact_version`。成果、节点终态和实例汇总一起提交。
- 迟到的成功请求若发现行已不是 `running`，返回 422，不覆盖终态，不补写成果。

显式重试：

- 旧行已经是 `failed`、`cancelled` 或 `succeeded` 时，不修改旧行。
- 插入新的 `pending` 尝试、新的 `attempt_number`、新的幂等键、`trigger = retry`。
- 实例若是 `failed`，同一事务改为 `running`。
- 旧行若仍是 `running`，这个接口拒绝，调用方必须改走恢复。

恢复，对应正式设计第 8.1 节第 1 到第 7 步：

1. 一个短事务。
2. 锁实例，再锁这条仍应为 `running` 的旧行。
3. 旧行已不是 `running` 则回滚并停止，不插入新行。
4. 条件更新把旧行改为 `failed` 或调用方指定的 `cancelled`，同时写 `error_code`、`error_message`、`finished_at`、`duration_ms`。`error_message` 不接受密钥字段。行数不是 1 则回滚。
5. 插入新的 `running` 尝试，写 `started_at`，`trigger = retry`，不复用旧幂等键。
6. 任一步失败则整笔回滚，旧行恢复为原来的 `running`。
7. 提交。事务外不调用模型。
8. 之后由人工调用新行的成功或失败接口。只有新行仍是 `running` 才允许落库。

取消：

1. 锁项目、选题、实例。
2. 只有 `draft` 和 `running` 可以取消。`failed`、`succeeded`、`cancelled` 拒绝。
3. 按 `id` 锁定该实例全部 `pending` 和 `running` 尝试。
4. 条件更新为 `cancelled`，时间字段满足 CHECK。不插入新尝试，不写成果。
5. 实例改为 `cancelled` 并写 `finished_at`。`draft` 取消时 `started_at` 保持为空。
6. 同一事务提交。已取消实例不能再领取。

汇总在每次节点终态、重试和恢复事务的末尾执行，不单独开异步任务：

- 仍有 `pending` 或 `running`：实例保持 `running`。
- 没有活动尝试，且至少一个最新尝试为 `failed`：`running -> failed`。
- 定义中的每一步都有最新尝试且全部为 `succeeded`：`running -> succeeded`。
- 不把 `succeeded` 或 `cancelled` 改回 `running`。

## 10. 提示词文件安全

数据库规则保持不变：

```text
prompt_key IS NULL
OR (
  char_length(prompt_key) <= 512
  AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$'
)
```

服务层额外规定：

- 使用与 CHECK 相同的整段匹配。不先 URL 解码，不只判断 `prompts/` 前缀。
- 根目录是仓库内固定的 `prompts/`，由配置解析为绝对路径并 `realpath`。请求不能另给根目录。
- 去掉固定前缀 `prompts/` 后，剩余路径段逐段用 `openat` 从根目录文件描述符打开。每一段使用 `O_NOFOLLOW`。任一符号链接直接拒绝。
- 最后一段打开后只从文件描述符读取。读取前用 `fstatat(..., AT_SYMLINK_NOFOLLOW)` 比对设备和 inode。不一致则视为替换，拒绝读取。
- 不允许用户输入绝对路径、反斜杠、`..`、空段或仓库外路径。拼接结果必须仍落在已解析的根目录内。
- 文件不存在返回 404。这不放宽路径规则。
- 不把文件内容写入日志。`prompt_sha256` 只有在成功读到字节后才计算；本阶段领取事务不读文件。

测试使用临时目录，不使用工作室里的真实素材。覆盖合法 md/txt、`..`、符号链接指向根外、目录中间的符号链接、打开后替换为符号链接，以及超长路径。

## 11. 测试方案

新增数据库测试使用独立 PostgreSQL 16.16 容器，发布到本机随机端口，库名匹配 `wf6d3b_[0-9a-f]{16}`。容器不挂载工作室数据卷。测试结束后删除容器。

夹具拒绝以下连接：

- 主机不是 `127.0.0.1`、`localhost` 或 `::1`。
- 库名不是本次生成的 `wf6d3b_` 名称。
- 连接串等于应用配置里的 `DATABASE_URL`。

测试不查询、不迁移、不创建对象到工作室库。6D-3A 现有夹具本次不动，避免把隔离改造扩成无关重构。

| 模块 | 必测行为 |
| --- | --- |
| 选题 | 同项目创建成功；跨项目 404；归档项目不能创建或修改；归档选题拒绝后续成果写入 |
| 模板 | 草稿可改；发布后标题、说明和步骤字段不可改；新版本使用新 id；旧实例仍指向旧定义；第二个 published 返回 409 |
| 成果 | 第 5.6 节十项各有一条测试。包括内容列拒绝、已审核状态拒绝、新版本不继承 accepted、跳号、指向 v1、自引用、并发连续版本、审核不跟随到 v2 |
| 审核 | 人工审核闭合到成果的项目和工作区；`request_changes` 没有意见时 422；`apply=false` 不改状态；并发审核不能把同一 `submitted` 改成两个结果 |
| 节点 | 相同幂等键返回同一行；不同幂等键在活动期间 409；终态不能变回 running；尝试号递增；旧幂等键不能复用 |
| 恢复 | 旧 running 先终态再插入新 running；插入失败时旧行仍是 running；并发恢复只有一方成功；迟到成功被拒绝 |
| 取消 | 活动尝试变为 cancelled；不产生新尝试；已取消实例不能领取；succeeded 不能取消；failed 不能直接取消 |
| 汇总 | 全部成功后实例 succeeded；一步失败后实例 failed；重试后 failed 回到 running；succeeded 不能被失败上报退回 |
| 提示词 | 第 10 节的路径、符号链接和 TOCTOU 用例 |
| 回归 | `apps/api` 全量 pytest。既有项目、任务、执行和素材测试必须继续通过 |

并发测试使用两个独立 Session 和 PostgreSQL，不用线程里的假锁。

## 12. 开发批次与验收标准

每批结束都停。运行该批测试和全量后端测试，检查 diff，不提交 Git，并生成 `ai-media-studio-6D-3B-review.zip`。ZIP 排除 `.env`、虚拟环境、缓存和 `.git`。

| 批次 | 内容 | 验收 |
| --- | --- | --- |
| 0 | 本文 | 技术负责人确认第 0 节。确认前不写业务代码 |
| 1 | 锁助手、归档守卫、提示词打开、隔离测试库 | 不增加业务路由。提示词安全测试通过。夹具无法连上配置中的工作室库 |
| 2 | 选题服务和接口 | 归档项目禁写。跨项目 404 |
| 3 | 模板服务和接口 | 草稿可编辑，已发布不可编辑，实例保留旧版本 |
| 4 | 成果与人工审核 | 第 5.6 节十项和并发测试通过。没有内容更新路由 |
| 5 | 实例、领取、重试、恢复、取消、汇总 | 第 8.1 节和第 0 节算法通过。事务内没有模型调用 |
| 6 | 全量回归、实施报告、审查 ZIP | 全量 pytest 通过。diff 不含迁移、VideoTask 状态机和密钥 |

任一批发现必须改表才能实现时，停止该批并回报，不自行加迁移。

## 13. 数据库是否需要变更

不需要新的 Alembic 迁移。

原因：

- 七张表、复合外键、唯一约束、CHECK 和部分唯一索引已经表达了数据库能强制的部分。
- 不可变、直接前驱、模板冻结、汇总、取消和归档禁写都是服务规则。正式设计明确不为此加触发器或新表。
- 恢复所需列已经存在：`error_code`、`error_message`、`finished_at`、`duration_ms`、`attempt_number`、`idempotency_key`。
- 审核的项目闭合已经由三组复合外键完成。

禁止修改 `a2b4954af564`、`e6b14c9f2a73`、`9c4e7b2a1d60`，也禁止改已批准约束的强度。冗余索引保持原样。

## 14. 兼容性风险

- 工作室库可能仍停在 `e6b14c9f2a73`。新接口在该库上会因缺表失败。6D-3B 不升级工作室库。本地若要手工试用，需要单独获准后再迁移。
- `docs/TECHNICAL_ARCHITECTURE.md`、`docs/DATABASE_DESIGN.md` 和 `docs/PROJECT_OVERVIEW.md` 仍有「业务表尚未创建」的旧句。正式设计第 14 节要求当时不改这些文件。本阶段继续不改，避免把文档修订混进服务实现。
- `get_db` 的外层提交要求服务在约束失败时先回滚。新服务必须沿用执行记录服务的写法。
- 现有 6D-3A 测试夹具会读取配置库并在同一 PostgreSQL 服务器上建临时库。新测试不复用这套夹具。
- 模板和工作流实例不引用 `video_tasks`。成片状态机保持原样。
- 没有用户身份。审核人固定记为 `local`。这不表示已经完成授权。
- 绕过服务的直接 SQL 仍可改已发布模板和成果正文。验收范围是服务和接口，不把数据库触发器补回来。
