# 6D-3B-B2-1 实施报告

日期：2026-12-18

状态：实现和自测已完成，等待验收。本报告不宣布本阶段正式通过。

HEAD 仍是 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。没有提交 Git。

## 1. 实际实现的 Service 和 API

本批次只做选题、工作流模板、工作流实例的创建与查询。没有节点领取、执行、重试、取消，没有成果版本，没有审核，没有模型调用。

工作区一律来自服务端本地工作区（`slug = local`）。请求体和查询参数里的 `workspace_id` 返回 422，错误码 `workspace_id_not_allowed`。客户端不能指定 `version`、实例状态、选题归档状态，也不能改 `workflow_definition_id`。

### 选题 `app/services/content_ideas.py`

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/api/v1/projects/{project_id}/content-ideas` | 创建。状态只能是 `draft` 或 `active` |
| GET | `/api/v1/projects/{project_id}/content-ideas` | 分页。未指定状态时隐藏 `archived` |
| GET | `/api/v1/content-ideas/{idea_id}` | 详情 |
| PATCH | `/api/v1/content-ideas/{idea_id}` | 只改 `title`、`brief` |
| POST | `/api/v1/content-ideas/{idea_id}/archive` | `draft` 或 `active` 改为 `archived`。同一条已归档选题再归档，返回当前行且不改 `updated_at` |

找不到项目或选题为 404。已归档项目上的创建、修改、归档为 422 `project_archived`。已归档选题的修改为 422 `content_idea_archived`。

### 模板 `app/services/workflow_definitions.py`

模板属于工作区，不挂项目。

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/api/v1/workflow-definitions` | 创建 `draft`。`version` 由服务取 `max(version) + 1`，新 slug 从 1 开始 |
| GET | `/api/v1/workflow-definitions` | 可按 `slug`、`status` 分页。默认隐藏 `archived`。`status=published` 即已发布模板 |
| GET | `/api/v1/workflow-definitions/{definition_id}` | 定义和步骤。步骤按 `position`、`id` 升序 |
| PATCH | `/api/v1/workflow-definitions/{definition_id}` | 只改草稿的 `title`、`description` |
| PUT | `/api/v1/workflow-definitions/{definition_id}/steps` | 只替换草稿步骤。步骤 `id` 由服务生成 |
| POST | `/api/v1/workflow-definitions/{definition_id}/publish` | `draft -> published`。没有步骤则 422，定义保持 `draft` |
| POST | `/api/v1/workflow-definitions/{definition_id}/archive` | 只允许 `published -> archived`。重复归档返回当前行 |
| POST | `/api/v1/workflow-definitions/{definition_id}/new-version` | 复制为同一 slug 的下一个 `draft`。定义和步骤都是新 `id` |

已发布或已归档模板的标题、说明和步骤原地修改返回 422 `workflow_definition_not_draft`，数据库行不变。同一 slug 已有 `published` 时再发布另一版本，返回 409 `workflow_definition_published_conflict`。版本号冲突返回 409 `workflow_definition_version_conflict`。

CORS 增加了 `PUT`，否则步骤替换无法从浏览器发出。没有改其他 CORS 来源。

