# 6D-3A 数据库基础独立验收报告

审查日期：2026-12-18  
审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
新增迁移：`9c4e7b2a1d60`，父版本 `e6b14c9f2a73`  
正式设计依据：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`  
前置审查：`docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`、`docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md`、`docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md`  
实施报告：`docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md`

本报告由独立数据库架构审查员完成。审查期间只读检查了项目代码、模型、迁移、测试、文档、ZIP 和 Git 状态；数据库实测只在无持久卷、随机本地端口的独立 PostgreSQL 16.16 容器中进行；没有连接或修改工作室数据库；没有修改实现文件；没有执行 Git commit；唯一新增文件是本报告。

## 1. 审查结论

**总体结论：通过。**

6D-3A 实现的七张表、17 组新增外键、21 组新增普通唯一约束、33 项新增 CHECK、15 个显式新增索引（13 个普通索引、2 个部分唯一索引）以及 `assets` 上的唯一约束，均与正式架构设计一致。SQLAlchemy Metadata、Alembic 迁移和实际 PostgreSQL 系统目录三者一致；独立临时库已验证 `e6b14c9f2a73 -> 9c4e7b2a1d60 -> e6b14c9f2a73 -> 9c4e7b2a1d60` 往返，旧表结构、约束、索引和既有素材数据保持不变。

**是否建议批准 6D-3A：建议批准。** 未发现 P0 或 P1 缺陷。

**是否建议进入 6D-3B：建议进入。** 6D-3B 必须继续按正式设计第 5.6 节承担成果正文不可变、父版本直接前驱、已发布模板不可变、节点恢复和实例状态汇总等服务层规则；这些不是 6D-3A 数据库缺陷。

问题分级：

- **P0：无。**
- **P1：无。**
- **P2：4 项非阻塞事项。** 集中在仓库测试覆盖、测试夹具与配置库的耦合、正式设计已知的冗余索引，以及 `assets` 防御性预检查无法在合法表结构下触发且缺少失败路径测试。详见第 13 节。

## 2. 审查环境与方法

### 2.1 审查输入与只读检查

- 正式设计：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md` 全文，包括第 4、5、9、11、12、14、16 节。
- 三轮前置审查：
  - `docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`
  - `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md`
  - `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md`
- 实施报告：`docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md`。本报告未以其结论代替实际代码和数据库检查。
- 实际代码：`apps/api/app/models/`、`apps/api/alembic/versions/`、`apps/api/tests/`、`apps/api/app/db/base.py`、`apps/api/alembic/env.py`。
- 元数据方法：在禁用字节码写出的 Python 进程中导入 `app.models.Base`，直接枚举 `Base.metadata.tables`、列、约束、外键目标和索引；再用程序逐一验证每个外键目标是否存在列集合和列顺序完全一致的 `PRIMARY KEY` 或 `UNIQUE`。
- 数据库方法：使用本机已有镜像 `postgres:16.16-alpine3.25`（与 `docker-compose.yml` 指定版本一致）启动隔离容器，显式覆盖 `DATABASE_URL`，所有 `CREATE DATABASE`、迁移和测试只连接该容器。
- 迁移方法：读取 Alembic 脚本图和 `alembic heads`；在独立临时库执行真实迁移往返；执行 `alembic check` 比较真实迁移后的数据库和 SQLAlchemy Metadata。
- 测试方法：在隔离容器内运行完整 pytest；另外执行不依赖仓库测试夹具的独立 SQL 行为矩阵和并发测试。
- 交付检查：读取 `git status`、`git diff`、`git log`；校验 `ai-media-studio-6D-3A-review.zip` 的 ZIP 完整性、路径安全、逐文件字节一致性及敏感信息模式。

### 2.2 数据库隔离说明

仓库测试中的 `apps/api/tests/test_content_workflow_schema.py:109-149` 会读取配置中的数据库版本，并使用同一服务器的管理连接创建临时库。默认直接执行 pytest 可能连接工作室数据库。为遵守本次验收边界，本次没有按默认配置运行，而是先将 `DATABASE_URL` 显式指向隔离容器内的临时基准库，再运行完整测试。

本次没有读取 `.env` 内容，也没有连接工作室数据库或其所在 PostgreSQL 实例。所有临时数据库在验证结束后删除；隔离容器也已停止并自动删除。

## 3. 七张表逐表核对结果

下表逐表核对字段名称、PostgreSQL 类型、空值、默认值、主键、外键、唯一约束、CHECK、普通索引和部分唯一索引。模型与迁移均按正式设计第 5 节实现。

### 3.1 `content_ideas`

