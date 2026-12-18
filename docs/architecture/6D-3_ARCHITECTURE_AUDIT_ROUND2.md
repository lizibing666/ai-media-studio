# 6D-3 正式架构设计第二轮独立验收报告

审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`  
第一轮审查：`docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`  
审查日期：2026-12-18

本次验收同时核对了真实代码、Alembic 历史迁移、项目数据库只读元数据，并在独立的临时 PostgreSQL 16.16 环境中先执行项目现有迁移 `a2b4954af564 -> e6b14c9f2a73`，再执行按正式设计生成的七张新表、全部索引与约束 SQL。临时数据库和容器均已删除，未修改项目数据库。

## 1. 总体结论

**总体结论：有条件通过。**

七张新表和 `assets` 唯一约束在 PostgreSQL 16 中全部可以创建。所有复合外键的引用列、列顺序、类型、空值语义和目标唯一键均匹配；跨 Workspace、跨 Project、跨 Workflow Definition 的主要拼接均被数据库拒绝；没有发现阻止建表或造成跨工作区泄漏的结构性 P0 缺陷。

但当前设计不能判定为无条件通过：

1. **P0：超时恢复规则与活动唯一索引直接矛盾。** 正式设计第 722 行要求旧的 `running` 行保持 `running` 时“按第 7 节创建新尝试”，而第 376-378 行的活动唯一索引禁止同一步骤存在第二条 `pending`/`running` 记录。独立 PostgreSQL 验证确认该恢复动作必然被唯一索引拒绝。
2. **P1：审核来源没有闭合到项目和选题。** `review_records` 的两个外键只分别校验 `workspace_id`，同一工作区内可以把项目 A 的成果审核指向项目 B 的节点执行。独立 SQL 已复现该写入成功。
3. **P1：若干声明为不变量的规则没有落实层。** 已发布工作流及步骤不可原地修改、成果内容不可变、父版本号顺序等，要么没有数据库约束，要么尚未明确分配给 6D-3B 服务和测试。

因此，当前设计的**表结构已经具备进入 6D-3A 的基础**，但必须先修订 P0 文本并冻结两项会影响表/约束的 P1 决策，随后才能按第 11 节范围开始 6D-3A。不能按当前文本无条件进入实现。

## 2. 第一轮 12 项整改逐项验收

| # | 整改项 | 结论 | 验收依据 |
| --- | --- | --- | --- |
| 1 | 七张表名称和职责统一 | **通过** | 正式设计第 23-35 行统一列出 `content_ideas`、`workflow_definitions`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`，并明确不建第八张表；第 757-773 行范围一致。七张表均在临时 PostgreSQL 成功创建。 |
| 2 | 选题和实例移除单值 `video_task_id` | **通过** | 正式设计第 35、144、248-259、749、771 行明确两个表都不保存 `video_task_id`，`VideoTask` 留在现有成片链路，未来用独立关联表表达一对多。实际代码 `apps/api/app/models/video_task.py:31-76` 未受影响。 |
| 3 | 成果版本支持 `artifact_type`、`artifact_key` 和独立版本链 | **通过** | 正式设计第 439-472 行定义逻辑成果键及 `uq_artifact_versions_logical`；第 556 行按逻辑成果查询版本。独立 SQL 验证 `script/main v1` 与 `script/main v2` 可建立独立版本序列。 |
| 4 | 记录 `parent_version_id` 和完整来源 | **通过** | 正式设计第 447-457 行列出父版本、来源实例和来源节点；第 474-511 行用复合外键闭合当前项目、选题、实例和节点。独立 SQL 验证跨逻辑成果父版本被拒绝。父版本链的服务校验缺口见第 7 节。 |
| 5 | 工作流模板采用 `slug + version` | **通过** | 正式设计第 148-188 行定义 `(workspace_id, slug, version)` 唯一约束和一个已发布版本的部分唯一索引。独立 SQL 验证同工作区同 slug 的第二个 `published` 版本被拒绝。 |
| 6 | 已发布模板禁止原地修改 | **部分通过** | 正式设计第 148、194-197 行写明了规则，但第 64 行明确不建触发器，6D-3A 又不实现服务，文档也没有把该规则像成果不可变一样明确交给 6D-3B 服务和测试。独立 SQL 直接更新已发布定义和步骤均成功，数据库当前不阻止原地修改。 |
| 7 | 节点执行具备完整状态和触发类型 | **通过** | 正式设计第 337-343、383-388、392-427 行定义五种状态、三种触发方式、时间形状检查和运行状态图。DDL 成功创建，CHECK 可拒绝非法时间组合。 |
| 8 | 幂等键、活动执行唯一索引和重试新行 | **不通过** | 正式设计第 354-378、696-712 行具备三项机制，但第 722 行的超时恢复方案与第 376-378 行活动唯一索引冲突。独立 SQL 验证：旧行仍为 `running` 时插入 `attempt_number=2` 必然触发唯一冲突；旧行改为 `failed` 后新行才能成功。 |
| 9 | 跨 Workspace、Project 和 Definition 的复合外键闭合 | **部分通过** | 正式设计第 269-284、359-371、474-503 行关闭了实例、节点、成果的跨工作区/项目/定义拼接，独立 SQL 全部验证通过。但第 604-613 行 `review_records` 只校验来源节点与审核记录同工作区，同工作区跨项目来源仍可写入。 |
| 10 | `assets` 复合唯一约束设计正确 | **通过** | 正式设计第 67-105 行新增 `uq_assets_id_project_workspace UNIQUE (id, project_id, workspace_id)`。独立 PostgreSQL 16 验证其可由 `pg_constraint` 识别，并可作为 `artifact_versions(asset_id, project_id, workspace_id)` 外键目标；同项目写入成功，跨项目和跨工作区均被拒绝。 |
| 11 | 工作流、节点执行、成果审核状态分离 | **通过** | 正式设计第 645-694 行分别定义定义发布状态、实例编排状态、节点尝试状态和成果审核状态；审核决定只写入 `review_records`，不写入实例状态。四套状态与真实模型无冲突。 |
| 12 | 外部模型调用采用短事务、事务外调用、短事务落库 | **通过** | 正式设计第 714-722 行明确领取、事务外模型调用、重新加锁落库三个阶段，并要求调用期间不持有事务或行锁。第 722 行的超时恢复错误归入第 8 项，不影响三段事务本身。 |

