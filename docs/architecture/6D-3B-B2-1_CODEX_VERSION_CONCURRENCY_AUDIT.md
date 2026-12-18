# 6D-3B-B2-1 模板版本并发分配专项审查

日期：2026-12-18  
审查基线：main，f5c0b74ce55eafb769ca11c1e7d443caa0072098  
审查对象：B2-1 模板新版本并发分配路径  
审查方式：源码与控制约束静态核对；独立 PostgreSQL 16.16 容器；两个真实独立 SQLAlchemy Session 并发实测。

## 1. 总体结论

**总体结论：有条件通过。**

- 未发现 P0 或 P1。
- 保留 1 项 P2：同一工作区和 slug 的并发 new-version 请求，在锁定不同源版本行时没有按 slug 串行分配版本号，可能同时计算出相同的 max(version) + 1。
- 当前数据库唯一约束会拒绝其中一个请求，Service 将该冲突映射为 WorkflowDefinitionVersionConflictError，路由返回 409 workflow_definition_version_conflict；失败事务完整回滚，成功版本完整保留。
- 实测未发现版本覆盖、数据损坏或孤儿数据。当前 409 作为唯一约束兜底是安全的，符合 6D-3B 的冲突错误分类；但它没有实现实施计划第 8 节所写的“同一工作区和 slug 的行锁内取 max(version) + 1”的串行分配语义。
- 条件：不能把并发 new-version 描述为“请求会排队并全部成功”。客户端需把该 409 视为可重试冲突；如果正式验收要求并发请求都自动成功并获得连续版本，应另立后续并发加固批次处理，不在 B2-2 中顺手修改 workflow_locks.py 或增加迁移。

## 2. 审查范围与限制

本次只审查模板新版本的并发分配、事务回滚和冲突映射，没有修改任何业务代码、workflow_locks.py、模型或迁移，没有执行 Alembic，没有连接工作室数据库，没有读取 .env 或应用配置中的官方数据库连接，没有执行 Git commit、reset、clean、stash 或 checkout，也没有进入 B2-2。

本次唯一新增文件为本报告。实测脚本放在 /tmp，不属于仓库。

未执行仓库 pytest。原因是 apps/api/tests/conftest.py 的 workflow_pg 夹具会导入 get_settings() 并读取 database_url 做隔离断言，这与本次“不读取配置中的官方数据库连接”的严格限制冲突。下文所有并发与回滚结论均来自本次独立容器实测；没有把既有实施报告里的“30 passed”当作本次实测结果。

## 3. Service 实现、版本计算与事务边界

### 3.1 新版本复制路径

apps/api/app/services/workflow_definitions.py:504-539 的 create_workflow_definition_version 在一个 _write(workflow_write) 内完成：

1. lock_workflow_definition(session, workspace_id, definition_id) 锁定传入的源版本行（第 510 行）。
2. 读取源版本步骤（第 511 行）。
3. 用 _next_version(session, workspace_id, source.slug) 计算新版本号（第 515 行）。
4. 插入新的 workflow_definitions 行，写入新的主键、相同 slug、计算出的版本号、复制的标题和说明、状态 draft（第 512-520 行）。
5. 第一次 _flush（第 521 行）。
6. 将源步骤复制为新的 workflow_steps 行，全部使用新定义主键和新步骤主键（第 522-535 行）。
7. 第二次 _flush 后 refresh，返回新定义和步骤（第 535-537 行）。

源定义和源步骤没有被原地更新。即使源版本是 published 或 archived，该方法只读取并插入新行。

### 3.2 max(version) + 1 的计算方式

apps/api/app/services/workflow_definitions.py:198-205：

    def _next_version(session: Session, workspace_id: UUID, slug: str) -> int:
        current = session.scalar(
            select(func.max(WorkflowDefinition.version)).where(
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.slug == slug,
            )
        )
        return 1 if current is None else int(current) + 1

查询范围是同一 (workspace_id, slug) 下所有 workflow_definitions，不按状态过滤。该 SELECT max(...) 本身没有 FOR UPDATE。

