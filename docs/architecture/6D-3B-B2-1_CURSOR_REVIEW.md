# 6D-3B-B2-1 独立代码审查

日期：2026-12-18

审查方式：只读对照源码、测试断言、已验收锁模块、模型与 `9c4e7b2a1d60` 迁移文本。没有修改业务代码，没有重跑 pytest，没有执行 Alembic，没有连接工作室数据库，没有执行 Git commit、reset、clean、stash 或 checkout。

HEAD 仍是 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。已跟踪 diff 只有 `apps/api/app/api/v1/router.py`、`apps/api/app/main.py`，以及先前就存在的 `models/__init__.py`、`models/asset.py`、`tests/test_models.py`。`workflow_locks.py` 不在本批次 diff 中。实施报告对文件范围的描述与当前工作区一致。报告里的“30 passed”没有在本次审查中复跑，下面的结论不依赖那次通过。

## 总体结论

**有条件通过。**

选题、模板、实例三条写路径都从服务端本地工作区取 `workspace_id`。已归档项目和已归档选题的写入口会先被行锁拒绝，并且不会先改对象再抛错。已发布模板没有服务层原地改标题、说明或步骤的入口。写操作都在 `workflow_write` 内，服务里没有 `commit`、`begin_nested` 或 SAVEPOINT。

条件是：同一 slug 的并发新建版本没有被行锁串行化。重复版本号由唯一约束打成 409 并整笔回滚，不会覆盖旧版本，但两个请求不会都成功并得到连续版本号。这条路径也没有被两个数据库会话测到。下一阶段不要把“并发新版本会排队且都成功”当成已经成立的行为。

没有 P0 或 P1。不要求先改业务代码再进入 B2-2。

## 问题清单

### P0

无。

### P1

无。

### P2

1. **同一 slug 的版本分配没有串行化。** 分类：真实偏差。严重程度：P2。
   - 文件：`apps/api/app/services/workflow_definitions.py` 第 197–205、282–296、509–521 行；锁限制在 `apps/api/app/services/workflow_locks.py` 第 328–334 行；唯一约束在 `apps/api/app/models/workflow_definition.py` 第 32–37 行。
   - 触发条件：同一工作区、同一 slug 上，两个事务分别锁住不同的定义行，同时计算 `max(version) + 1`。典型情况是对 v1 和 v2 同时调用 `new-version`，或者对旧版本调用 `new-version` 的同时，另一个事务因为锁的是最新一行而创建同 slug 的下一版。slug 尚不存在时，两次并发创建都没有定义行可锁，也会同时得到 version 1。
   - 实际影响：后插入的一方碰到 `uq_workflow_definitions_workspace_slug_version`，映射为 409 `workflow_definition_version_conflict`，`workflow_write` 回滚新定义和新步骤。先成功的行保留，旧版本的 id、版本号和步骤不被改写。失败方需要重试。这和正式计划第 8 节“在同一工作区和 slug 的行锁内取 max(version) + 1”不一致。已验收的锁助手一个事务只能锁一个 definition id，本批次不能在不改锁模块的前提下把该 slug 的每一行都锁住。实施报告第 9 节已经写明这个边界。
   - 不构成数据损坏，因此不是 P1。

### P3

1. **再次发布已经是 `published` 的模板会直接返回当前行。** 分类：非阻塞。严重程度：P3。
   - 文件：`apps/api/app/services/workflow_definitions.py` 第 439–442 行。
   - 触发条件：对一个已有步骤的已发布定义再调用 publish。
   - 实际影响：不执行 `UPDATE`，标题、说明、步骤和 `updated_at` 都不变。没有步骤时返回 422，状态保持 `published`。这和报告里“draft → published”的单向描述不完全一样，但不是原地改内容。

2. **实例插入后的关联复查比较的是内存字段。** 分类：非阻塞。严重程度：P3。
   - 文件：`apps/api/app/services/workflow_instances.py` 第 177–190 行。
   - 触发条件：创建实例并 `flush` 之后。
   - 实际影响：`project_id`、`content_idea_id`、`workflow_definition_id` 就是上面刚赋的值，复查不会单独发现写错。真正挡住跨项目、跨工作区的是第 177–183 行使用的锁内主键，以及模型里三组复合外键（`apps/api/app/models/workflow_instance.py` 第 26–46 行）。当前赋值与锁内对象一致，没有发现写错路径。创建路由也没有把 `WorkflowInstanceNotFoundError` 映射成 404；这条异常在现有赋值下到不了路由。