不通过和部分通过项不能仅因文字已写入设计就按通过处理：第 6 项没有执行层，第 8 项在当前约束下无法执行，第 9 项仍保留一个跨项目引用路径。

## 3. PostgreSQL DDL 可实现性检查

验证使用 PostgreSQL `16.16-alpine3.25`，与 `docker-compose.yml:10` 一致。项目真实迁移已确认升级到 `e6b14c9f2a73 (head)`；临时数据库依次验证如下。

| DDL 类型 | 验证结果 | 说明 |
| --- | --- | --- |
| 主键 | 通过 | 七张表均以 UUID `id` 为主键，默认 `gen_random_uuid()`；未改变现有表主键。 |
| 单列及复合 UNIQUE | 通过 | 所有声明唯一键均成功创建。`uq_assets_id_project_workspace` 实际定义为 `UNIQUE (id, project_id, workspace_id)`，类型为 `contype='u'`。 |
| 复合 FOREIGN KEY | 通过 | 每个复合外键都指向列集合完全相同的非部分唯一约束，列顺序一致；引用列均为 UUID 且符合空值约束。 |
| CHECK | 通过 | 状态、时间形状、哈希、版本号和逻辑键检查均可编译；时间 CHECK 与 `apps/api/app/models/task_execution.py:32-66` 的已验证模式一致。 |
| 部分唯一索引 | 通过 | `uq_workflow_definitions_one_published` 和 `uq_workflow_step_runs_one_active` 均成功创建，PostgreSQL 生成 `WHERE` 部分索引定义。 |
| 自引用外键 | 通过 | `artifact_versions` 的父版本外键可在建表语句内直接声明，目标唯一键 `(id, content_idea_id, artifact_type, artifact_key, workspace_id)` 被正确识别。 |
| 跨表复合外键 | 通过 | 依赖顺序 `workflow_definitions -> workflow_steps -> content_ideas -> assets 唯一约束 -> workflow_instances -> workflow_step_runs -> artifact_versions -> review_records` 无跨表循环，全部成功创建。 |

### 3.1 `assets` 复合唯一约束和外键匹配

真实模型 `apps/api/app/models/asset.py:39-139`、迁移 `apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py:96-128` 和只读数据库查询一致：`assets` 主键是 `(id)`，`id`、`project_id`、`workspace_id` 均为 `NOT NULL` UUID。

新增约束定义为：

```sql
UNIQUE (id, project_id, workspace_id)
```

子表列为：

```sql
asset_id uuid NULL,
project_id uuid NOT NULL,
workspace_id uuid NOT NULL
```

外键使用 `MATCH SIMPLE`。当 `asset_id` 为 `NULL` 时整组跳过；当 `asset_id` 非空时，`project_id` 和 `workspace_id` 必为非空并参与完整匹配。这与正式设计第 75-94 行一致。独立 SQL 验证结果：

- 同工作区、同项目素材引用成功。
- 同工作区、不同项目素材引用触发外键失败。
- 不同工作区素材引用触发外键失败。
- 对已被成果引用的素材执行 `DELETE` 被 `ON DELETE RESTRICT` 拒绝。