- 模型：`apps/api/app/models/content_idea.py:13-47`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:67-82`。
- 列：`workspace_id uuid NOT NULL`、`project_id uuid NOT NULL`、`title text NOT NULL`、`brief text NULL`、`status text NOT NULL`、`id uuid NOT NULL DEFAULT gen_random_uuid()`、`created_at timestamptz NOT NULL DEFAULT now()`、`updated_at timestamptz NOT NULL DEFAULT now()`。
- 主键：`PRIMARY KEY (id)`。
- 外键：`fk_content_ideas_project_workspace (project_id, workspace_id) -> projects (id, workspace_id)`，`MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_content_ideas_id_workspace UNIQUE (id, workspace_id)`、`uq_content_ideas_id_project_workspace UNIQUE (id, project_id, workspace_id)`。
- CHECK：`ck_content_ideas_status`，仅允许 `draft`、`active`、`archived`。
- 索引：`ix_content_ideas_workspace_project_status_created (workspace_id, project_id, status, created_at DESC)`。
- 未设置 `video_task_id`，`title` 可重复。
- 结论：与正式设计一致。

### 3.2 `workflow_definitions`

- 模型：`apps/api/app/models/workflow_definition.py:22-73`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:21-41`。
- 列：`workspace_id uuid NOT NULL`、`slug text NOT NULL`、`version integer NOT NULL`、`title text NOT NULL`、`description text NULL`、`status text NOT NULL`、`id uuid NOT NULL DEFAULT gen_random_uuid()`、`created_at/updated_at timestamptz NOT NULL DEFAULT now()`。
- 主键：`PRIMARY KEY (id)`。
- 外键：`fk_workflow_definitions_workspace (workspace_id) -> workspaces (id)`，`MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_workflow_definitions_workspace_slug_version (workspace_id, slug, version)`、`uq_workflow_definitions_id_workspace (id, workspace_id)`。
- CHECK：`ck_workflow_definitions_version (version >= 1)`、`ck_workflow_definitions_status`、`ck_workflow_definitions_slug`（正式设计指定的 slug 正则）。
- 部分唯一索引：`uq_workflow_definitions_one_published (workspace_id, slug) WHERE status = 'published'`。
- 普通索引：`ix_workflow_definitions_workspace_slug_version (workspace_id, slug, version DESC)`、`ix_workflow_definitions_workspace_status (workspace_id, status)`。
- 结论：与正式设计一致。独立数据库验证同一工作区同一 slug 的第二个 `published` 版本被部分唯一索引拒绝。

### 3.3 `workflow_steps`

- 模型：`apps/api/app/models/workflow_step.py:22-82`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:42-66`。
- 列：`workspace_id`、`workflow_definition_id` 为 `uuid NOT NULL`；`position integer NOT NULL`；`step_key`、`title`、`role` 为 `text NOT NULL`；`executor_kind text NOT NULL`，Python 默认和数据库默认均为 `manual`；`prompt_key text NULL`；公共 `id`、`created_at`、`updated_at` 与公共约定一致。
- 主键：`PRIMARY KEY (id)`。
- 外键：`fk_workflow_steps_definition_workspace (workflow_definition_id, workspace_id) -> workflow_definitions (id, workspace_id)`，`MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_workflow_steps_definition_position`、`uq_workflow_steps_definition_key`、`uq_workflow_steps_id_workspace`、`uq_workflow_steps_id_definition_workspace`。
- CHECK：`ck_workflow_steps_position`、`ck_workflow_steps_role`、`ck_workflow_steps_executor`、`ck_workflow_steps_step_key`、`ck_workflow_steps_prompt_key`。
- 索引：`ix_workflow_steps_definition_position (workspace_id, workflow_definition_id, position)`。
- 结论：与正式设计一致；`executor_kind` 的 Python 默认和 server default 均存在。

### 3.4 `workflow_instances`

- 模型：`apps/api/app/models/workflow_instance.py:23-93`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:85-108`。
- 列：`workspace_id`、`project_id`、`content_idea_id`、`workflow_definition_id` 为 `uuid NOT NULL`；`status text NOT NULL`；`started_at`、`finished_at` 为 `timestamptz NULL`；公共列与公共约定一致。
- 主键：`PRIMARY KEY (id)`。
- 外键：项目、选题、定义三组复合外键，分别为 `fk_workflow_instances_project_workspace`、`fk_workflow_instances_idea_project_workspace`、`fk_workflow_instances_definition_workspace`，全部 `MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_workflow_instances_id_workspace`、`uq_workflow_instances_id_definition_workspace`、`uq_workflow_instances_id_idea_project_workspace`、`uq_workflow_instances_id_project_workspace`。
- CHECK：`ck_workflow_instances_status` 和 `ck_workflow_instances_times`；时间组合与正式设计的 `draft`、`running`、`succeeded/failed`、`cancelled` 四类完全一致。
- 索引：`ix_workflow_instances_workspace_project_status_created`、`ix_workflow_instances_workspace_idea_status`。
- 结论：与正式设计一致，包括为 `review_records` 准备的精确三列外键目标 `uq_workflow_instances_id_project_workspace`。

### 3.5 `workflow_step_runs`