### 3.3 行锁范围

apps/api/app/services/workflow_locks.py:383-395 的 _lock_definition_row 只按 (id, workspace_id) 锁定一条定义：

    select(WorkflowDefinition).where(
        WorkflowDefinition.id == definition_id,
        WorkflowDefinition.workspace_id == workspace_id,
    )

_locked 在第 427-428 行加上 with_for_update() 和 populate_existing=True。

因此 new-version 的行锁范围是**源定义这一行**，不是同一 slug 的所有版本行，也不是 slug 级的公共锚点。两个请求分别对 v1、v2 调用 new-version 时，会分别锁住不同的定义行并同时进入 _next_version。

workflow_locks.py:328-334 的 _prepare_single 还规定了一个事务只能持有一个 workflow_definition ID，不能在同一事务中再锁同 slug 的另一条定义。因此当前锁助手本身也不支持“逐个锁住该 slug 的全部定义行”。

作为对照，同一源行上的锁是有效的：两个请求都锁定同一条源定义时，后进入者会在 SELECT ... FOR UPDATE 上等待；前者提交后，后者的下一条 SELECT max(version) 会看到新提交的版本并继续分配。

### 3.4 事务边界与提交

- workflow_write（workflow_locks.py:121-145）在根事务上设置 lock_timeout = '2s'，不提交事务；任何异常退出时调用 _rollback 回滚根事务（第 142-155 行）。
- Service 不调用 session.commit()，也不打开 SAVEPOINT。
- 请求成功时由 get_db 提交，异常时由 get_db 回滚（apps/api/app/db/session.py:25-34）。
- 已知唯一约束冲突在 _flush 内由 SQLAlchemy IntegrityError 转成领域异常（workflow_definitions.py:144-152,167-171）；异常离开 workflow_write 时根事务回滚。
- create_workflow_definition 对已有 slug 会先查询最新版本并锁定最新行（workflow_definitions.py:282-292），但 new-version 锁的是传入的源版本，不是该 slug 的最新版本。这是两个路径锁范围不对称的根源。

## 4. 数据库唯一约束及覆盖范围

### 4.1 定义与约束

apps/api/app/models/workflow_definition.py:32-37 与迁移 apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:32-38 均声明：

    UNIQUE (workspace_id, slug, version)
    -- uq_workflow_definitions_workspace_slug_version

覆盖范围是整个工作区内同一 slug 的全部版本，不区分 draft、published、archived。同一工作区、同一 slug、同一版本号最多存在一行。

其他相关约束：

| 约束/索引 | 覆盖范围 | 与本次问题的关系 |
| --- | --- | --- |
| ck_workflow_definitions_version | version >= 1 | 保证版本号下界，不负责并发分配 |
| uq_workflow_definitions_workspace_slug_version | UNIQUE (workspace_id, slug, version) | 并发重复版本号的最后防线 |
| uq_workflow_definitions_one_published | UNIQUE (workspace_id, slug) WHERE status = 'published' | 只限制同一 slug 最多一个已发布版本，不复用为版本分配锁 |
| uq_workflow_definitions_id_workspace | UNIQUE (id, workspace_id) | 为步骤、实例的复合外键提供目标 |
| fk_workflow_steps_definition_workspace | 步骤必须属于同工作区的定义 | 防止跨定义或跨工作区步骤关联 |
| uq_workflow_steps_definition_position / uq_workflow_steps_definition_key | 按单个定义版本限定 position、step_key | 只约束同一版本内步骤，不约束跨版本分配 |

### 4.2 独立数据库中的实际约束

在隔离 PostgreSQL 16.16 中由 Base.metadata.create_all 建表后，读取系统目录确认实际存在：

- uq_workflow_definitions_workspace_slug_version：UNIQUE (workspace_id, slug, version)。
- uq_workflow_definitions_one_published：CREATE UNIQUE INDEX ... ON workflow_definitions (workspace_id, slug) WHERE (status = 'published'::text)。
- ck_workflow_definitions_version：CHECK ((version >= 1))。
- uq_workflow_definitions_id_workspace：UNIQUE (id, workspace_id)。