PostgreSQL 不允许部分唯一索引作为外键目标，但允许普通唯一约束或非部分唯一索引。当前设计使用 `UNIQUE` 约束，完全满足要求。

### 3.2 部分唯一索引、NULL 和并发语义

两个部分唯一索引的所有索引列和谓词列均 `NOT NULL`，不存在因 NULL 使唯一键失效的问题：

- `uq_workflow_definitions_one_published` 只约束 `status = 'published'` 的行；历史 `draft`/`archived` 版本不受影响。独立 SQL 验证第二个 `published` 版本被拒绝。
- `uq_workflow_step_runs_one_active` 只约束 `status IN ('pending', 'running')` 的行；同一实例的同一节点最多一条活动尝试，不同节点可同时活动。独立 SQL 验证同一实例不同步骤存在两条活动记录，而同一步骤第二条活动记录被拒绝。
- 终态行不参与活动索引，因此多次失败/成功重试可作为多行历史保留；但终态若被改回 `pending`/`running`，会重新进入索引并在已有活动行时冲突。
- 两个部分唯一索引都不是可延迟约束。并发 `INSERT` 或状态更新为索引命中状态时，后提交事务会触发唯一冲突。发布新版本时应先归档旧 `published` 行，再发布新版本；状态回退仍需服务层守卫。

### 3.3 文档正则表达的 SQL 精度问题

正式设计第 240 行和第 388 行把 `prompt_key` 禁止 `..` 的表达式写作：

```text
prompt_key !~ '(^|/)\\.\\.(/|$)'
```

这一写法若作为 Python 普通字符串源码，运行时编译为 SQL 中的 `\.\.`，可以正确拦截 `..`；但文档把它呈现为 SQL CHECK，若直接按字面 SQL 执行，在 PostgreSQL 默认 `standard_conforming_strings=on` 下实际正则是 `\\.\\.`，匹配的是反斜杠而非任意字符。独立 PostgreSQL 查询已验证：

- `'prompts/../secret.md' ~ '(^|/)\\.\\.(/|$)'` 返回 `false`；
- `'prompts/../secret.md' ~ '(^|/)\.\.(/|$)'` 返回 `true`。

因此 6D-3A 实现和迁移测试必须以实际编译后的 CHECK 文本为准，不能按文档字面复制 SQL。

## 4. 七张表逐表审查

### 4.1 `content_ideas`

- 正式设计第 109-144 行字段、主键、两个复合唯一键、项目外键和状态检查完整。
- `(project_id, workspace_id) -> projects(id, workspace_id)` 与真实模型 `apps/api/app/models/project.py:37` 的 `uq_projects_id_workspace` 匹配。
- 复合唯一键 `(id, project_id, workspace_id)` 可被 `workflow_instances` 和 `artifact_versions` 引用，独立 SQL 验证跨项目拼接失败。
- 不保存 `video_task_id`，不把稳定选题与具体成片任务绑定。
- 项目归档后插入选题不会被数据库阻止，这是跨行状态判断，必须在 6D-3B 服务按 `apps/api/app/services/projects.py:66-78,144-150` 的项目锁模式检查。

### 4.2 `workflow_definitions`

- 正式设计第 146-197 行以 `slug + version` 表示精确模板版本；`uq_workflow_definitions_workspace_slug_version` 和 `uq_workflow_definitions_id_workspace` 可创建。
- 一个工作区同一 slug 仅一条 `published` 的部分唯一索引生效，独立 SQL 已验证。
- 历史实例通过 `(workflow_definition_id, workspace_id)` 引用精确版本；归档旧版本不破坏 `ON DELETE RESTRICT`，也不影响已有实例。
- 缺口：第 64 行禁止触发器，而第 194-197 行的“已发布后定义和步骤均不可更新”在 6D-3A DDL 中没有执行机制。独立 SQL 成功修改了 `published` 定义标题和其步骤标题，说明该不变量必须明确交给 6D-3B 服务与测试，或另行决定是否使用触发器/权限控制。

### 4.3 `workflow_steps`

- 正式设计第 199-242 行以 `(workspace_id, workflow_definition_id, position)` 和 `(workspace_id, workflow_definition_id, step_key)` 控制同版本内顺序与业务键唯一；`(id, workflow_definition_id, workspace_id)` 供节点执行校验定义闭合。
- 复合外键 `(workflow_definition_id, workspace_id)` 与定义表 `(id, workspace_id)` 匹配，独立 SQL 验证跨工作区定义引用被拒绝。
- 位置、角色、执行者类型、`step_key` 不含路径分隔符等 CHECK 均可创建。
- 缺一：第 213 行把 `prompt_key` 描述为“`prompts/` 下的相对路径”，但第 240 行 CHECK 只检查非空、相对、无反斜杠和无 `..`，没有要求 `prompts/` 前缀。独立 SQL 验证 `other/ok.md` 可以写入。
- 缺二：如第 3.3 节所述，文档中的正则转义必须按 SQLAlchemy 实际编译结果校验，否则可能放过 `..`。