3. **草稿模板不能归档。** 分类：非阻塞，与计划一致。严重程度：P3。
   - 文件：`apps/api/app/services/workflow_definitions.py` 第 482–485 行。
   - 触发条件：对 `draft` 调用 archive。
   - 实际影响：422 `workflow_definition_status_invalid`，行保持 `draft`。正式计划 3.2 只允许 `published → archived`。默认列表不隐藏草稿，弃用草稿会一直留在列表里。这是范围选择，不是漏掉的写保护。

## 三个重点风险

### 1. 工作区隔离和客户端伪造 `workspace_id`

结论：没有发现客户端指定工作区并被写入的路径。

工作区只来自 `get_local_workspace`（`apps/api/app/api/deps.py` 第 13–28 行）。查询参数里的 `workspace_id` 在进入路由前返回 422 `workspace_id_not_allowed`。三个路由对 JSON 对象顶层的 `workspace_id` 同样返回这个错误码，例如 `apps/api/app/api/v1/content_ideas.py` 第 108–117 行。请求 Schema 都是 `extra="forbid"`（`apps/api/app/schemas/content_idea.py` 第 14 行，`workflow_definition.py` 第 20 行，`workflow_instance.py` 第 17 行），因此 body 里不能带 `version`、选题归档状态或实例状态。

服务写入的 `workspace_id` 是函数参数，不是请求字段：

- 选题：`content_ideas.py` 第 91–93 行。
- 模板：`workflow_definitions.py` 第 293–294 行。
- 实例：`workflow_instances.py` 第 177–181 行。

另一工作区的项目、选题、模板在锁或查询的 `WHERE workspace_id = 当前工作区` 中变成不存在，返回 404，并且测试用另一条连接核对了行没有变化（`tests/test_content_ideas.py` 第 91–120 行，`tests/test_workflow_definitions.py` 第 166–196 行，`tests/test_workflow_instances.py` 第 195–235 行）。步骤上的 `workspace_id` 同样由服务写入（`workflow_definitions.py` 第 252–253、524–525 行）。嵌套字段里的 `workspace_id` 会被 `extra="forbid"` 拒绝，服务不读取它。

本阶段没有用户和行级安全。隔离边界是 `slug = local` 的本地工作区，不是调用方身份。这和 6D-3A、正式 6D-3B 一致。

### 2. 已归档项目、已归档选题，以及已发布模板

结论：本批次写入口上的归档拒绝和已发布冻结成立。模板不因项目或选题归档而冻结，这是正式计划第 0 节第 4 条。

已归档项目：

- `lock_project` 在加锁后检查状态（`workflow_locks.py` 第 158–168 行）。
- 新建选题、修改选题、归档选题、创建实例都先锁项目（`content_ideas.py` 第 90、160、176 行；`workflow_instances.py` 第 165 行）。
- 异常在改标题、改状态或 `session.add` 之前抛出。已归档项目上再次归档一条已经归档的选题，也会先被项目锁拒绝。

已归档选题：

- `lock_content_idea` 抛 `WorkflowIdeaArchivedError`（`workflow_locks.py` 第 178–187 行）。
- 修改选题不捕获这个异常，事务回滚，返回 422 `content_idea_archived`。
- 创建实例同样不捕获，不插入实例。
- 重复归档捕获这个异常后只返回当前行（`content_ideas.py` 第 177–187 行），没有给列赋值。`tests/test_content_ideas.py` 第 69–80 行用独立会话比较了 `updated_at`。

已发布模板没有原地修改入口：

- 标题和说明的 `UPDATE` 带 `status = 'draft'`，受影响行数不是 1 就回滚（`workflow_definitions.py` 第 373–384 行）。
- 替换步骤先做同样的条件更新，行数不是 1 时还没有执行 `DELETE`（第 405–423 行）。
- 发布只把 `draft` 改成 `published`（第 457–465 行）。归档只把 `published` 改成 `archived`（第 486–495 行），不改步骤，也不改实例外键。
- 新版本插入新的定义行和步骤行，不给来源行赋值（第 512–535 行）。
- 全文没有 `definition.title =` 或对已加载步骤列的赋值。模型没有 ORM relationship，不存在级联把新步骤写回来源定义。