- 模型：`apps/api/app/models/workflow_step_run.py:27-126`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:109-146`。
- 列：`workspace_id`、`workflow_instance_id`、`workflow_definition_id`、`workflow_step_id` 为 `uuid NOT NULL`；`attempt_number integer NOT NULL`；`idempotency_key`、`status`、`trigger` 为 `text NOT NULL`；`started_at`、`finished_at` 为 `timestamptz NULL`；`duration_ms bigint NULL`；`error_code`、`error_message`、`prompt_key`、`external_ref` 为 `text NULL`；`prompt_sha256 char(64) NULL`；公共列与公共约定一致。
- 主键：`PRIMARY KEY (id)`。
- 外键：`fk_workflow_step_runs_instance_definition_workspace` 和 `fk_workflow_step_runs_step_definition_workspace`，两组共用 `workflow_definition_id`，全部 `MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_workflow_step_runs_attempt`、`uq_workflow_step_runs_idempotency`、`uq_workflow_step_runs_id_workspace`、`uq_workflow_step_runs_id_instance_workspace`。
- CHECK：`ck_workflow_step_runs_attempt`、`ck_workflow_step_runs_status`、`ck_workflow_step_runs_trigger`、`ck_workflow_step_runs_idempotency_key`、`ck_workflow_step_runs_prompt_sha256`、`ck_workflow_step_runs_prompt_key`、`ck_workflow_step_runs_times`。
- 部分唯一索引：`uq_workflow_step_runs_one_active (workspace_id, workflow_instance_id, workflow_step_id) WHERE status IN ('pending', 'running')`。
- 普通索引：`ix_workflow_step_runs_instance_created`、`ix_workflow_step_runs_workspace_status_started`。
- 本表未增加 `project_id`，项目闭合通过实例复合外键完成，与正式设计一致。

### 3.6 `artifact_versions`

- 模型：`apps/api/app/models/artifact_version.py:23-180`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:147-189`。
- 列：项目、选题、类型、逻辑键、版本、标题、状态和公共列为非空；`workflow_instance_id`、`producing_step_run_id`、`content_format`、`body`、`content_sha256 char(64)`、`asset_id`、`parent_version_id` 可空。类型、空值和默认值逐项与正式设计一致。
- 主键：`PRIMARY KEY (id)`。
- 外键：项目、选题、实例、来源节点、素材和自引用父版本共六组，名称与正式设计一致，全部 `MATCH SIMPLE`、`ON DELETE RESTRICT`。
- 唯一：`uq_artifact_versions_logical`、`uq_artifact_versions_id_workspace`、`uq_artifact_versions_id_logical_workspace`、`uq_artifact_versions_id_project_workspace`。
- CHECK：来源形状、载荷、格式、类型、逻辑键、版本、状态、SHA-256、禁止父版本等于自身，共九项，全部存在于模型 Metadata 和迁移。
- 索引：`ix_artifact_versions_logical_version`、`ix_artifact_versions_workspace_status_updated`、`ix_artifact_versions_workspace_project_created`。
- 自引用外键目标唯一约束为 `uq_artifact_versions_id_logical_workspace (id, content_idea_id, artifact_type, artifact_key, workspace_id)`，列顺序与引用列完全一致。
- 结论：与正式设计一致；数据库不保证正文不可变或父版本为直接前驱，这是正式设计的已知边界。

### 3.7 `review_records`