### 4.4 `workflow_instances`

- 正式设计第 244-322 行定义项目、选题、精确工作流版本三组外键；`(content_idea_id, project_id, workspace_id)` 同时保证选题属于项目和同工作区。独立 SQL 验证把项目 B 传给项目 A 选题的实例插入被拒绝。
- `(id, workflow_definition_id, workspace_id)` 供节点执行校验实例定义，`(id, content_idea_id, project_id, workspace_id)` 供成果校验来源实例。
- 状态和时间 CHECK 完整：`draft` 无起止时间，`running` 只有开始时间，`succeeded/failed` 有完整时间，`cancelled` 允许未启动即取消。`failed -> running` 时服务需清空 `finished_at`，数据库允许该更新。
- 缺口：状态图允许不同节点并行，但文档没有明确“实例何时汇总为 `succeeded/failed`”以及“实例 `running -> cancelled` 时如何原子取消所有活动子尝试”。数据库无法跨行校验，独立 SQL 验证实例可被改为 `succeeded` 而子尝试仍为 `pending/running`。该规则需在 6D-3B 服务合同和并发测试中冻结。

### 4.5 `workflow_step_runs`

- 正式设计第 324-435 行同时引用实例和步骤，并通过共享 `workflow_definition_id` 的两组复合外键保证实例、步骤属于同一模板版本。独立 SQL 验证跨定义拼接被拒绝。
- `attempt_number` 唯一键保证同一实例同一步骤的尝试号唯一；`idempotency_key` 唯一键保证同一逻辑请求不重复创建；部分唯一索引按步骤限制活动尝试，允许不同步骤并行。
- 独立 SQL 验证：同一活动步骤第二条 `pending/running` 被拒绝；旧尝试改为 `failed` 后可插入 `attempt_number + 1` 的新行；相同幂等键即使旧行已终态仍被拒绝。
- 时间 CHECK 与真实 `task_executions`（`apps/api/app/models/task_execution.py:32-66`）保持一致，可拒绝缺失结束时间或耗时的终态行。
- **P0 缺口**：正式设计第 722 行的超时恢复方案无法执行，详见第 6 节。

### 4.6 `artifact_versions`

- 正式设计第 437-569 行以 `(workspace_id, content_idea_id, artifact_type, artifact_key, version)` 唯一定位逻辑成果版本；五个成果类型均有 CHECK。
- 项目、选题、实例、来源节点、素材和父版本六组外键形成完整来源闭合：实例必须和成果的项目/选题一致；来源节点必须属于同一实例和工作区；素材必须属于同一项目和工作区；父版本必须属于同一逻辑成果和工作区。独立 SQL 验证跨项目素材、跨工作区素材和跨逻辑成果父版本均被拒绝。
- `producing_step_run_id` 非空时通过 `ck_artifact_versions_source` 强制 `workflow_instance_id` 非空，补上了 `MATCH SIMPLE` 的半组空值漏洞。
- 数据库只禁止 `parent_version_id = id`，不能比较版本号，也不能阻止跳过中间版本或更新形成环。独立 SQL 验证 `v3` 可以直接把 `v1` 设为父版本。正式设计第 552 行仅要求父版本号小于新版本号，不能保证“上一版”形成单一直线链。
- 内容列在插入后不可变属于跨旧值/新值的规则，`CHECK` 无法实现。在“不建触发器”的前提下留给 6D-3B 服务和测试可以成立，但必须明确为强制验收项，见第 7 节。

### 4.7 `review_records`

- 正式设计第 571-643 行把审核决定追加到具体 `artifact_version_id`，不覆盖旧记录；`decision`、`reviewer_kind`、`reviewer_role` 和 `request_changes` 注释要求均有 CHECK。
- `reviewer_kind = 'ai'` 时强制存在 `source_step_run_id`，独立 SQL 验证无来源的 AI 审核被拒绝。
- 对 `artifact_version_id` 不设唯一约束，可保留多审核者和多 Agent 意见，结构正确。
- **P1 缺口**：成果外键只约束 `(artifact_version_id, workspace_id)`，来源节点外键只约束 `(source_step_run_id, workspace_id)`，两者没有共享项目、选题或工作流实例。独立 SQL 验证项目 A 的成果审核可以指向项目 B 的节点执行且写入成功。
- 当前表也没有记录“哪一条审核记录实际触发了成果状态迁移”。如果审计要求从数据库唯一还原该对应关系，现有字段不足；若明确由审核记录追加顺序和服务日志决定，则不是建表阻塞项。

### 4.8 循环外键和冗余字段

