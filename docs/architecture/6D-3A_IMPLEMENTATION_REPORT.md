# 6D-3A 实施报告：AI 内容生产工作流数据库基础

日期：2026-12-18

设计依据：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`

基线提交：`f5c0b74ce55eafb769ca11c1e7d443caa0072098`

本阶段只落地七张新表、`assets` 上的一个复合唯一约束、对应 SQLAlchemy 模型和 Alembic 迁移，以及数据库测试。没有实现工作流服务、API、模型调用、审核业务流程或成果不可变逻辑。

## 实际新增的文件

- `apps/api/app/models/content_checks.py`
- `apps/api/app/models/content_idea.py`
- `apps/api/app/models/workflow_definition.py`
- `apps/api/app/models/workflow_step.py`
- `apps/api/app/models/workflow_instance.py`
- `apps/api/app/models/workflow_step_run.py`
- `apps/api/app/models/artifact_version.py`
- `apps/api/app/models/review_record.py`
- `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py`
- `apps/api/tests/test_content_workflow_schema.py`
- `docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md`

`content_checks.py` 只存放 CHECK 表达式常量，不是第八张表。

## 实际修改的文件

- `apps/api/app/models/__init__.py`：导出七个新模型。
- `apps/api/app/models/asset.py`：只增加 `uq_assets_id_project_workspace`。
- `apps/api/tests/test_models.py`：期望表清单加入七张新表，并断言素材身份唯一约束出现在元数据中。

未修改历史迁移 `a2b4954af564`、`e6b14c9f2a73`。未改路由、服务、页面、README 或项目概览。

## 七张表

字段、主键、外键、唯一约束、CHECK、普通索引和部分唯一索引都按正式架构写入 SQLAlchemy `Table` 元数据，并由迁移创建。新外键一律 `ON DELETE RESTRICT`、`MATCH SIMPLE`。新模型没有声明 ORM relationship。

公共列沿用 `UUIDPrimaryKeyMixin` 和 `TimestampMixin`：`id` 为 UUID 主键，`server_default=gen_random_uuid()`，并保留 Python `default=uuid4`；`created_at`、`updated_at` 为带时区的时间，`server_default=now()`。`updated_at` 的 `onupdate` 与现有模型相同，只在 ORM flush 时更新，不是数据库触发器。

### content_ideas

- 列：`workspace_id`、`project_id`、`title`、`brief`、`status`，以及 `id`、`created_at`、`updated_at`。
- 外键：`fk_content_ideas_project_workspace (project_id, workspace_id) -> projects (id, workspace_id)`。
- 唯一：`uq_content_ideas_id_workspace`、`uq_content_ideas_id_project_workspace`。
- 检查：`ck_content_ideas_status`。
- 索引：`ix_content_ideas_workspace_project_status_created`，`created_at DESC`。

### workflow_definitions

- 外键：`fk_workflow_definitions_workspace`。
- 唯一：`uq_workflow_definitions_workspace_slug_version`、`uq_workflow_definitions_id_workspace`。
- 部分唯一索引：`uq_workflow_definitions_one_published ON (workspace_id, slug) WHERE status = 'published'`。
- 检查：`ck_workflow_definitions_version`、`ck_workflow_definitions_status`、`ck_workflow_definitions_slug`。
- 索引：`ix_workflow_definitions_workspace_slug_version`（`version DESC`）、`ix_workflow_definitions_workspace_status`。

### workflow_steps

- 外键：`fk_workflow_steps_definition_workspace (workflow_definition_id, workspace_id) -> workflow_definitions (id, workspace_id)`。
- 唯一：`uq_workflow_steps_definition_position`、`uq_workflow_steps_definition_key`、`uq_workflow_steps_id_workspace`、`uq_workflow_steps_id_definition_workspace`。
- 检查：`ck_workflow_steps_position`、`ck_workflow_steps_role`、`ck_workflow_steps_executor`、`ck_workflow_steps_step_key`、`ck_workflow_steps_prompt_key`。
- `executor_kind` 的 ORM `default` 是 `"manual"`，数据库 `server_default` 是 `'manual'`。二者分别作用于 Python 插入和未提供该列的 SQL 插入。
- 索引：`ix_workflow_steps_definition_position`。

### workflow_instances

- 外键：`fk_workflow_instances_project_workspace`、`fk_workflow_instances_idea_project_workspace`、`fk_workflow_instances_definition_workspace`。
- 唯一：`uq_workflow_instances_id_workspace`、`uq_workflow_instances_id_definition_workspace`、`uq_workflow_instances_id_idea_project_workspace`、`uq_workflow_instances_id_project_workspace`。最后一组是审核记录项目闭合的外键目标，不能用更宽的选题唯一约束代替。
- 检查：`ck_workflow_instances_status`、`ck_workflow_instances_times`。
- 索引：`ix_workflow_instances_workspace_project_status_created`、`ix_workflow_instances_workspace_idea_status`。

### workflow_step_runs

- 外键：`fk_workflow_step_runs_instance_definition_workspace`、`fk_workflow_step_runs_step_definition_workspace`。两组都带 `workflow_definition_id`，因此实例和步骤必须属于同一个定义版本。
- 唯一：`uq_workflow_step_runs_attempt`、`uq_workflow_step_runs_idempotency`、`uq_workflow_step_runs_id_workspace`、`uq_workflow_step_runs_id_instance_workspace`。
- 部分唯一索引：`uq_workflow_step_runs_one_active ON (workspace_id, workflow_instance_id, workflow_step_id) WHERE status IN ('pending', 'running')`。
- 检查：`ck_workflow_step_runs_attempt`、`ck_workflow_step_runs_status`、`ck_workflow_step_runs_trigger`、`ck_workflow_step_runs_idempotency_key`、`ck_workflow_step_runs_prompt_sha256`、`ck_workflow_step_runs_prompt_key`、`ck_workflow_step_runs_times`。
- 索引：`ix_workflow_step_runs_instance_created`、`ix_workflow_step_runs_workspace_status_started`。
- 本表没有 `project_id`。

### artifact_versions

- 外键：项目、选题、实例、来源节点、素材，以及自引用 `fk_artifact_versions_parent_logical_workspace`。素材外键指向 `assets (id, project_id, workspace_id)`。父版本外键要求同一工作区、同一选题、同一成果类型和同一逻辑键。
- 唯一：`uq_artifact_versions_logical`、`uq_artifact_versions_id_workspace`、`uq_artifact_versions_id_logical_workspace`、`uq_artifact_versions_id_project_workspace`。
- 检查：来源形状、载荷、格式、类型、逻辑键、`version >= 1`、状态、SHA-256、`ck_artifact_versions_parent_not_self`。
- 索引：`ix_artifact_versions_logical_version`、`ix_artifact_versions_workspace_status_updated`、`ix_artifact_versions_workspace_project_created`。
- 没有触发器。数据库不禁止更新正文，也不要求父版本是直接前一版。

### review_records

- `project_id` 非空。`workflow_instance_id` 和 `source_step_run_id` 可空。
- 外键：`fk_review_records_version_project_workspace`、`fk_review_records_instance_project_workspace`、`fk_review_records_step_run_instance_workspace`。
- 唯一：`uq_review_records_id_workspace`。不对 `artifact_version_id` 建唯一约束。
- 检查：`ck_review_records_decision`、`ck_review_records_kind`、`ck_review_records_role`、`ck_review_records_comment`、`ck_review_records_ai_source`、`ck_review_records_source_shape`。
- 索引：`ix_review_records_version_created`、`ix_review_records_kind_created`。

`prompt_key` 在步骤表和节点执行表使用同一谓词。Python 源码里的 `\\.` 交给 PostgreSQL 后是 `\.`。`pg_get_constraintdef` 中可见 `\.(md|txt)`，并且不含连续两个反斜杠。

## assets 唯一约束

只新增：

```sql
uq_assets_id_project_workspace UNIQUE (id, project_id, workspace_id)
```

未改列、主键、`uq_assets_workspace_storage_path`、两个素材版本部分唯一索引、归档状态检查和其他既有约束。

迁移在创建该约束前统计 `id`、`project_id`、`workspace_id` 的空值和重复三元组。任一项大于 0 就抛出 `RuntimeError`，不继续加约束。`artifact_versions` 的素材外键在该约束之后创建，因此可以引用它。

## Migration

- revision：`9c4e7b2a1d60`
- down_revision：`e6b14c9f2a73`
- 代码 Alembic head：`9c4e7b2a1d60`

upgrade 顺序与正式架构第 12 节一致：

1. `workflow_definitions`
2. `workflow_steps`
3. `content_ideas`
4. 数据检查后创建 `uq_assets_id_project_workspace`
5. `workflow_instances`
6. `workflow_step_runs`
7. `artifact_versions`（自引用外键写在 `CREATE TABLE` 内）
8. `review_records`

downgrade 先删 `review_records`，再删 `artifact_versions`，然后才删除素材唯一约束。素材外键依赖该约束，不能提前删除。随后按依赖反向删除节点执行、实例、选题、步骤和定义。部分唯一索引删除时带上与创建时相同的 `postgresql_where`。

downgrade 会删除七张新表和这一条新约束。它不删除既有业务表，也不改既有列。

## 测试结果

命令：

```text
cd apps/api && .venv/bin/pytest -q --tb=line
```

结果：166 passed，1 warning，耗时 12.99 秒。

那条警告来自已安装的 FastAPI/Starlette 测试客户端对 `httpx` 的弃用提示，不是本次迁移引入的。

新测试在独立临时库中执行，连接串由本地配置改写库名后 `CREATE DATABASE`，结束后 `DROP DATABASE ... WITH FORCE`。覆盖范围：

- A. 七张表、列空值、主键、外键、UNIQUE、CHECK、部分唯一索引，以及 `uq_assets_id_project_workspace`。
- B. 同工作区关联成功；跨工作区、跨项目、跨定义步骤失败；审核三组复合外键；AI 无来源被 `ck_review_records_ai_source` 拒绝；无来源人工审核仍受成果项目和工作区约束。
- C. 终态历史可以并存；同一节点不能有两条 `pending`/`running`；非法状态和重复幂等键被拒绝。
- D. 不同 `artifact_type` + `artifact_key` 可以并存；同一逻辑成果版本唯一；父版本自引用和跨项目、跨工作区素材或来源被拒绝。v3 指向 v1 在数据库层允许，直接前驱规则留给 6D-3B。
- E. `prompt_key` 覆盖合法 md/txt、`..`、反斜杠、绝对路径、空路径段、非 `prompts` 目录、换行和超长路径，并核对 `pg_get_constraintdef`。
- F. 从 `e6b14c9f2a73` 升级，检查新表和素材约束；降回上一版本后旧表列、约束和已有素材行不变；再次升级成功。

元数据测试确认复合外键真实存在于 SQLAlchemy `Table` 上，不是只写在迁移 SQL 里。

## 数据库结构验证

临时库升级到 `9c4e7b2a1d60` 后：

- 七张新表存在。
- `assets` 约束集合等于升级前的约束再加上 `uq_assets_id_project_workspace`。
- 该唯一索引定义包含列序 `id, project_id, workspace_id`。
- 活动唯一索引定义包含 `WHERE` 和 `pending`。
- 两条 `prompt_key` 检查的 `pg_get_constraintdef` 相同，并包含 `\.(md|txt)`。

本地工作室库只做了只读查询：`alembic_version` 仍是 `e6b14c9f2a73`，七张新表都不存在。本次没有对工作室库执行 upgrade 或 downgrade。

## downgrade / upgrade

临时库路径：先有一条旧素材行并停在 `e6b14c9f2a73`，升级到 `9c4e7b2a1d60`，降回 `e6b14c9f2a73`，再升级到 `9c4e7b2a1d60`。

降级后：

- Alembic 版本回到 `e6b14c9f2a73`。
- 七张新表消失。
- `assets` 约束恢复为升级前的集合。
- 旧业务表的列名、类型、空值和默认值快照不变。
- 预先插入的素材行仍在，计数为 1。

再次升级后版本为 `9c4e7b2a1d60`，该素材行仍在。

## 与正式架构设计的差异

约束、外键列、索引谓词和 CHECK 文本按正式架构实现，没有删约束，也没有降低强度。

物理列顺序与文档表格的列举顺序不同：文档把 `id`、`created_at`、`updated_at` 写在前面；数据库把这三列放在业务列之后。这与现有 `workspaces`、`projects`、`assets` 的迁移写法相同，也与当前 SQLAlchemy 元数据列序相同。字段名、类型、空值和约束没有因此改变。

## 遗留问题

- 工作室库仍停在 `e6b14c9f2a73`。代码 head 已经是 `9c4e7b2a1d60`。把迁移应用到工作室库需要单独确认，不在本次自动执行。
- 成果正文不可变、版本号连续、父版本必须是直接前驱、已发布模板不可改、实例状态汇总和取消传播都属于 6D-3B。数据库目前允许 v3 的父版本指向 v1，也没有触发器阻止直接 `UPDATE` 正文。
- 活动唯一索引已经创建。把一条 `running` 记录终态化后再插入新尝试的同一事务恢复流程不在本阶段实现。
- 未创建模型供应商表、`ai_invocations`、工作流 API 或业务 Service。