- 模型：`apps/api/app/models/review_record.py:21-102`。迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:190-217`。
- 列：`workspace_id`、`project_id`、`artifact_version_id`、`decision`、`reviewer_kind`、`reviewer_role` 为 `uuid/text NOT NULL`；`workflow_instance_id`、`source_step_run_id` 为可空 UUID；`comment`、`reviewer_ref` 为可空文本；公共列按公共约定。
- 主键：`PRIMARY KEY (id)`。
- 外键：三组复合外键，全部 `MATCH SIMPLE`、`ON DELETE RESTRICT`，详见第 7 节。
- 唯一：`uq_review_records_id_workspace (id, workspace_id)`；未错误地对 `artifact_version_id` 设唯一约束。
- CHECK：`ck_review_records_decision`、`ck_review_records_kind`、`ck_review_records_role`、`ck_review_records_comment`、`ck_review_records_ai_source`、`ck_review_records_source_shape`。
- 索引：`ix_review_records_version_created`、`ix_review_records_kind_created`。
- 结论：与正式设计一致。

### 3.8 物理列顺序差异专项结论

正式设计的字段表把 `id`、`created_at`、`updated_at` 列在前面；实际模型与迁移沿用现有 `workspaces`、`projects`、`assets` 的写法，把业务列放在前面，把 `id`、`created_at`、`updated_at` 放在末尾。

独立核对七张表的 SQLAlchemy Metadata 与迁移后，结论如下：

1. 七张表均只有物理列顺序差异，没有缺列、多列、类型、长度、NULL、默认值或约束差异。
2. ORM 以列名映射，迁移 DDL 以列名定义，查询与业务代码不依赖物理列序号，因此不影响 ORM、迁移、查询和业务兼容性。
3. 正式架构没有规定物理列序；该顺序也与现有模型一致。
4. 按审查任务要求，本项判定为**可接受的实现细节**，不列为缺陷。

## 4. SQLAlchemy Metadata 核对结果

### 4.1 Base Metadata 和模型导出

- `apps/api/app/models/__init__.py:3-31` 正确导入并导出 `ArtifactVersion`、`ContentIdea`、`ReviewRecord`、`WorkflowDefinition`、`WorkflowInstance`、`WorkflowStep`、`WorkflowStepRun`，并继续导出 `Base` 及既有模型。
- 直接枚举 `Base.metadata.tables` 得到 12 张表：既有 5 张表加本次 7 张表，没有第八张新表。
- `apps/api/app/models/content_checks.py` 仅包含 CHECK SQL 常量，未被声明为 ORM 模型，也没有注册为表。
- `apps/api/app/models/__init__.py` 的包导入会加载全部新模型；`apps/api/alembic/env.py:7-9` 使用 `app.models.Base`，因此 Alembic 自动元数据能看到全部模型。

### 4.2 复合外键、目标唯一约束和删除行为

- 七张新表共有 **17 组外键**，全部真实声明在 SQLAlchemy `ForeignKeyConstraint` 中，不是只在迁移 SQL 中临时创建。
- 程序对 17 组外键逐一验证：每个目标列集合及列顺序都在目标表元数据中存在完全匹配的主键或普通 `UNIQUE`；没有指向更宽唯一约束、部分唯一索引或仅主键的错误写法。
- 17 组新外键全部声明 `match="SIMPLE"` 和 `ondelete="RESTRICT"`。独立 PostgreSQL 系统目录确认 17 组外键均为 `confmatchtype = 's'`、`confdeltype = 'r'`。
- 既有 `assets` 的三组外键未被改动，其原有 `MATCH SIMPLE`、无 `ON DELETE RESTRICT` 的历史定义保持不变。
- 唯一自引用外键为 `artifact_versions.parent_version_id -> artifact_versions(id, content_idea_id, artifact_type, artifact_key, workspace_id)`，在模型和迁移中均存在。
- `review_records` 三组外键与正式设计逐列一致，见第 7 节。

### 4.3 CHECK 和部分唯一索引

- 七张表共有 **33 项 CHECK**：`content_ideas` 1 项、`workflow_definitions` 3 项、`workflow_steps` 5 项、`workflow_instances` 2 项、`workflow_step_runs` 7 项、`artifact_versions` 9 项、`review_records` 6 项。全部同时存在于 SQLAlchemy Metadata 和迁移后数据库目录。
- `PROMPT_KEY_CHECK` 被 `workflow_steps` 与 `workflow_step_runs` 共同引用，两者 Metadata SQL 文本一致，数据库 `pg_get_constraintdef` 也完全一致。
- `uq_workflow_definitions_one_published` 与 `uq_workflow_step_runs_one_active` 均声明为 `unique=True` 的 `Index`，`postgresql_where` 分别为 `status = 'published'` 和 `status IN ('pending', 'running')`。
- 独立数据库目录确认两个部分唯一索引都以 `CREATE UNIQUE INDEX ... WHERE ...` 创建。

### 4.4 索引重复、遗漏和列顺序

- 按正式设计逐项比对，索引名称、列、列顺序、排序方向、唯一性和部分谓词全部一致，没有遗漏或擅自增加。
- 正式设计本身包含与唯一约束隐含索引部分或全部重复的普通索引，例如 `ix_workflow_steps_definition_position`、`ix_workflow_definitions_workspace_slug_version`、`ix_artifact_versions_logical_version`，以及若干当前未被外键引用的 `(id, workspace_id)` 唯一约束。这是第三轮审查已记录的既有架构 P2 冗余，实施没有扩大该范围；本次保留以严格符合正式设计。
- 没有发现只在数据库生效、而模型元数据无法表达的约束差异。`alembic check` 在迁移到 `9c4e7b2a1d60` 的独立库上返回 `No new upgrade operations detected.`

## 5. `assets` 复合唯一约束结果

### 5.1 变更范围

- 模型改动仅在 `apps/api/app/models/asset.py:69-74` 增加：

```sql
uq_assets_id_project_workspace UNIQUE (id, project_id, workspace_id)
```

- `git diff` 确认 `apps/api/app/models/asset.py` 只增加该 `UniqueConstraint`，没有修改任何既有列、主键、检查约束、外键、存储路径唯一约束、两个素材版本部分唯一索引或关系声明。
- 迁移 `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:84` 仅新增这一条约束。

### 5.2 创建前预检查

- `_require_assets_identity_unique()` 位于同一迁移的 `:221-249`，在 `:83` 调用、在 `:84` 创建约束之前执行。
- 它统计 `(id, project_id, workspace_id)` 中任一列为 NULL 的行数和重复三元组数；任一不为 0 时抛出 `RuntimeError`，阻止继续迁移。
- 由于 `assets.id` 已是主键，`project_id` 和 `workspace_id` 均为 `NOT NULL`，合法表结构下 NULL 和重复三元组本身不可能存在。该预检查属于防御性检查，不影响正确性；其失败路径缺少行为测试，列为 P2。

### 5.3 外键目标能力和降级

- 独立 PostgreSQL 目录确认该约束为普通 `UNIQUE (id, project_id, workspace_id)`，可作为 `fk_artifact_versions_asset_project_workspace (asset_id, project_id, workspace_id)` 的目标。
- 独立行为测试确认：同项目素材可引用；同工作区其他项目素材和跨工作区素材均被外键拒绝；被成果引用的素材执行 `DELETE` 被 `ON DELETE RESTRICT` 拒绝。
- 降级在删除 `review_records` 和 `artifact_versions` 之后才执行 `op.drop_constraint('uq_assets_id_project_workspace', 'assets', type_='unique')`（迁移 `:255-260`），顺序正确。
- 独立迁移往返对比确认：升级前与降级后，`assets` 的列定义、全部约束定义和索引定义完全恢复为原快照；预先插入的素材行在所有阶段保持不变。

## 6. Alembic upgrade/downgrade 结果

### 6.1 版本链和迁移图

- `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:13-14`：
  - `revision = '9c4e7b2a1d60'`
  - `down_revision = 'e6b14c9f2a73'`
- 脚本图显示：`a2b4954af564 -> e6b14c9f2a73 -> 9c4e7b2a1d60 (head)`。
- 代码 Alembic head 为 `9c4e7b2a1d60`。
- 历史迁移 `apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py` 和 `apps/api/alembic/versions/e6b14c9f2a73_add_asset_status.py` 未修改。

### 6.2 升级顺序

迁移实际顺序与正式设计第 12 节一致：

1. `workflow_definitions`（迁移 `:21-41`）
2. `workflow_steps`（`:42-66`）
3. `content_ideas`（`:67-82`）
4. `assets` 预检查与 `uq_assets_id_project_workspace`（`:83-84`）
5. `workflow_instances`（`:85-108`）
6. `workflow_step_runs`（`:109-146`）
7. `artifact_versions`，含自引用外键（`:147-189`）
8. `review_records`（`:190-217`）

独立系统目录核对确认升级后七张表及其全部约束、外键、索引均已创建，且 `assets` 相对升级前只多出一条唯一约束及其隐含唯一索引。

### 6.3 降级与重复往返

- 降级顺序为：删除 `review_records`、`artifact_versions`、`assets` 新唯一约束、`workflow_step_runs`、`workflow_instances`、`content_ideas`、`workflow_steps`、`workflow_definitions`，对应迁移 `:251-275`。
- 独立 PostgreSQL 16.16 临时库已实际执行 `a2b4954af564 -> e6b14c9f2a73 -> 9c4e7b2a1d60 -> e6b14c9f2a73 -> 9c4e7b2a1d60`。
- 降级后：版本回到 `e6b14c9f2a73`；七张新表全部消失；原有五张表的列、全部约束定义和全部索引定义与升级前快照逐项一致；既有素材行保持原值。
- 再次升级后：版本回到 `9c4e7b2a1d60`，既有素材行仍保持原值。
- 没有重复升级或重复降级问题，也没有误删历史表、历史约束或历史索引。

### 6.4 PostgreSQL 特定行为与失败回滚

- `gen_random_uuid()`、`UUID`、`timestamptz`、部分唯一索引和正则 CHECK 在 PostgreSQL 16.16 上均按预期创建和执行。
- 迁移使用 Alembic transactional DDL 上下文。`apps/api/alembic/env.py:27-36` 在连接事务内运行迁移，PostgreSQL DDL 可事务化；任一建表、建约束或索引失败会整体回滚，不会提交半套结构。
- 未发现依赖未声明扩展或错误迁移顺序的 SQL。

## 7. `review_records` 三组复合外键结果

三组外键均真实声明在 `apps/api/app/models/review_record.py:25-55`，并出现在迁移 `:207-209` 和数据库系统目录中。目标均为普通唯一约束或主键，列顺序完全一致。

| 引用列 | 目标列及唯一目标 | 删除/匹配 | 独立数据库证据 |
| --- | --- | --- | --- |
| `(artifact_version_id, project_id, workspace_id)` | `artifact_versions (id, project_id, workspace_id)`，目标 `uq_artifact_versions_id_project_workspace` | `ON DELETE RESTRICT`，`MATCH SIMPLE` | 同工作区把审核记录 `project_id` 写成另一个项目时，被 `fk_review_records_version_project_workspace` 拒绝 |
| `(workflow_instance_id, project_id, workspace_id)` | `workflow_instances (id, project_id, workspace_id)`，目标 `uq_workflow_instances_id_project_workspace` | `ON DELETE RESTRICT`，`MATCH SIMPLE` | 项目 A 成果搭配项目 B 实例及其节点时，被 `fk_review_records_instance_project_workspace` 拒绝 |
| `(source_step_run_id, workflow_instance_id, workspace_id)` | `workflow_step_runs (id, workflow_instance_id, workspace_id)`，目标 `uq_workflow_step_runs_id_instance_workspace` | `ON DELETE RESTRICT`，`MATCH SIMPLE` | 同项目下实例 A 搭配实例 B 的节点执行时，被 `fk_review_records_step_run_instance_workspace` 拒绝；同项目且实例与节点匹配的独立审核实例可以写入 |

NULL 组合规则核对：

- `ck_review_records_source_shape` 要求 `source_step_run_id` 与 `workflow_instance_id` 同为空或同非空；只填其一时被拒绝。
- `ck_review_records_ai_source` 要求 AI 审核必须填写 `source_step_run_id`，因此也不能通过空值跳过项目闭合。
- 人工或系统审核来源都为空时，实例与节点外键因 `MATCH SIMPLE` 不生效，但成果三列外键仍强制 `project_id` 和 `workspace_id` 与成果一致。
- 独立测试还验证了只有 `workflow_instance_id` 非空而 `source_step_run_id` 为空时同样被来源形状 CHECK 拒绝。

结论：三组外键、目标唯一约束、NULL 组合与同项目闭合均与正式设计一致；不存在跨项目或跨工作区拼接路径。仓库测试缺少第三组外键的直接反例测试，列为 P2；本次独立数据库实测已补验并通过。

## 8. `workflow_step_runs` 约束结果

- `attempt_number`：
  - `ck_workflow_step_runs_attempt` 要求 `attempt_number >= 1`。独立测试插入 `0` 被拒绝。
  - `uq_workflow_step_runs_attempt UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, attempt_number)` 防止同实例同步骤重复尝试号。独立测试插入重复的 `attempt_number = 1` 被该约束拒绝，即使旧行已终态也生效。
- 幂等键：
  - `uq_workflow_step_runs_idempotency UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, idempotency_key)`，并由 `ck_workflow_step_runs_idempotency_key` 拒绝空字符串。
  - 独立测试确认旧尝试终态后复用旧幂等键仍被拒绝；换用新幂等键和新尝试号可以生成下一条尝试。
- 活动唯一索引：
  - `uq_workflow_step_runs_one_active` 精确限制 `(workspace_id, workflow_instance_id, workflow_step_id)`，只包含 `status IN ('pending', 'running')`。
  - 顺序测试确认同一步骤已有 `running` 时不能再插入 `pending`；旧行改为 `failed` 后可插入新尝试。
  - 并发测试使用两个独立连接同时向同一步骤插入 `pending` 行；一个事务提交成功，另一个等待后收到 `uq_workflow_step_runs_one_active` 冲突。最终查询活动行数为 1，没有重复活动记录或提交后可见的竞争窗口。
- 状态、触发和时间：
  - 状态只允许 `pending`、`running`、`succeeded`、`failed`、`cancelled`；触发只允许 `manual`、`retry`、`automated`。
  - `ck_workflow_step_runs_times` 与正式设计逐项一致；独立测试插入缺失结束时间/耗时的 `succeeded` 行被拒绝。
- 结论：数据库约束正确。终态行不得回退为 `pending/running`、恢复事务先终态化旧行再插入新行等规则属于 6D-3B 服务层，数据库只通过活动唯一索引和服务事务边界提供兜底；6D-3A 没有声称数据库已阻止直接 SQL 回退终态。

## 9. `artifact_versions` 约束结果

- 成果版本字段：
  - `artifact_type`、`artifact_key`、`version`、`title`、`status` 为 `NOT NULL`；`content_format`、`body`、`content_sha256`、`asset_id`、`parent_version_id` 可空，与正式设计一致。
  - `uq_artifact_versions_logical UNIQUE (workspace_id, content_idea_id, artifact_type, artifact_key, version)` 保证同一逻辑成果版本号唯一。独立测试重复版本号被拒绝。
- 项目和 workspace 隔离：
  - 项目外键、选题项目外键、实例四列外键、来源节点三列外键、素材三列外键均闭合到同一工作区/项目和相应父行。
  - 独立测试确认跨项目或跨工作区素材被 `fk_artifact_versions_asset_project_workspace` 拒绝；来源节点必须是所写实例的节点。
- 父版本与自引用：
  - `fk_artifact_versions_parent_logical_workspace` 同时绑定父版本 ID、同一选题、同一 `artifact_type`、同一 `artifact_key` 和同一 `workspace_id`。
  - 独立测试确认父版本属于不同逻辑键或不同工作区时被拒绝；`parent_version_id = id` 被 `ck_artifact_versions_parent_not_self` 拒绝。
  - `parent_version_id` 可为空，`MATCH SIMPLE` 在为空时跳过自引用外键，符合首版无父版本的语义。
- 非法引用与载荷形状：
  - `ck_artifact_versions_source` 阻止有来源节点却无来源实例的半组引用。
  - `ck_artifact_versions_payload` 要求正文+格式非空，或至少关联一个素材。独立测试无正文且无素材的版本被拒绝。
- 已知边界：
  - 数据库允许 `v3` 的父版本指向 `v1`，也允许直接 SQL 更新 `body`、`title` 等内容列。这与正式设计第 5.6、14 节一致，验收测试没有把 6D-3B 的服务规则误算为数据库保证。

## 10. `prompt_key` CHECK 结果

### 10.1 约束文本与 PostgreSQL 行为

- CHECK 常量位于 `apps/api/app/models/content_checks.py:8-14`，由 `workflow_steps` 与 `workflow_step_runs` 的模型和迁移共同引用。
- 实际 PostgreSQL 16.16 中，`standard_conforming_strings = on`；两条约束的 `pg_get_constraintdef` 完全一致，包含正确的单反斜杠字面点正则 `\.(md|txt)`，不包含错误转义的双反斜杠形式。
- 去掉了文档展示中的外层 `prompt_key IS NULL OR (...)` 形式后，实际 CHECK 为：

```sql
prompt_key IS NULL
OR (
  char_length(prompt_key) <= 512
  AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\\.(md|txt)$'
)
```

### 10.2 独立样例执行结果

在独立 PostgreSQL 临时库中对 `workflow_steps` 执行了 8 个合法值和 37 个非法值，结果全部与正式设计一致；另在 `workflow_step_runs` 上验证合法 `prompts/writer/script.md` 成功、`prompts/../secret.md` 被 `ck_workflow_step_runs_prompt_key` 拒绝。

- 合法 8 项：`NULL`、`prompts/writer.md`、`prompts/writer/script.md`、`prompts/a/b/c.txt`、`prompts/writer/script-v2.md`、`prompts/role_1/prompt.md`、`prompts/9.md`，以及总长度恰好 512 的 `prompts/` + 501 个 `a` + `.md`。
- 非法 37 项覆盖：空字符串、仅 `prompts`、结尾斜杠、无扩展名、多余路径、绝对路径、盘符路径、`./`、`//`、反斜杠、其他根目录、大写、`.json`、文件名额外点号、空白、首尾空白、以 `-` 或 `_` 开头的路径段、502 个 `a` 导致总长 513、`..`、嵌套 `../..`、URL 编码的 `%2e%2e`、末尾换行、CRLF 和路径内部换行。