- 跨表依赖为 `workflow_definitions -> workflow_steps -> workflow_instances -> workflow_step_runs -> artifact_versions -> review_records`，没有循环；唯一自引用是 `artifact_versions.parent_version_id`。
- `workflow_instances.project_id`、`workflow_step_runs.workflow_definition_id`、`artifact_versions.project_id/workflow_instance_id` 属于受控冗余字段，均被复合外键约束为与父行一致，不是独立事实来源。
- `content_ideas`、`workflow_steps`、`workflow_instances` 上部分 `(id, workspace_id)` 唯一约束当前没有下游外键引用；另有三个显式普通索引与已有唯一约束列序重复。它们是冗余索引而非正确性问题，可在性能评审时精简。

## 5. ER 关系和多租户完整性检查

### 5.1 已验证闭合的链路

独立 PostgreSQL 16 环境验证了以下拒绝规则：

- 跨工作区引用工作流定义：拒绝。
- 同一工作区内把实例绑定到另一个项目的选题：拒绝。
- 同一实例把属于其他模板版本的步骤写入节点执行：拒绝。
- 成果引用其他项目的素材、其他工作区的素材：拒绝。
- 成果引用与项目/选题不一致的实例、实例与节点执行不一致的来源：由复合外键拒绝。
- 父版本引用另一逻辑成果：拒绝。
- 审核记录引用其他工作区的成果或节点：拒绝。

这些结果证明数据库层没有明显的跨 Workspace 数据隔离漏洞。

### 5.2 未闭合的项目关系

唯一发现的同工作区跨项目路径是 `review_records` 到 `workflow_step_runs.source_step_run_id`。它不会跨工作区泄漏数据，但可以把项目 A 成果的审核来源错误地记成项目 B 的节点。若业务要求审核来源与成果属于同一项目，则必须在 6D-3A 建表前决定：

- 方案 A：增加可共享的项目/选题/实例闭合列和复合外键，使数据库直接拒绝跨项目来源；
- 方案 B：明确允许独立项目/独立流程执行审核，或在 6D-3B 服务层通过事务内关联查询校验并配回归测试。

当前文档只承诺“同一 `workspace_id`”（正式设计第 737 行），因此必须先冻结业务边界，不能默认为已闭合。

### 5.3 删除和归档

- 新表复合外键均采用 `ON DELETE RESTRICT`；独立 SQL 验证被成果引用的素材和被内容表引用的项目均无法物理删除，历史记录不会被级联清空。
- 现有项目的归档只改 `projects.status`（`apps/api/app/services/projects.py:144-150`），现有素材归档只改 `assets.status`（`apps/api/app/services/assets.py:246-252`），都不删除被引用的行，不会破坏新表历史外键。
- 数据库不能读取父记录状态来阻止在已归档项目、选题或已归档模板下新建子记录。6D-3B 必须复用 `lock_project`/`lock_task` 模式，在事务内加锁并拒绝向归档父级写入，同时保留对历史记录的读取。

## 6. 节点执行并发、幂等和重试审查

### 6.1 已具备的保护

1. `uq_workflow_step_runs_one_active` 从数据库阻止同一实例同一步骤出现第二条 `pending/running` 记录；不同步骤允许并行。
2. `uq_workflow_step_runs_idempotency` 阻止同一实例同一步骤重复提交相同幂等键。并发重复请求中，后到事务会等待先到事务提交或回滚，最终只保留一条。
3. `uq_workflow_step_runs_attempt` 与服务在锁住实例后计算的 `max(attempt_number) + 1` 共同防止尝试号冲突；唯一约束是并发兜底。
4. 完成落库时先锁实例、再锁节点，只有 `running` 行可写入成功结果；成果插入、节点成功和实例汇总处于同一事务；`uq_artifact_versions_logical` 再防止相同逻辑成果版本重复。
5. 外部模型调用不在数据库事务内进行，符合正式设计第 714-720 行的短事务边界。
6. 幂等键在旧尝试终态后仍不可复用，因此显式重试必须使用新键和新 `attempt_number`，旧失败记录保持完整。

### 6.2 P0：超时恢复与活动唯一索引矛盾

正式设计第 376-378 行：

```sql
CREATE UNIQUE INDEX uq_workflow_step_runs_one_active
  ON workflow_step_runs (workspace_id, workflow_instance_id, workflow_step_id)
  WHERE status IN ('pending', 'running');
```

正式设计第 722 行：

> 调用超时或进程中断后，旧的 `running` 行保持 `running`，恢复时按第 7 节创建新尝试。

这两条不能同时成立。独立 PostgreSQL 验证，在 `attempt_number=1` 仍为 `running` 时插入 `attempt_number=2` 立即触发 `uq_workflow_step_runs_one_active` 冲突。该问题不需要修改表结构，但当前规则无法实现恢复。