因此，服务层能对已发布行做的状态变化只有 `published → archived`。绕过服务的 SQL 仍可改这些行。正式设计把这条规则留在服务层，本批次没有加触发器，这一点符合 6D-3A 第 14 节和正式计划第 13 节。

被实例引用的草稿还会被 `_in_use` 拒绝（第 371–372、403–404 行）。正常接口不能拿草稿创建实例，所以这是额外防线，不是已发布冻结的替代品。

### 3. 新版本的版本号、唯一约束、并发和回滚

结论：单事务里的版本公式、冲突映射和回滚是对的。并发时不能保证两个调用都成功。

单事务行为：

- 新 slug 从 1 开始；已有行则是 `max(version) + 1`（`workflow_definitions.py` 第 197–205 行）。客户端 Schema 没有 `version` 字段。
- 已有 slug 的创建会锁最新一行（第 282–292 行）。复制新版本只锁来源那一行（第 510 行），然后在同一把锁里读取来源步骤。来源步骤不会在复制过程中被同一行上的替换请求改掉。
- 定义插入和步骤插入都在同一个 `workflow_write` 里。版本冲突发生在第一次 `flush`（第 521 行），此时新步骤还没插入。
- `IntegrityError` 在离开 `with workflow_write` 之前就被转成领域异常；上下文退出时回滚根事务（`workflow_locks.py` 第 139–144 行）。服务内没有 `commit`。成功后的提交只发生在 `get_db`（`apps/api/app/db/session.py` 第 25–32 行）或测试夹具里同等的请求结束提交（`tests/conftest.py` 第 146–151 行）。
- 已知约束名才映射成 409。`uq_workflow_definitions_workspace_slug_version` 对应版本冲突，`uq_workflow_definitions_one_published` 对应第二个已发布版本（`workflow_definitions.py` 第 144–152 行）。未知约束继续抛出。部分唯一索引仍在模型里（`workflow_definition.py` 第 48–54 行），和迁移 `9c4e7b2a1d60` 中的索引同名。

并发缺口就是上面的 P2。顺序执行时，第二个已发布版本会在 `UPDATE` 前被预检拒绝（`workflow_definitions.py` 第 447–456 行），旧的已发布行保持 `published`，新草稿保持 `draft`。两个草稿同时发布时，预检可能都看不到对方尚未提交的更新；这时靠部分唯一索引产生 `IntegrityError`，失败方整笔回滚。这个竞态的代码路径存在，测试没有用两个会话打到索引。

创建实例的锁顺序是项目、选题、模板、插入、再锁新实例（`workflow_instances.py` 第 165–186 行）。模板锁在插入之前，插入之后没有再锁模板或步骤执行。模板自身的修改只锁定义，不回头锁项目。这和正式计划第 5 节、已验收锁顺序一致。`tests/test_workflow_instances.py` 第 294–342 行包住真实锁函数记录了这次调用顺序，不是只断言返回值。

## 测试覆盖缺口

本批次多数写测试在请求或 `run()` 提交之后，用另一个 `Session(engine)` 读已提交行。`idea_row`、`definition_row`、`instance_count`（`tests/workflow_factory.py` 第 168–229 行）核对的是数据库最终状态，包括跨工作区拒绝、归档项目拒绝、已发布模板整行不变、新版本不改旧行、实例外键仍指向创建时的定义。这些断言是有效的。

下面这些没有被测到，或断言弱于报告的说法：

| 缺口 | 分类 | 影响 |
| --- | --- | --- |
| 没有两个独立会话同时 `new-version` 或同时 publish，因此没有打到 `IntegrityError` → 409 的映射，也没有证明失败事务里的新定义和新步骤都消失 | 测试覆盖不足 | 不能用现有 30 个测试证明 P2 的失败模式。映射和回滚只能从源码确认 |
| `test_create_failure_rolls_the_transaction_back` 在实例 `flush` 之后抛错，再查实例数量，这能证明已 flush 的实例不会提交。随后把整张 `workflow_step_runs` 计为 0（`tests/test_workflow_instances.py` 第 380–382 行） | 测试覆盖不足 | 本批次从不插入步骤执行。空表不能证明“插入了步骤执行再回滚”。报告第 7 节这句话过满 |
| 顺序发布冲突走的是预检，不是 `uq_workflow_definitions_one_published` | 测试覆盖不足 | 删掉部分唯一索引后，现有单线程测试仍会通过 |
| 模板路由的 body `workspace_id`、草稿归档、已发布模板重复归档的 `updated_at`、已归档模板创建实例，没有各自的 HTTP 用例 | 测试覆盖不足 | 对应代码与已测分支相同或只返回当前行。没有看到因此漏掉的写路径 |
| `test_content_workflow_schema.py` 未运行 | 验收覆盖缺口，不是本批次逻辑缺陷 | 见下一节 |
| `test_asset_status_migration.py` 未运行 | 不构成 B2-1 行为缺口 | 见下一节 |