### 10.3 仓库测试样例充分性

`apps/api/tests/test_content_workflow_schema.py:880-907` 只参数化了 10 个样例，覆盖合法 md/txt、NULL、基础 `..`、反斜杠、绝对路径、空路径段、其他目录、换行和 513 长度；但没有在仓库测试中覆盖非法扩展名（如 `.json`）、网络编码穿越、单独的 `.`、首尾空白、以 `-`/`_` 开头的段、恰好 512 长度和 `workflow_step_runs.prompt_key` 的实际反例。由于 PostgreSQL CHECK 本身正确且本次独立 8+37 样例全部通过，这是 P2 测试覆盖缺口，不构成 6D-3A 实现失败。

## 11. 测试执行结果

### 11.1 执行方式与真实结果

在隔离 PostgreSQL 容器中预先建立指向 `e6b14c9f2a73` 的临时基准库，并把本地工作区种子名称设置为仓库常量“个人工作室”，然后显式设置隔离容器的 `DATABASE_URL`，禁用字节码与 pytest 缓存写出，实际执行：

```text
cd apps/api && .venv/bin/pytest -q --tb=line
```

最终结果：

```text
166 passed, 1 warning in 11.48s
```

唯一的警告来自 `.venv/lib/python3.12/site-packages/fastapi/testclient.py:1` 的 `StarletteDeprecationWarning`（建议 `httpx2`），与 6D-3A 迁移、模型或数据库约束无关。