本次没有执行迁移，不能声称实际运行了 9c4e7b2a1d60；但迁移文本、ORM 模型与隔离库实际系统目录中的上述约束名和定义一致。

## 5. 隔离 PostgreSQL 16.16 并发实测

### 5.1 环境与隔离措施

- Docker Client/Server：29.10.2。
- 镜像：postgres:16.16-alpine3.25，镜像 ID sha256:32d89e53fae4fdd5b1dfc4d5b3bab30ddc63bc11828467ac89f80e4fcb9ae585。
- 容器名：b21-version-audit-49657，临时高位端口 49657，数据库 audit6d3b_49096e66294cb31e，用户 audit_b21，仅绑定 127.0.0.1。
- 实库版本：PostgreSQL 16.16 on aarch64-unknown-linux-musl；隔离级别 read committed。
- 容器没有数据卷：docker inspect 的 .Mounts 为空，数据目录使用 tmpfs，HostConfig.Tmpfs["/var/lib/postgresql/data"] = "rw"。
- 表结构由 sqlalchemy.Base.metadata.create_all 创建；**未执行 Alembic**。
- 测试脚本只导入模型和 Service，不导入 app.core.config、app.db.session、app.main 或 get_settings()；连接串直接指向临时容器的 127.0.0.1 高位端口，没有读取或使用工作室数据库配置。
- 每个 Session 使用 NullPool 和独立连接，实测得到不同的 PostgreSQL backend PID。
- 测试结束后容器已删除，未留下审计容器或数据卷。

### 5.2 竞争复现：不同源版本行

准备数据：同一工作区、同一 slug audit-version-flow 下已有 v1、v2，各含 2 个步骤。v1 源 ID 为 1315cb5b-a384-4300-8fdc-f15c956bd4fc，v2 源 ID 为 d9941e92-71e2-47c1-8079-b61289bb97ad。

编排过程：

1. Session A（PID 72）对 v1 调用 create_workflow_definition_version。它锁住 v1，读取 max(version) = 2，插入并 flush 出 v3（新 ID 0dd193e2-6135-4bd2-88ca-52aafc136234）和 2 个新步骤，但尚未提交。
2. 独立的监控 Session 在 A 提交前查询该 slug，只看到 2 条定义、最大版本 2；按 A 的新 ID 查询为 0 行，说明 A 的 v3 未提交、对其他 Session 不可见。
3. Session B（PID 74）对 v2 调用同一 Service。它锁住的是 v2，不是 v1；监控连接在同一时点看到可见最大版本仍为 2，按 Service 代码 B 也会计算出 v3。
4. 监控连接在 pg_stat_activity 中观察到 B 处于 state = active、wait_event_type = Lock、wait_event = transactionid，等待语句是 INSERT INTO workflow_definitions ... RETURNING ...，证明两个请求确实在写入同一版本号并发生唯一约束竞争，而不是因为脚本调度或同一连接造成的假并发。
5. 主线程提交 Session A，释放唯一索引上的事务等待。Session B 随即在版本唯一约束上收到 PostgreSQL UniqueViolation：
   - SQLSTATE：23505
   - 约束名：uq_workflow_definitions_workspace_slug_version
   - Service 结果：WorkflowDefinitionVersionConflictError
6. B 的异常退出触发 workflow_write 回滚根事务。实测回滚后：
   - session.in_transaction() 为 false
   - Session 中待写入对象数 pending_new 为 0
   - 数据库最终版本序列为 [1, 2, 3]
   - 定义总数 3，步骤总数 6，孤儿步骤数 0
   - v1、v2 的定义和步骤与并发前快照逐字段一致
   - v3 的定义 ID、版本号、状态 draft 与 Session A 创建结果一致
   - v3 的 2 个步骤字段与 v1 对应步骤一致，且所有步骤 ID 均为新 ID
   - 数据库中不存在 B 尝试插入的额外定义或步骤