**必须修订为明确的超时终止再重试流程：**

1. 恢复事务按全局锁顺序锁住实例，再锁旧节点尝试行；确认其仍为 `running` 且已超过配置的超时阈值。
2. 在同一短事务中先把旧行改为终态 `failed`（或按策略改为 `cancelled`），写入 `finished_at`、`duration_ms` 和明确错误码（如 `step_timeout` 或 `worker_lost`），随后再插入 `attempt_number = max + 1` 的新尝试，并提交。
3. 原工作进程迟到上报时，重新锁行后看到旧尝试已非 `running`，必须拒绝落库，不能覆盖超时终态或写入成果。
4. 新尝试使用新 `idempotency_key` 和 `trigger='retry'`；恢复进程不得只是“另起一行”而保留旧行为 `running`。

如果后续要求区分“慢但存活”和“进程已死”，需要在后续迁移中设计 lease/心跳，而不是在当前表上假设仅凭未提交事务可恢复。

### 6.3 其他并发规则缺口

- **并行节点汇总规则未定义。** 部分唯一索引允许多个步骤同时活动，但文档没有明确实例进入 `succeeded` 的条件是“所有模板步骤均成功”，还是“当前活动节点为 0”；也没有明确一个步骤失败时是否立即把实例置为 `failed` 并取消其他活动节点。
- **取消传播未定义。** 实例 `running -> cancelled` 时，必须规定在同一事务内将所有 `pending/running` 子尝试转为 `cancelled` 并写入合法时间字段，或明确禁止在仍存在活动子尝试时取消实例。
- **数据库允许父子不一致。** 独立 SQL 验证实例可被更新为 `succeeded` 而其两个子尝试仍为活动状态。该一致性只能由 6D-3B 服务事务保证，必须配并发和异常路径测试。
- **锁顺序需在所有写路径重复执行。** 正式设计第 755 行给出 `项目 -> 选题 -> 工作流实例 -> 节点执行/成果` 的总顺序。完成节点并分配成果版本时，不能先锁实例再回头锁选题；必须先按总顺序锁选题和实例，再锁节点。

## 7. 成果版本与审核审查

### 7.1 版本链和来源

- `artifact_type + artifact_key` 能区分同一选题下的研究报告、脚本、分镜、配音稿等逻辑成果；`uq_artifact_versions_logical` 保证同一逻辑成果的版本号唯一。
- 来源实例、来源节点和素材均通过复合外键闭合到同一工作区、项目、选题和实例，满足数据库级多租户要求。
- 人工直接保存可让来源实例和节点为空；`producing_step_run_id` 非空时强制来源实例非空，避免了半组引用。
- 父版本复合外键能阻止指向其他选题、类型、逻辑键或工作区的行，但不能比较版本号。

### 7.2 留在 6D-3B 服务与测试层的两项规则是否合理

**总体判断：在“6D-3A 只建表且不建触发器”的既定范围内，留在 6D-3B 服务与测试层是合理的，但不是自动成立，必须成为硬性服务契约和验收测试。** PostgreSQL `CHECK` 只能看当前行，无法比较 `OLD`/`NEW`，也无法查询另一行版本号。

1. **成果内容插入后不可变**：数据库没有触发器时无法阻止直接 `UPDATE`。6D-3B 必须只暴露“创建版本”和“审核状态迁移”命令，不提供通用更新接口；任何更新只允许改 `status`、`updated_at`，并使用 `WHERE id = ... AND workspace_id = ... AND status = 期望旧状态` 加行锁。`title`、`body`、`content_format`、`content_sha256`、`asset_id`、`artifact_type`、`artifact_key`、`version`、项目/选题、来源列和 `parent_version_id` 均不得进入更新白名单。
2. **父版本号顺序**：正式设计只要求 `parent.version < new.version`，仍允许 `v3` 指向 `v1`、跳过 `v2`，从而形成多条同代分支，不能保证“上一版”是唯一链。6D-3B 应在锁住 `content_ideas` 行后计算 `new_version = max(version) + 1`；`version = 1` 时父版本必须为空，`version > 1` 时父版本必须是版本号恰为 `new_version - 1` 的当前版本。并发插入由 `uq_artifact_versions_logical` 兜底，并把冲突映射为 409 或明确重试，不得覆盖旧版本。

如果业务要求直接 SQL 也不能修改已接受成果，则必须重新审视“不建触发器”的约束，改用触发器或数据库权限边界；仅靠 6D-3B 服务无法约束绕过服务的数据库写入。

### 7.3 审核状态与历史