第一次隔离测试准备时，审查脚本把临时基准库工作区名称误写为“本地工作区”，导致 `tests/test_init_workspace.py::test_failed_insert_does_not_keep_a_second_slug` 期望“个人工作室”失败，结果为 `165 passed, 1 failed`。这是审查夹具数据与仓库常量不一致，不是实现缺陷；按 `apps/api/app/bootstrap/local_workspace.py:14-16` 修正隔离临时库后重跑得到上述 `166 passed`。

### 11.2 测试是否真正验证数据库行为

- 未发现用 SQLite 代替 PostgreSQL 验证 PostgreSQL 特性的情况。结构、外键、部分唯一索引、CHECK、事务回滚和迁移测试均使用 PostgreSQL。
- 未发现对其他数据库约束使用 mock 绕过的数据库行为测试；SQLAlchemy `Session` 和 `IntegrityError` 是在真实 PostgreSQL 事务/保存点上执行。
- `tests/test_content_workflow_schema.py` 的模块级夹具创建一个随机临时 PostgreSQL 数据库、执行真实 Alembic 迁移、结束删除；每个测试事务在结束后回滚。
- `test_upgrade_downgrade_preserves_existing_business_tables` 真实执行升级、降级和再次升级，不是仅检查源码字符串。
- 全套测试没有跳过项，也没有测试名称与模型定义冲突的问题。