因此，**两个真实独立 Session 已复现同一版本号竞争**：A 成功并保留完整 v3；B 在写入 v3 时被唯一约束拒绝并完整回滚。

### 5.3 对照验证：同一源版本行

随后让 Session C 和 Session D 都对同一个 v2 调用 new-version：

- C（PID 78）先锁住 v2，创建尚未提交的 v4。
- D（PID 79）在 SELECT ... FOR UPDATE 锁 v2 时被阻塞；pg_stat_activity 显示其等待在 SELECT workflow_definitions ... FOR UPDATE，不是唯一索引插入。
- C 提交后，D 获得 v2 行锁，其下一条 SELECT max(version) 看到已提交的 v4，于是分配 v5 并提交成功。
- 最终版本序列为 [1, 2, 3, 4, 5]，两个请求均成功且各含 2 个步骤。

该对照证明当前锁范围的实际边界：**同源行的请求会串行；不同源行的请求不会按 slug 串行。**

## 6. 失败事务回滚与数据完整性

### 6.1 回滚验证

本次竞争失败路径的回滚由两层机制共同保证：

- Service 层：定义插入时的 IntegrityError 在 _flush 中映射为 WorkflowDefinitionVersionConflictError，异常离开 workflow_write 时执行根事务 rollback（workflow_definitions.py:155-171，workflow_locks.py:139-155）。
- 请求层（源码核对）：即使领域异常继续向外传播，get_db 的异常分支也会再次 rollback（app/db/session.py:25-32）。

实测结果已确认 B 事务不再活动、没有待提交对象，数据库只保留 A 的完整 v3，没有 B 的新定义或新步骤残留。

### 6.2 数据损坏、版本覆盖和孤儿数据判断

结论：**当前实现没有发现数据损坏、版本覆盖或孤儿数据风险。**

原因：

- workflow_definitions 只追加新行，new-version 不更新源行；实测 v1、v2 整行和步骤均保持不变。
- 唯一约束 (workspace_id, slug, version) 是数据库级最后防线，任何状态下的重复版本都不能持久化。
- 新定义和所有新步骤位于同一 workflow_write 根事务中；任何中途失败都会整体回滚。
- 版本冲突发生在定义行的第一次 _flush，此时步骤尚未插入；即使其他失败发生在步骤阶段，同一事务回滚也会同时撤销定义和步骤。
- workflow_steps 通过 (workflow_definition_id, workspace_id) 复合外键绑定定义，实测孤儿步骤数为 0。
- 失败请求只会收到冲突，不会把其他事务已经创建的版本改成更新、删除或覆盖。

实际影响是并发可用性和客户端重试语义，而不是数据完整性。

## 7. 当前 409 行为与正式 6D-3B 设计的一致性

### 7.1 409 映射链条

- Service 识别唯一约束 uq_workflow_definitions_workspace_slug_version，抛出 WorkflowDefinitionVersionConflictError（workflow_definitions.py:31,144-147）。
- 路由 create_workflow_definition_version_route 捕获该异常并调用 _version_conflict()（apps/api/app/api/v1/workflow_definitions.py:352-357）。
- _version_conflict() 返回 HTTP 409，错误码 workflow_definition_version_conflict（同文件第 120-127 行）。

本次数据库实测验证到了 Service 层的 WorkflowDefinitionVersionConflictError 和底层 SQLSTATE 23505；409 响应映射由上述路由源码确认，没有额外启动可能读取应用配置的 ASGI 应用做 HTTP 测试。

### 7.2 是否可接受

**当前返回 409 的行为本身可接受，且比静默覆盖安全。**