- 成果状态 `draft/submitted/accepted/rejected` 在 `artifact_versions`，审核历史在 `review_records`，没有把“审核通过”写入 `workflow_instances.status`，职责分离正确。
- 修改成果生成新版本且从 `draft` 重新开始，不继承旧 `accepted`，符合可追溯要求。
- 审核记录通过 `(artifact_version_id, workspace_id)` 准确指向具体版本，不指向模糊的逻辑成果；人工、AI、系统通过 `reviewer_kind` 区分，`reviewer_role` 区分工种。
- AI 审核必须有来源节点，独立 SQL 验证无来源 AI 审核被拒绝。人工审核可无节点，当前本地主体写 `local`。
- 仍需冻结来源项目的闭合策略（见第 5.2 节）。如果允许同一成果被多个 Agent 审核，服务必须在锁住成果后明确哪一条决定触发哪次状态迁移；数据库当前不保存“生效审核记录”的显式指针。

## 8. `assets` 约束和迁移兼容性审查

### 8.1 真实基线

- 真实模型：`apps/api/app/models/asset.py:39-155`；公共 UUID 主键：`apps/api/app/models/common.py:12-31`。
- 历史迁移：`apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py:96-128`，状态迁移：`apps/api/alembic/versions/e6b14c9f2a73_add_asset_status.py:19-33`。
- 只读检查项目数据库：`alembic_version = e6b14c9f2a73`；`assets` 约束与迁移一致，`assets_pkey` 仍为 `PRIMARY KEY (id)`，三条复合外键、`ck_assets_status`、`uq_assets_workspace_storage_path` 和两个部分唯一索引均存在。
- 当前项目库 `assets` 行数为 `0`，空值计数为 `0`，重复三元组计数为 `0`。即使未来有数据，`id` 为主键已保证 `(id, project_id, workspace_id)` 不可能重复，且三列均 `NOT NULL`。

### 8.2 非破坏性结论

- 新约束不改变 `assets` 主键、列、默认值、检查约束、三条已有复合外键、存储路径唯一约束、两个素材版本部分唯一索引或归档语义。
- 现有素材创建、更新、归档、关联与解除关联服务（`apps/api/app/services/assets.py:114-164,229-296,400-420`）不修改 `id`、`project_id`、`workspace_id`，因此新唯一约束不改变应用行为。
- 无需数据预检查才能保证唯一性，因为 `id` 主键已使三元组唯一。实际实施仍可做只读空值/孤儿检查作为迁移前观测，但不是新增约束本身的前置条件。
- `ALTER TABLE ... ADD CONSTRAINT UNIQUE` 会在建索引期间持较强表锁。当前本地空表影响极小；若未来表很大，需单独评估锁等待，但这不改变正确性。
- 降级顺序“先删 `review_records`、`artifact_versions`，再删 `assets` 唯一约束”正确；不得删除或回填历史素材文件。
- 实施 6D-3A 时，现有测试 `apps/api/tests/test_asset_status_migration.py:30-51,119-131` 对 `assets` 约束和索引集合做精确断言，需要按新迁移增加预期项；这是迁移测试维护，不代表需要修改旧表结构。

## 9. 仍然存在的问题及其优先级

| 编号 | 级别 | 问题 | 影响 | 修正方案 |
| --- | --- | --- | --- | --- |
| P0-1 | P0 | 超时恢复要求保留旧 `running` 行并新建尝试，与活动唯一索引冲突（设计第 376-378、722 行） | 超时/崩溃后的节点无法按设计恢复，阻塞节点执行实现 | 先锁实例和旧尝试，将旧行终态化为 `failed`/`cancelled`，再插入新尝试；迟到上报必须被终态守卫拒绝。需新增并发与超时测试。 |
| P1-1 | P1 | 已发布模板和步骤不可修改只有文字规则，没有数据库约束，也未明确交给 6D-3B 服务和测试（设计第 64、194-197 行） | 绕过服务或未来实现遗漏时可原地改动已发布步骤，历史实例语义失真 | 明确写入 6D-3B 服务白名单、行锁和测试；若要求数据库强制，则需触发器或权限方案，超出当前“不建触发器”边界。 |
| P1-2 | P1 | `review_records` 的来源节点只与审核记录同工作区，不保证同项目（设计第 604-613 行） | 同工作区内可产生跨项目审核来源；不会跨工作区泄漏，但来源追溯失真 | 6D-3A 前冻结业务规则：增加项目/选题/实例闭合列及复合外键，或明确允许跨项目审核并在 6D-3B 服务校验和测试。 |
| P1-3 | P1 | `prompt_key` 文档称必须位于 `prompts/` 下，但 CHECK 未限制前缀；正则转义按字面 SQL 执行也不能拦截 `..`（设计第 213、240、388 行） | 可能写入非法路径或路径穿越字符串，偏离设计声明 | 约束增加到 `prompts/` 的检查；用 SQLAlchemy 实际编译结果验证正则，迁移测试应断言 `../` 被拒绝。 |
| P1-4 | P1 | 父版本服务规则只要求 `parent.version < new.version`（设计第 552 行），不能保证“上一版”形成单一线性链 | 可跳过中间版本或形成多分支，追溯关系不唯一 | 6D-3B 锁选题后分配 `max + 1`，要求 `v1` 父空、`v>1` 父为 `v-1`，并为并发插入和错误父版本写测试。 |
| P1-5 | P1 | 并行节点下实例终态汇总、取消传播和向已归档父级写入的规则未完整定义（设计第 660-668、755 行） | 没有服务守卫时数据库可出现实例已成功但子尝试仍活动；归档项目下可插入新实例 | 6D-3B 定义并测试实例汇总算法、取消时批量终止活动子记录、归档父级拒绝写入，并严格按 `项目 -> 选题 -> 实例 -> 节点/成果` 加锁。 |
| P2-1 | P2 | 若干显式普通索引与唯一约束隐式索引重复；部分 `(id, workspace_id)` 唯一约束当前无引用方（设计第 128、190、221、223、242、265、470、556 行） | 增加写放大和存储，不影响正确性 | 6D-3A 可保留以降低设计变更，后续根据执行计划清理；不得扩大表结构范围。 |
| P2-2 | P2 | `review_records` 未记录哪一条审核记录触发了 `artifact_versions.status` 的迁移（设计第 643 行） | 多审核记录并存时只能依赖服务日志或时间推断 | 如审计要求数据库直接还原因果，后续增加明确字段；当前首版可接受服务事务规则，但应写明限制。 |