`test_b2_scope.py` 只扫描源码字符串：没有 `session.commit(`、`begin_nested(`、`SAVEPOINT`、`VideoTask`，以及写服务提到 `workflow_write`、没有自己写 `with_for_update`。这些检查和源码一致，但不能代替事务测试。

### 未运行的两份既有测试

`tests/test_content_workflow_schema.py` 里，`test_migration_declares_previous_head_and_asset_precheck` 和 `test_metadata_declares_composite_foreign_keys_and_partial_indexes` 不连接数据库。其余用例会读取工作室库的 `alembic_version`，再在同一台 PostgreSQL 上 `CREATE DATABASE` 并执行 Alembic 到 `9c4e7b2a1d60`。它证明的是迁移后的复合外键、部分唯一索引、`prompt_key` CHECK 和跨工作区拒绝，而不是本批次的服务分支。

本批次数据库测试用 `Base.metadata.create_all`（`tests/conftest.py` 第 116 行），不走 Alembic。因此它们证明的是 ORM 模型上的服务行为。本次对照了模型和 `9c4e7b2a1d60`：版本唯一约束、`uq_workflow_definitions_one_published`、步骤唯一约束和 `prompt_key` 正则同名，表达式与 `app/models/content_checks.py` 一致。跳过该文件没有留下一个已经能指出的服务漏洞，也没有重新证明“Alembic 升级出来的约束名与服务映射一致”。按本批次的隔离要求，不该为了补跑去连接工作室库。

`tests/test_asset_status_migration.py` 的多条用例通过 `create_db_engine()` 使用工作室库，再用 savepoint 回滚。范围是素材状态列和 `e6b14c9f2a73`。本批次没有改素材写路径，也没有改这个迁移。不跑它不削弱选题、模板、实例的验收，只说明全量 pytest 没有在本次完成。正式计划第 11 节的全量回归与“新测试不碰工作室库”在这里冲突；本批次选择了后者，这个选择是对的。

## 架构约束

符合 6D-3A、B1 和正式 6D-3B 的部分：

- 没有新表、新列、新迁移，也没有改三份历史迁移。
- 没有改 `workflow_locks.py`。写锁都从该模块的公共函数进入，服务自己不写 `FOR UPDATE`。
- 锁顺序没有倒置。可以跳过还没有目标行的等级。模板写入不锁项目和选题。创建实例在持有实例锁之后没有再锁模板。
- `workflow_write` 不提交；异常离开该块时回滚根事务。服务不在持锁期间调用模型、网络或提示词文件。
- 已发布不可变、归档禁写、第二个 `published`、实例固定 `workflow_definition_id`，都按服务规则实现，没有补触发器。
- 路由不写 SQL，服务不抛 `HTTPException`。404、409、422 的划分与现有接口一致。
- `main.py` 只在 CORS 方法里增加 `PUT`。`router.py` 只挂上三个路由。
- 没有改 `docs/TECHNICAL_ARCHITECTURE.md`，与计划第 14 节一致。
- 没有节点领取、重试、取消、成果或审核接口，也没有 `video_task_id`。

没有发现对本批次范围的架构违反。P2 是计划第 8 节与 B1“一个事务只能锁一个定义”之间已经写明的缺口，不是新的越权实现。

## 是否建议进入下一阶段

建议进入 B2-2。

不需要先修复本批次业务代码。进入下一阶段时保持这两条边界：并发新版本的失败模式是 409 和整笔回滚，不是两个请求都拿到连续版本号；不要在 B2-2 里顺手修改已验收的 `workflow_locks.py`。两份会读取工作室库的既有测试继续不要在未获准时运行。

本审查到此停止，不开始 B2-2。