### 11.3 仓库测试覆盖缺口

仓库测试覆盖了七张表创建、主要跨工作区/跨项目/跨定义反例、审核前两组项目闭合、活动唯一索引、幂等键、基本成果版本与父版本引用、部分 `prompt_key` 样例和真实迁移往返。但与本次验收任务清单比较，仍有以下非阻塞缺口：

1. `review_records` 第三组外键 `fk_review_records_step_run_instance_workspace` 没有直接反例测试；现有同工作区跨项目用例触发的是第一/第二组外键。
2. `workflow_step_runs` 没有测试重复 `attempt_number`、`attempt_number = 0`、缺失终态时间字段以及 `workflow_step_runs.prompt_key` 的数据库反例。
3. `workflow_definitions` 的部分唯一索引只验证了定义和 WHERE 文本，没有直接插入第二个 `published` 版本验证拒绝。
4. `artifact_versions` 的父版本跨项目/跨工作区、来源形状和载荷 CHECK 缺少直接反例。
5. `prompt_key` 的仓库样例未覆盖非法扩展名、编码路径穿越、精确 512/513 边界中的合法边界及多种空白/点号形式。
6. 升级测试只断言新表存在及每张新表约束集合非空，没有逐项断言全部 17 组外键和全部 33 项 CHECK 的名称与定义；本报告已通过独立目录核对补全。

这些缺口不改变当前实现正确性，因为本报告已对这些项目执行独立 PostgreSQL 实测且全部通过；其价值在于后续回归保护，列为 P2。

## 12. Git、范围边界与审查包结果

### 12.1 Git 状态与 Alembic head