- 6D-3B 实施计划第 1 节将“唯一约束冲突”归为 409（docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md:54），当前错误码与这一错误分类一致。
- 旧版本和成功版本没有被覆盖，失败方需要重试；在单用户本地工作室且并发新版本不是主流程的前提下，不构成数据完整性缺陷。
- 但实施计划第 8 节要求“新版本在同一工作区和 slug 的行锁内取 max(version) + 1”（同文件第 289 行）。当前实现只锁源版本行，在源版本不同的场景没有达到按 slug 串行分配；因此 409 只能视为**唯一约束的兜底处理**，不能据此声称并发新版本会排队并全部成功。
- 正式架构没有把模板并发 new-version 全部成功列为硬性验收项，因此维持 **P2、有条件通过**；若把第 8 节的“锁内分配”理解为必须让并发请求都成功并得到连续版本，则该项需要后续修正。

## 8. 是否需要后续增加按 slug 串行分配机制

### 8.1 是否需要立即修改

**不需要在 B2-1 收尾或 B2-2 中立即修改业务代码或 workflow_locks.py。**

理由：

- 数据完整性已由唯一约束和事务回滚保证，现有行为不会损坏数据。
- 当前已验收的 workflow_locks.py 明确规定一个事务只能持有一个 workflow_definition ID（workflow_locks.py:328-334），直接在本批增加多定义行锁会改变已验收锁模块的边界。
- 6D-3B 计划第 5 节明确“不使用咨询锁，也不使用 Redis”（docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md:203）；当前阶段也没有新增表或迁移的授权。
- 在 B2-2 中顺手修改会扩大范围，且可能引入新的锁顺序风险。

### 8.2 建议在哪个后续阶段处理

建议在 B2-2 功能开发完成之后，另设一个独立的“模板版本并发加固/并发语义确认”批次，或至少在引入多客户端并发、自动创建模板或明确要求两个并发请求都成功之前处理。

该后续阶段应先做一个架构选择：

1. **接受 409 + 重试语义。** 保留当前唯一约束兜底，在接口文档和客户端规范中把 workflow_definition_version_conflict 定义为可重试冲突，并补充两个真实 Session 的并发回归测试。这种方式改动最小，不触碰 workflow_locks.py 或数据库结构。
2. **实现真正的按 slug 串行分配。** 需要满足以下条件后才能实施：
   - 同一工作区、同一 slug 的所有 new-version 在计算 max(version) + 1 前取得同一把稳定锁；
   - 新建 slug 时也要覆盖“当前没有定义行可锁”的情况；
   - 保持当前锁等级顺序，不引入与项目、选题、实例锁相反的获取顺序；
   - 如果使用独立 slug 锚点表，必须另行批准迁移；如果使用咨询锁，必须修改计划中“不使用咨询锁”的既有决策；如果扩展定义行锁，需要重新定义 workflow_locks.py 的单定义约束和多行排序规则。

在没有完成上述架构选择前，不建议把当前 P2 描述为“已串行”，也不建议让调用方依赖“两个并发请求都会成功”。

## 9. 现有测试覆盖缺口

源码核对确认：

- apps/api/tests/test_workflow_definitions.py:104-163 覆盖顺序创建新版本、保留旧版本和已发布冻结。
- apps/api/tests/test_workflow_definitions.py:295-328 覆盖顺序发布冲突。
- apps/api/tests/test_b2_scope.py 只做静态边界检查。
- 没有看到使用两个真实数据库 Session 并发调用 new-version、验证唯一约束 23505、失败事务回滚和成功版本完整性的仓库测试。

这不改变本次隔离环境中的实测结果，但意味着仓库现有测试不能防止该 P2 在未来被误判为已经解决。后续并发加固批次应决定测试断言是“一个成功、一个 409 且完整回滚”，还是新的按 slug 串行实现下的“均成功且版本连续”。

## 10. 审查后 Git 与受保护文件确认

- 本次未修改任何业务代码、模型、迁移、workflow_locks.py 或既有审查报告。
- workflow_locks.py SHA-256 保持为 a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550，与 B1 审查记录的哈希一致。
- 本次唯一新增仓库文件为 docs/architecture/6D-3B-B2-1_CODEX_VERSION_CONCURRENCY_AUDIT.md。
- 隔离容器 b21-version-audit-49657 已删除；审计过程中创建的临时卷和容器均未保留。
- 未进入 B2-2。