## 10. 进入 6D-3A 前必须解决的事项

1. **修正 P0-1 超时恢复规则。** 将正式设计第 722 行改为“先把旧 `running` 行在锁内终态化，再创建新尝试”，并补充迟到结果拒绝规则与测试要求。不需要改七张表的列或外键。
2. **冻结 `review_records` 的项目闭合策略。** 在进入 6D-3A 迁移实现前决定是调整表结构增加项目/选题/实例闭合，还是以书面服务规则明确允许并由 6D-3B 校验。不能留作隐含假设。
3. **修正 `prompt_key` 约束定义。** 明确是否必须 `prompts/` 前缀，并给出可直接编译为正确 PostgreSQL 正则的表达式和正反测试；该问题直接影响 `workflow_steps` 和 `workflow_step_runs` 的 CHECK。
4. **明确下列规则属于 6D-3B 强制验收项，并写入正式设计：** 已发布模板不可变、成果内容不可变、父版本必须紧邻上一版、实例汇总与取消传播、归档父级禁止写入。当前 6D-3A 不实现服务和触发器。
5. **不以 6D-3A 名义扩大范围。** 上述规则若选择数据库强制而非服务层保证，需要单独确认是否改变“不建触发器”的现有决策；不得在迁移中静默加入额外表、状态或触发器。

## 11. 6D-3A 实施边界

6D-3A 可以且只应包括：

1. 一条新的 Alembic 迁移，`down_revision = e6b14c9f2a73`，不修改 `a2b4954af564` 和 `e6b14c9f2a73`。
2. 七张新表：`content_ideas`、`workflow_definitions`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`。
3. `assets` 上新增一条 `uq_assets_id_project_workspace UNIQUE (id, project_id, workspace_id)`，不改现有主键、字段、状态和已有约束/索引。
4. 与迁移一致的 SQLAlchemy 模型和关系。
5. 迁移、元数据、约束正反例和降级顺序测试。

不应包括：

- 路由、业务服务、页面、工作流执行引擎和模型调用。
- 对现有 `workspaces`、`projects`、`video_tasks`、`task_executions`、`assets` 的字段、状态机、物理删除或既有索引变更。
- `users`、`workspace_members`、`agent_profiles`、`prompt_templates`、供应商配置、`ai_invocations`、`workflow_instance_video_tasks`。
- 触发器、RLS、n8n JSON 入表、Redis/Celery、种子数据。

## 12. 最终是否批准进入 6D-3A

**最终结论：有条件批准进入 6D-3A 数据库实现，不得无条件批准。**

七张表的物理结构、复合外键、部分唯一索引、自引用外键和 `assets` 唯一约束已经通过独立 PostgreSQL 16 验证，具备进入 6D-3A 的数据库基础。批准生效的前提是：

1. 完成第 10 节第 1 项 P0 修订；
2. 冻结第 10 节第 2 项 `review_records` 的项目闭合策略；
3. 修正第 10 节第 3 项 `prompt_key` 约束；
4. 将第 10 节第 4 项的服务不变量纳入正式设计和后续 6D-3B 验收门槛。

在完成上述修订前，当前文本只能判定为有条件通过，不能直接作为无条件实施依据。完成修订后，按第 11 节边界开始 6D-3A；不修改项目数据库、不提交 Git、不生成 ZIP。