- 当前 `HEAD` 仍是基线提交 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`，没有新增提交。
- 已修改的跟踪文件仅为：
  - `apps/api/app/models/__init__.py`
  - `apps/api/app/models/asset.py`
  - `apps/api/tests/test_models.py`
- 工作区未跟踪文件包括：
  - `ai-media-studio-6D-3A-review.zip`
  - 新迁移 `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py`
  - 新模型 `artifact_version.py`、`content_checks.py`、`content_idea.py`、`review_record.py`、`workflow_definition.py`、`workflow_instance.py`、`workflow_step.py`、`workflow_step_run.py`
  - 新测试 `apps/api/tests/test_content_workflow_schema.py`
  - `docs/architecture/` 下的正式设计、三份既有架构审查、实施报告（审查开始时该目录已为未跟踪状态）
  - 本报告新增后，`docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md` 将成为唯一由本次审查新增的文件。
- `git diff --check` 无输出，未发现空白错误。
- 代码 Alembic head 经脚本图确认为 `9c4e7b2a1d60 (head)`。工作室数据库的实际 `alembic_version` 因验收边界禁止连接，未由本次独立验证；实施报告声称其为 `e6b14c9f2a73`，本报告不作独立背书。

### 12.2 范围边界

- 未修改历史迁移 `a2b4954af564`、`e6b14c9f2a73`。
- 未新增 AI 模型调用、Agent 自动执行、工作流 API、业务 Service、自动审核、`VideoTask` 状态机改造、分布式任务队列、模型供应商表、`ai_invocations` 或第八张新表。
- 未实现 6D-3B 成果不可变、父版本直接前驱、发布模板不可变、恢复或取消服务逻辑。
- 未修改路由、Service、前端、项目配置、`.env` 或既有五张业务表的列/状态机/历史索引。
- `apps/api/app/models/asset.py` 的唯一改动是新增 `uq_assets_id_project_workspace`。
- 未发现超范围修改。`docs/architecture/` 的未跟踪状态在审查开始时已存在，不能归因于实施阶段新增；实施报告列出的新增文件与工作区实际文件一致。

### 12.3 审查包 ZIP 校验

对象：`ai-media-studio-6D-3A-review.zip`

- `ZipFile.testzip()` 返回 `None`，ZIP 完整有效。
- 共有 30 个条目、28 个文件；没有绝对路径、`..` 路径或符号链接条目。
- 不包含 `.env`、`.env.*` 或密钥文件。
- ZIP 内所有文件均存在对应工作区文件，且逐文件字节内容与工作区完全一致，没有缺失或内容漂移。
- ZIP 包含全部相关模型、历史迁移与新迁移、`test_models.py`、`test_content_workflow_schema.py`、正式设计、三份既有架构审查和实施报告。
- 对 ZIP 内容执行了数据库连接串、`POSTGRES_PASSWORD`、`N8N_ENCRYPTION_KEY`、常见 API Key、AWS Key 和私钥块模式扫描，未发现敏感信息命中。
- ZIP 生成于本报告之前，因此不包含 `6D-3A_IMPLEMENTATION_AUDIT.md`；本次不允许修改既有审查包，本报告没有重打包。

## 13. 发现的问题（P0 / P1 / P2）

### P0

**无。**

### P1

**无。**

### P2

| 编号 | 问题 | 证据与影响 | 建议 |
| --- | --- | --- | --- |
| P2-1 | 仓库数据库测试对部分正式约束缺少直接负向覆盖 | `tests/test_content_workflow_schema.py:436-973` 未直接覆盖第三组审核外键、重复/零 `attempt_number`、第二 published 版本拒绝、父版本跨项目/工作区、完整 `prompt_key` 非法矩阵等。当前实现经独立数据库验证正确；风险在后续回归时可能漏检。 | 在 6D-3B 或测试维护阶段补齐直接 PostgreSQL 反例测试。 |
| P2-2 | 测试夹具依赖配置中的“官方库”并断言其版本 | `tests/test_content_workflow_schema.py:109-149,935-973` 读取 `get_settings().database_url` 检查版本并在同一服务器创建临时库；`tests/test_asset_status_migration.py:89-90` 也断言当前库版本为 `e6b14c9f2a73`。将默认配置误指向共享/生产库时会连接并创建临时库；一旦工作室库升级到 `9c4e7b2a1d60`，旧版本断言还需要同步维护。 | 后续将测试专用管理连接和版本断言与业务工程配置分离；即使迁移后也能明确指定测试基准版本。 |
| P2-3 | 正式设计自带的若干冗余索引在执行记录中保留 | `ix_workflow_steps_definition_position` 等与唯一约束支撑索引重复；若唯一 `(id, workspace_id)` 约束当前未被子表引用。第三轮审查已列为 P2-1，本次按正式设计原样实现，没有额外扩大冗余。 | 保持本阶段范围，后续依据执行计划评估清理；不得在本阶段擅自偏离正式设计。 |
| P2-4 | `assets` 空值/重复预检查的失败路径没有自动化测试，且对合法 schema 不可达 | `_require_assets_identity_unique()` 的逻辑存在且顺序正确（迁移 `:83,221-249`），但 `id` 主键和 `project_id/workspace_id NOT NULL` 已使检查条件不可能成立；仓库测试只验证源码字符串位置。 | 保留为防御性检查即可；如需测试，应通过受控 mock/DDL 模拟调用，不必破坏真实表结构。 |

## 14. 未验证项目及原因

1. **工作室数据库的实际 Alembic 版本和实时结构**：验收规则禁止连接工作室数据库，因此未独立查询；只确认代码迁移链 head 为 `9c4e7b2a1d60`。
2. **把 `9c4e7b2a1d60` 应用到工作室数据库**：不属于本次独立验收范围，且规则禁止修改工作室数据库。
3. **6D-3B 服务规则**：成果正文不可变、父版本直接前驱、版本号连续、已发布模板不可变、节点超时恢复、取消传播、实例状态汇总、归档父级禁写、失败结果迟到拒绝等均属于后续服务阶段，数据库本轮不强制，未作为 6D-3A 验收失败项。
4. **文件系统提示词加载安全**：`CHECK` 只校验字符串；符号链接逃逸、打开时 TOCTOU、文件存在性等留给 6D-3B `prompt_key` 加载服务，未在本阶段实现或验证。
5. **其他 PostgreSQL 版本与生产负载**：本次使用与 `docker-compose.yml` 一致的 PostgreSQL 16.16 做功能和并发验证，未做跨版本矩阵或高负载基准。
6. **敏感信息穷尽扫描**：ZIP 和新增实现采用常见密钥模式扫描，未发现命中；该扫描不能替代完整密钥管理审计。
7. **更新既有审查 ZIP**：本次权限只允许新增审查报告，不允许重打包或修改 ZIP；因此 ZIP 不包含本报告。

## 15. 是否建议批准进入 6D-3B

**建议正式批准 6D-3A，并建议进入 6D-3B。**

理由：

- 七张新表、`assets` 唯一约束、SQLAlchemy Metadata、Alembic 迁移和实际 PostgreSQL 16.16 数据库目录一致，没有缺失或越界对象。
- 迁移升级、降级、再次升级已在独立数据库全部通过，既有五张表结构和素材数据保持无损。
- 三组审核复合外键、活动唯一索引、幂等键、成果来源闭合、自引用父版本和 `prompt_key` CHECK 均已通过独立行为验证。
- 完整测试套件在隔离 PostgreSQL 环境中 `166 passed, 1 warning`，没有跳过或使用 SQLite/mock 冒充数据库约束。
- 没有 P0/P1 缺陷；4 项 P2 均不阻塞数据库基础验收，可在后续测试维护和 6D-3B 阶段处理。

进入 6D-3B 时，应把正式设计第 5.2、5.6、8.1 节规定的服务层不变量和事务规则列为硬性验收门槛，并补齐本报告第 11.3 节列出的测试覆盖缺口；不得把 6D-3A 的数据库边界误解为服务层规则已经实现。