### 实例 `app/services/workflow_instances.py`

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/api/v1/content-ideas/{idea_id}/workflow-instances` | 用一个已发布模板创建 `draft` 实例 |
| GET | `/api/v1/content-ideas/{idea_id}/workflow-instances` | 该选题下的实例列表 |
| GET | `/api/v1/workflow-instances/{instance_id}` | 详情。含固定的模板 slug、version、status、有序步骤，以及每步最新尝试 |

没有取消接口，没有节点领取接口，响应里没有 `video_task_id`。

创建规则：

- 模板必须是当前工作区的 `published`。草稿、已归档模板返回 422 `workflow_definition_not_published`。
- 已发布但没有步骤的模板返回 422 `workflow_definition_empty`。数据库允许这种行，服务拒绝拿它建实例。
- 项目或选题已归档则拒绝，并且不插入实例。
- 别的工作区的模板或选题按不存在处理，返回 404，不插入实例。
- 新实例 `status = draft`，`started_at` 和 `finished_at` 都为空。
- `workflow_definition_id` 写成创建当时的定义主键。之后新建模板版本、归档旧版本，都不改这个外键。

详情里的 `latest_step_runs` 按每个步骤的最大 `attempt_number` 读取。本批次创建实例时不插入 `workflow_step_runs`，所以正常创建后这个列表为空。

## 2. 新增与修改文件

本批次新增：

- `apps/api/app/services/content_ideas.py`
- `apps/api/app/services/workflow_definitions.py`
- `apps/api/app/services/workflow_instances.py`
- `apps/api/app/schemas/content_idea.py`
- `apps/api/app/schemas/workflow_definition.py`
- `apps/api/app/schemas/workflow_instance.py`
- `apps/api/app/api/v1/content_ideas.py`
- `apps/api/app/api/v1/workflow_definitions.py`
- `apps/api/app/api/v1/workflow_instances.py`
- `apps/api/tests/__init__.py`
- `apps/api/tests/conftest.py`
- `apps/api/tests/workflow_factory.py`
- `apps/api/tests/test_b2_scope.py`
- `apps/api/tests/test_content_ideas.py`
- `apps/api/tests/test_workflow_definitions.py`
- `apps/api/tests/test_workflow_instances.py`
- `docs/architecture/6D-3B-B2-1_IMPLEMENTATION_REPORT.md`

本批次修改：

- `apps/api/app/api/v1/router.py`：挂上上述三个路由。
- `apps/api/app/main.py`：CORS 方法增加 `PUT`。

没有修改 `workflow_locks.py`、VideoTask、七张工作流表的模型、已有 Alembic 版本，也没有改 `docs/TECHNICAL_ARCHITECTURE.md`。6D-3B 实施计划第 14 节要求本阶段不改那份架构文档。

工作区里原先就有、本批次没有再改的未提交内容包括：6D-3A 模型与迁移、B1 锁和提示词文件、三份历史审查 ZIP，以及已跟踪文件上的 6D-3A diff（`models/__init__.py`、`models/asset.py`、`tests/test_models.py`）。那些 diff 是注册七张表和 `uq_assets_id_project_workspace`，不是本批次写入的。

## 3. 数据库约束和事务处理

没有新表，没有新列，没有新迁移。Alembic 版本目录仍是：

- `a2b4954af564_create_core_business_tables.py`
- `e6b14c9f2a73_add_asset_status.py`
- `9c4e7b2a1d60_create_content_workflow_tables.py`

服务使用已经验收的约束，不绕过它们：

- 选题状态：`ck_content_ideas_status`。
- 模板版本：`ck_workflow_definitions_version`、`uq_workflow_definitions_workspace_slug_version`。
- 同一 slug 同时只有一个 `published`：部分唯一索引 `uq_workflow_definitions_one_published`。
- 步骤：`position >= 1`，同一版本内 `position` 和 `step_key` 唯一，`prompt_key` 使用与 `ck_workflow_steps_prompt_key` 相同的整段正则。服务不先做 URL 解码。
- 实例时间：新建为 `draft` 且两个时间列为空，满足 `ck_workflow_instances_times`。
- 实例外键把选题、项目、工作区绑在一起，并把 `workflow_definition_id` 绑到同一工作区的定义。

事务：

- 写操作进入 `workflow_write`。这个上下文不提交。成功后由 `get_db` 在请求结束时提交。
- 服务内部没有 `session.commit()`，没有 `begin_nested()`，没有 SAVEPOINT。
- 任何异常离开 `workflow_write` 时，锁模块回滚根事务。已知的唯一冲突先映射成领域异常，再由这次回滚丢掉半成品。
- 发布、归档和草稿内容更新使用 `UPDATE ... WHERE status = :expected`。受影响行数不是 1 就回滚并拒绝。
- 替换步骤时，先确认仍是草稿，再在同一事务里删除旧步骤并插入新步骤。校验失败发生在删除之前；中途失败则整笔回滚，旧步骤还在。
- 新版本插入新定义和新步骤，不更新来源行。
- 创建实例时，实例插入和随后的实例行锁在同一个 `workflow_write` 里。失败时测试确认实例行和步骤执行行都没有留下。
- 持锁期间没有调用模型、网络或文件读取。

锁等待 `55P03` 映射为 409 `lock_timeout`。

## 4. 锁调用顺序

全部写锁都来自 `workflow_locks.py` 的公共函数。服务自己不写 `FOR UPDATE`。

| 写操作 | 实际加锁顺序 |
| --- | --- |
| 创建选题 | `project` |
| 修改选题 | `project` → `content_idea` |
| 归档选题 | `project` → `content_idea` |
| 创建模板，该 slug 已有行 | `workflow_definition`（锁最新一条） |
| 创建模板，slug 还不存在 | 只有 `workflow_write`，没有可锁的定义行 |
| 修改、替换步骤、发布、归档、新建版本 | `workflow_definition` |
| 创建实例 | `project` → `content_idea` → `workflow_definition` → `workflow_instance` |

可以跳过还没有目标行的等级。模板写入不锁项目和选题。创建实例不锁 `workflow_step_run`，因为本批次不插入步骤执行记录。测试用真实 PostgreSQL 会话记录了选题更新和实例创建的调用顺序。

`lock_content_idea` 对已归档选题会抛错。归档接口在这个异常上不再修改行，只把已经锁住的当前行返回。这不是绕过归档，因为没有任何列被写入。已归档项目会先被 `lock_project` 拒绝，包括对一条已经归档的选题再次归档。

## 5. 归档保护

已归档项目拒绝：

- 新建选题
- 修改选题
- 归档选题
- 创建工作流实例

这些路径都先锁项目。测试核对了数据库行没有变化。

已归档选题拒绝：

- 修改标题或说明
- 创建工作流实例

选题详情和列表仍然可以读。列表默认不显示已归档选题，显式 `status=archived` 可以查到。

本批次没有第二个写选题或写实例的入口。模板不属于项目，项目或选题归档不会冻结模板。这和正式设计一致。

## 6. 模板版本化

没有新增版本字段。版本使用 `workflow_definitions.version`，唯一约束是 `(workspace_id, slug, version)`。

- 草稿可以改标题、说明，也可以整表替换步骤。
- `published` 之后，服务不再改该行的标题、说明，也不再改它的步骤。
- 要改流程必须调用新版本接口。新行的版本号是同一工作区和 slug 上的 `max(version) + 1`，状态是 `draft`，步骤是新主键。
- 旧行的 id、version、标题、说明、状态、步骤主键和 `updated_at` 在新版本创建后保持不变。测试按这些列做了整行比较。
- 已有实例继续指向创建时的 `workflow_definition_id`。把旧版本归档并发布新版本之后，实例外键和旧版本号都不变。
- 第二个 `published` 被服务预检和部分唯一索引拒绝，旧的已发布行保持 `published`，新草稿保持 `draft`。

数据库没有步骤快照表。实例“固定模板版本”就是保存那个定义主键。步骤继续属于该定义行。已发布定义在服务层不可改，所以实例看到的步骤集合不会被原地替换。

## 7. 测试结果

新增测试在 `apps/api` 执行：

```text
.venv/bin/pytest -q --tb=short tests/test_b2_scope.py tests/test_content_ideas.py tests/test_workflow_definitions.py tests/test_workflow_instances.py
30 passed, 1 warning in 3.40s
```

30 个里有 4 个静态边界检查（服务不提交、不开 SAVEPOINT、不引用 VideoTask、不新增迁移、写操作走 `workflow_write`）。另外 26 个在独立 PostgreSQL 上核对 HTTP 结果和数据库最终行。

覆盖了选题的创建、查询、修改、归档、跨工作区、已归档项目、已归档选题；模板的草稿、修改、发布、空模板发布失败、已发布不可原地修改、新版本不改变旧版本、步骤排序、工作区隔离；实例的已发布模板可创建、草稿和空节点不可创建、已归档项目和选题拒绝、跨工作区拒绝、版本固定，以及创建失败后实例和步骤执行记录都回滚。

既有相关测试：

```text
.venv/bin/pytest -q --tb=line tests/test_projects.py tests/test_video_tasks.py tests/test_executions.py tests/test_assets.py tests/test_archive_locks.py tests/test_workflow_locks.py tests/test_health.py tests/test_models.py tests/test_prompt_files.py tests/test_init_workspace.py
165 passed, 1 warning in 7.63s
```

```text
.venv/bin/pytest -q --tb=line tests/test_workflow_locks_postgres.py
13 passed, 1 warning in 3.76s
```

唯一警告是 Starlette 对 `httpx` 的既有弃用警告。

没有运行 `test_content_workflow_schema.py` 和 `test_asset_status_migration.py`。这两份既有测试会读取工作室库连接，并在共享 PostgreSQL 上建临时库、执行 Alembic。本批次按隔离要求避开它们。它们的源文件没有被本批次修改。

## 8. PostgreSQL 隔离

`tests/conftest.py` 的 `workflow_pg` 只在新增测试请求时启动。

- 镜像 `postgres:16.16-alpine3.25`。
- 容器名 `wf6d3b-b21-<端口>`，`--rm`，不挂数据卷，结束后 `docker rm -f`。
- 只绑定 `127.0.0.1` 的临时高位端口，拒绝 5432 和 1024 以下端口。
- 库名 `wf6d3b_` 加 16 位十六进制。用户 `wf_b21`，容器内 `trust`，连接串不含口令。
- 用 `Base.metadata.create_all` 建空库。不调用 Alembic，不连接工作室 `DATABASE_URL`。夹具会读取配置里的 URL，只为了断言两者不相等。
- 测试结束后没有残留的 `wf6d3b` 容器。

既有项目、任务、执行和素材测试仍使用它们原来的工作室库回滚事务。那是这些旧测试的既有做法，不是本批次新增测试的连接。

## 9. 尚未解决的问题

- 同一 slug 的并发新版本只锁来源定义那一行。锁助手一个事务只能锁一个 definition id，不能把该 slug 的每一行都锁住。重复版本号由 `uq_workflow_definitions_workspace_slug_version` 拒绝，失败方整笔回滚并返回 409。成功的行不会覆盖旧版本。
- 已发布模板和成果正文的不可变仍然不是数据库触发器。绕过服务的 SQL 可以改这些行。正式设计把验收范围定在服务和接口。
- 本批次不插入 `workflow_step_runs`。领取、执行、重试、取消、汇总留在后续批次。
- 工作室库如果还没有 6D-3A 的表，这些新接口会因缺表失败。本批次没有升级工作室库。
- B1 留下的提示词根目录祖先符号链接问题没有在这里处理。本批次没有开放提示词读取接口。
- 一个事务仍然只能锁一个项目、一条选题、一个模板。

## 10. Git 状态

没有执行 commit、reset、clean、stash、checkout。HEAD 没有移动。

本批次结束后 `git diff` 里由本批次造成的已跟踪文件变更只有：

- `apps/api/app/api/v1/router.py`
- `apps/api/app/main.py`

`apps/api/app/models/__init__.py`、`apps/api/app/models/asset.py`、`apps/api/tests/test_models.py` 的未提交 diff 是先前的 6D-3A 变更，本批次没有再编辑。

历史 ZIP `ai-media-studio-6D-3A-review.zip`、`ai-media-studio-6D-3B-B1-review.zip`、`ai-media-studio-6D-3B-B1-R1-review.zip`、`ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` 都还在。本批次另写 `ai-media-studio-6D-3B-B2-1-review.zip`。
