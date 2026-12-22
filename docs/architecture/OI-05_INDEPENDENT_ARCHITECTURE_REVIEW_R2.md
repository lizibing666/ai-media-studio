# OI-05 第二轮设计独立架构复核报告

审查日期：2026-12-21。审查角色：独立架构审查。

审查对象：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md` 第二轮稿。

审查基线：`bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。

审查限制：本轮没有修改业务代码、测试、模型、迁移或既有文档；没有执行 Alembic，没有修改数据库，没有连接工作室数据库；没有执行 Git add、commit、push、reset、clean、stash、checkout；没有删除或移动文件。只新增本报告。由于本轮只有设计文档而没有实现和迁移，没有启动数据库夹具或运行测试；结论来自审查包、工作区和基线代码的静态核对。

## 1. 总体结论

**总体结论：有条件通过。**

第二轮设计解决或实质解决了第一轮 15 项问题中的 13 项；仍有 **P1-02、P2-04 两项部分解决**，并新增 1 项 P1、8 项 P2 和 3 项 P3。未发现 P0。

方案主体已经成立：租约、不可续截止时间、数据库时钟、随机凭证哈希、条件更新、专用咨询锁连接、服务内提交、审计表 DDL 和归档清理方向均正确。但当前稿仍不能作为 OI-05-A 的实现依据：

1. 清理路径仍会通过未改造的 `lock_instance_chain` 再次调用普通归档拒绝函数，P1-02 尚未真正关闭。
2. 迁移测试清单漏掉两个现有测试对工作室库版本 `e6b14c9f2a73` 的直接断言；降级测试要求“存在活动租约行时拒绝降级”，但 `downgrade()` 本身没有写入该守卫。
3. 租约状态 CHECK 约束没有真正约束人工 `running` 行的 generation，且取消/恢复两条终态路径的精确更新和审计测试仍未落实。

**OI-05-A 批准建议：当前不批准该设计进入 OI-05-A 迁移批次。** 至少必须先关闭 R2-P1-01、R2-P2-01、R2-P2-02、R2-P2-03，并补齐取消/恢复终态更新和测试合同后再复审。复审通过后，也只应单独批准 OI-05-A 的迁移与模型，不能合并批准 B–G。

## 2. 审查材料与工作区核对

### 2.1 审查包

- 给定 ZIP SHA-256 与实际值均为 `2201716e734b237804683a2f7e25bfc845666e2cfd2131de74d6e28a7883e780`，一致。
- `unzip -t` 通过，压缩数据无损坏。
- ZIP 共 29 个成员，除 `MANIFEST.txt` 外的 28 个文件与清单逐成员计算 SHA-256，**28/28 一致**；没有清单缺失成员，没有额外未列成员。
- 28 个成员与当前工作区逐字节一致。
- 22 个 `apps/` 成员同时与基线 `bc53f98` 的 Git 内容一致，说明包内代码、测试、模型、迁移和前端 API 没有被本轮文档改动。

### 2.2 版本与文档状态

- 当前 HEAD 为 `bc53f9869a5a38e16de8db738f0a011c4a791a0b`，分支 `main`。
- 工作区改动与 `MANIFEST.txt` 声明一致：修改 `docs/DEVELOPMENT_PLAN.md`、`docs/architecture/6D-3_OPEN_ITEMS.md`；未跟踪 `OI-05_REVIEW_PROMPT.md`、`OI-05_REVIEW_PROMPT_R2.md`、`OI-05_INDEPENDENT_ARCHITECTURE_REVIEW.md`、`OI-05_DESIGN_REVIEW_R1_FIXES.md`、`OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md`。
- 第一轮 ZIP 中的设计稿 SHA-256 实测为 `37a6bb8e8f4fb260625738ab5ff615357719be1b98278069ba63994822c0506b`，与给定第一轮值一致。
- 第二轮设计稿 SHA-256 为 `59a9e0483ec3f530a858a697c6cc96b1d61b80895f876c6f58c0ccf132bdd11a`。
- 第一轮审查报告 `OI-05_INDEPENDENT_ARCHITECTURE_REVIEW.md` 的当前 SHA-256 为 `1dbcac802c084f347195cd195ee37b0dffeb0f5cb254716480c24edbb04e4079`，与第二轮清单和工作区一致。文件创建和最后修改时间均为 17:26，早于本轮整改文档的 17:41–17:42，之后未被改动；整改表第 5 行也明确写明原报告未修改。结论为 **已原样保留**。由于该文件未纳入 Git，且第一轮 ZIP 未包含审查报告本身，没有第二份独立的上轮快照可做字节比对；上述判断依据工作区元数据、第二轮清单和工作区一致性和整改表声明。
- `docs/DEVELOPMENT_PLAN.md:109`、`docs/architecture/6D-3_OPEN_ITEMS.md:19` 和第二轮设计稿 `:3-7` 均明确“未实现、未迁移、OI-05 仍为部分解决、OI-05-A 尚未批准”，没有把自动功能写成已完成。

## 3. 第一轮 15 个问题逐项复核

| 编号 | 原问题 | 结论 | 第二轮依据 | 基线代码核对 | 遗留问题 |
| --- | --- | --- | --- | --- | --- |
| P1-01 | 成功、失败遗漏 `deadline_at`，截止时间可绕过 | **已解决** | 第 5.2–5.4 节 `:310-339`；第 7.3 节 `:481-513`；第 8.3 节 `:603-627`；测试 13.2 第 7–8 项 `:853-854` | 基线成功/失败只按 `status='running'` 更新（`workflow_step_runs.py:463-559`），原本没有租约或截止时间。设计现在对心跳、成功、失败统一要求 `lease_expires_at > clock_timestamp()` 且 `deadline_at > clock_timestamp()`；`lease_required` 只从持久化行读取；续租使用 `LEAST(..., deadline_at)`；回收使用 `<=`，执行方使用 `>`，边界互补。 | 无。时间参数的 SQL 类型问题单列为 R2-P2-07，不推翻本项语义修复。 |
| P1-02 | 归档项目/选题下回收复用 `_lock_execution` 会被拒绝 | **部分解决** | 第 1.5 节 `:72-79`；第 9.2 节 `:644-654`；第 10.3–10.4 节 `:721-737`；测试 13.2 第 12–13 项 `:858-859` | 基线 `lock_project`/`lock_content_idea` 确实是先 `FOR UPDATE` 再拒绝归档（`workflow_locks.py:158-188`）。设计明确归档语义、现有业务继续拒绝、人工模式归档行不自动回收，并设计了单候选隔离；但基线 `_lock_execution` 在 `:293-300` 还会调用 `lock_instance_chain`，而 `lock_instance_chain` 在 `workflow_locks.py:273-274` 内部再次调用普通 `lock_project` 和 `lock_content_idea`。设计只替换 `_lock_execution` “前两步”，并未说明如何绕过链函数内部的第二次拒绝。 | **R2-P1-01**：清理路径仍会触发归档拒绝，P1-02 尚未真正关闭。 |
| P1-03 | `lease_required` 赋值与开关切换未定义 | **已解决** | 第 6.4 节 `:411-418`；第 7.1 节 `:422-450`；第 8.3 节 `:615-627`；测试 13.2 第 16–17 项 `:862-863` | 基线步骤允许 `manual/agent/system`（`workflow_step.py:57,76`），一旦有实例便不能替换步骤（`workflow_definitions.py:208-217,391-428`），旧控制台不携带凭证（`apps/web/src/api/workflows.ts:97-126`）。设计规定只在插入 attempt 时赋值，默认关闭；关闭时全部人工，开启时仅 `agent/system` 为 true，切回时已有 true 行保持 true 且回收器必须继续处理；启用门槛要求先验收带凭证控制台。旧控制台在开启后会失败并被安全回收，不会静默使回收失效或绕过 fencing。 | 独立的“租约开关与回收器开关可能配置解耦”风险列为 R2-P2-05，不改变本项的赋值/不可变结论。 |
| P1-04 | 会话级咨询锁可能随连接池永久滞留 | **已解决** | 第 11 节 `:760,767-768`；第 12.2 节 `:785-811`；测试 13.3 第 27 项、13.4 第 29–30 项 `:876,881-882` | 基线 `session.py:11-15,25-34` 使用默认 `QueuePool`，`Session.close()` 只还池不结束会话。设计改为独立检出专用连接，轮末显式 `pg_advisory_unlock`，解锁失败调用 `invalidate()` 丢弃连接，并说明异常、断线、强杀、多实例和应用关闭行为；专用连接不会把持锁连接交回业务池。 | 无池泄漏。SQLAlchemy 事务结束方式和“未取得锁时不得解锁/废弃连接”的细节列为 R2-P2-08。 |
| P1-05 | `start` 依赖响应后提交却返回一次性凭证 | **已解决** | 第 8.1–8.2 节 `:559-601`；第 11 节 `:763-764`；测试 13.2 第 14–15 项 `:860-861` | 基线 `get_db` 在响应后提交（`session.py:25-34`），`start_step_run` 本身不提交（`workflow_step_runs.py:435-460`）。设计将 start 改为服务内提交、`_reload_after_commit` 成功后才把局部明文 token 放入响应；提交失败、结果不确定、重载失败和响应丢失的数据库状态及客户端处理均已列出；恢复发凭证沿用提交后重载顺序，同键重放返回 `lease: null`。 | 无。成功/失败的延迟提交是已明确记录的非目标，不影响一次性凭证发放。 |
| P1-06 | 审计表缺少可直接实施的 DDL 合同 | **已解决** | 第 4.4 节 `:236-300`；测试 13.2 第 20 项 `:866`；第 14 节 `:896,905,912` | 现有 `workflow_step_runs` 具备 `uq_workflow_step_runs_id_workspace`（`models/workflow_step_run.py:66`；迁移 `9c...:140`），可以作为复合外键目标。设计补齐列类型、默认 UUID、generation 和 token 正则 CHECK、event/actor 及配对 CHECK、`detail` 对象与 2048 字节限制、workspace 与 run 双外键/`RESTRICT`、唯一约束、时间线索引、同事务写入、服务层只追加、保留和降级删除审计表。 | DDL 主体完整；审计事件 generation 允许 0 的次要收紧问题列为 R2-P3-01。 |
| P2-01 | 回收写入时间与实例汇总未明确使用数据库时钟 | **已解决** | 第 5.1 节 `:304-308`；第 6.3 节 `:398-409`；第 10.2 节 `:685-702`；测试 13.2 第 18 项 `:864` | 基线已有 `_finish_at_expr`、`_duration_ms_expr`（`workflow_step_runs.py:886-905`），但 `_aggregate` 接受应用时间（`:344-383,480,490,534,557,1084`）。设计在回收 UPDATE 中直接使用数据库时间和 `GREATEST(clock_timestamp(), started_at)`，并定义 `_aggregate_at_db_clock`；保留现有成功/失败/恢复应用时钟行为并如实记为已知缺口。 | 无。 |
| P2-02 | `deadline_at` 来源和人工模式凭证语义未定义 | **已解决** | 第 4.2–4.3 节 `:179-234`；第 5.7 节 `:352-371`；第 6.4 节 `:411-418`；第 7.2 节 `:452-477`；第 8.1 节 `:561-569` | 基线没有租约或截止时间。设计规定服务端配置 `WORKFLOW_EXECUTION_LIMIT_SECONDS`，范围 60–86400，不接受客户端输入；租约 running 行强制非空；start/恢复发放凭证时同一条更新写入 deadline；人工模式不发放 token、不设租约/截止时间，响应 `lease: null`，心跳返回 422。 | 无。具体 SQL 的秒数到 interval 转换列为 R2-P2-07。 |
| P2-03 | 迟到结果的 409/422 相互矛盾且不兼容前置检查 | **已解决** | 第 7.5 节 `:521-547`；第 8.3 节 `:603-627`；第 11 节 `:745-770` | 基线成功/失败先检查实例关闭，再在 UPDATE 前检查 `run.status != 'running'` 并映射 422（`workflow_step_runs.py:475-479,529-533`；路由 `api/v1/workflow_step_runs.py:166-237`）。设计按“请求体→资源不存在→归档→实例关闭→行终态→人工行→缺凭证→凭证错→截止→租约过期”给出单一顺序；终态行统一 422 `workflow_step_run_transition`，运行中缺凭证 422 `lease_required`，凭证错/超时 409。回收先提交则迟到成功/失败走终态 422；回收前过期则 409。 | 无阻断问题。实现时“实例已关闭”应继续使用现有 `{succeeded,cancelled}` 对执行路径的含义，确保回收后的 `failed` 实例由第 7 步返回 transition，而不是第 6 步，现有顺序可兼容。 |
| P2-04 | 回滚前置条件和迁移测试清单不足 | **部分解决** | 第 1.7 节 `:85-93`；第 13.2 节 `:865`；第 14 节 `:888-913` | 三个现有测试实际断言已核对：`test_b2_scope.py:12-16,45-47` 精确断言迁移文件名集合；`test_content_workflow_schema.py:37-38,935-939` 直接把工作室库 `alembic_version` 断言为 `e6b14c9f2a73`；`test_asset_status_migration.py:89-90` 也直接把工作室库版本断言为 `e6b14c9f2a73`。设计已补回滚顺序、active 集合、兼容合同和新增 OI-05 迁移测试，但仍称后两份测试“不修改”、升级后“人工确认”，无法解除代码断言失败；`test_b2_scope.py` 也只是在“改集合或移出常规回归”之间未定；且测试要求活动租约行使降级被拒，`downgrade()` 却没有检查步骤。 | **R2-P2-01、R2-P2-02**。 |
| P2-05 | 90/30 参数与允许丢失两次及校验公式不一致 | **已解决** | 第 3 节 `:141`；第 5.7 节 `:352-371`；测试 13.1 `:840` | 基线没有同名配置，无可冲突实现。设计统一为 120/30/15/10，公式 `(2+1)×30+15+10=115≤120`，并规定 `execution_limit >= lease_ttl`；校验不满足则拒绝启动回收器；单元测试明确拒绝 90/30。 | 无。启动配置失败的运行后果另列 R2-P2-05。 |
| P2-06 | lifespan 回收器缺少会话工厂注入和测试关闭开关 | **已解决** | 第 12.3 节 `:813-818`；测试 13.4 第 33 项 `:885` | 基线 lifespan 只处理提示词根（`main.py:12-22`），`get_engine()` 使用全局配置（`session.py:18-22`），`TestClient` 会进入 lifespan 且只覆盖 `get_db`（`conftest.py:142-162`）。设计通过应用工厂注入会话工厂、引擎、开关和参数；`WORKFLOW_REAPER_ENABLED` 默认关闭；测试默认不启动；增加不连接工作室库的探针。 | 后台循环没有请求上下文，`workspace_id` 如何注入未写明，列为 R2-P2-06。 |
| P3-01 | `rejected_stale` 没有写入路径和提交规则 | **已解决** | 第 4.4 节 `:238,255`；第 7.7 节 `:553-555` | 当前代码没有租约审计写入。设计从事件枚举删除 `rejected_stale`，明确被拒绝请求只写结构化日志，记录 `run_id/workspace_id/generation/原因码`，不记录凭证或哈希；不再制造事务回滚与独立审计事务冲突。 | 无。 |
| P3-02 | 回收查询、部分索引和人工 deadline 口径不一致 | **已解决** | 第 4.2–4.3 节 `:208-232`；第 10.1 节 `:658-673` | 当前没有这些索引或查询。设计将 deadline 限定为租约模式，两个部分索引和候选查询均包含 `status='running' AND lease_required`；删除人工 deadline；排序统一为 `LEAST(lease_expires_at, deadline_at), id`，并以 `id` 做稳定并列键。 | 无。 |
| P3-03 | `reaper_last_run_at` 存储、宽限和数据源未定义 | **已解决** | 第 12.5 节 `:827-834` | 基线健康检查只返回 `status` 和 `service`（`api/v1/health.py:8-15`）。设计定义进程内状态字段、3 个周期启动宽限、超过 3 个周期告警、独立只读接口且不修改现有健康检查，并说明事件循环阻塞由请求超时发现。 | 无。 |

## 4. 新发现问题

### P0

无。

### P1

#### R2-P1-01：清理锁设计仍会通过 `lock_instance_chain` 再次拒绝归档行

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:644-654`；`apps/api/app/services/workflow_step_runs.py:276-320`；`apps/api/app/services/workflow_locks.py:250-283`。
- **证据**：设计说新增两个只供清理的函数，`_lock_execution_for_cleanup` “只是前两步改用清理函数”，并且不修改现有 `lock_instance_chain`。但基线 `_lock_execution` 在取得项目、选题、模板后，`workflow_step_runs.py:300` 调用 `lock_instance_chain`；该函数在 `workflow_locks.py:273-274` 内部再次调用普通 `lock_project` 和 `lock_content_idea`，归档时仍抛出 `WorkflowProjectArchivedError` / `WorkflowIdeaArchivedError`。按现有文字实现，归档行依然在第 300 行被第二次拒绝。
- **影响**：P1-02 的核心目标没有实现。归档项目或选题下已过期的租约仍无法自动回收；每轮都会失败并继续占据最老候选位置。该缺陷直接阻断 OI-05-L 和 OI-05-D，也使 7.6、10.3 和故障矩阵中“归档行可回收”的承诺不成立。
- **修改建议**：在 9.2 节明确提供完整的清理链方案。最小方案是在 `workflow_locks.py` 增加不修改旧函数行为的 `lock_instance_chain_for_cleanup`，内部复用清理项目/选题函数，再调用 `lock_workflow_instance`；或者在 `_lock_execution_for_cleanup` 已持有项目、选题和模板锁后直接调用 `lock_workflow_instance`，验证实例的外键关系，禁止保留对普通 `lock_instance_chain` 的调用。为清理路径增加源码级或行为级测试，证明归档项目、归档选题和混合批次都不会触达普通归档拒绝函数。

### P2

#### R2-P2-01：迁移测试清单与两个现有测试的版本断言不一致

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:89-93,901-905`；`apps/api/tests/test_b2_scope.py:12-16,45-47`；`apps/api/tests/test_content_workflow_schema.py:37-38,935-939`；`apps/api/tests/test_asset_status_migration.py:23,89-90`。
- **证据**：`test_b2_scope.py` 的 `_MIGRATIONS` 集合精确等于三个旧迁移，新增 OI-05 迁移会立即失败；设计对此只给了“改集合或移出常规回归”两个未定选项。更重要的是，`test_content_workflow_schema.py:939` 和 `test_asset_status_migration.py:90` 都直接执行 `assert version_num == "e6b14c9f2a73"`。设计 14 节却说前者“不修改，升级后人工确认”，后者“与本次迁移无关，不修改”。人工确认无法满足测试断言；工作室库一旦升级到 9c 或 OI-05 修订，两条测试都会失败。
- **影响**：OI-05-A 的验收标准写明“现有全部测试不回归”，但按当前清单无法达成：新增迁移后 `test_b2_scope` 必红；应用迁移后两个历史测试必红。若为了变绿删除历史检查，又会丢失迁移边界证据。
- **修改建议**：在 14 节写成确定的测试维护合同：`test_b2_scope.py` 更新为当前批准的迁移集合，或明确移出常驻回归并保留历史快照测试，不能保留二选一。`test_content_workflow_schema.py` 与 `test_asset_status_migration.py` 的历史升级/降级测试应使用显式隔离数据库 URL；对工作室库“当前版本”的断言移入单独的环境/部署检查或改为接受明确的已批准头集合。新增 OI-05 临时库迁移测试独立验证 9c→new→9c→new。

#### R2-P2-02：降级测试要求拒绝活动租约行，但迁移降级步骤没有守卫

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:865,905-912`。
- **证据**：测试 13.2 第 19 项要求“存在 `lease_required = true` 的 `pending` 或 `running` 行时降级被拒绝”。14 节却把停回收器、回退应用和无活动租约行写成人工前置条件，随后给出的降级顺序是直接删除审计表、索引、约束和列；没有说明 Alembic `downgrade()` 要在任何 DDL 前执行 `SELECT EXISTS` 并抛错。
- **影响**：按所列 DDL 实现后，测试要求的“降级拒绝”不会发生；若运维跳过人工检查，活动租约行会被直接删掉 lease 列。测试计划和迁移合同相互矛盾，阻断 OI-05-A 验收。
- **修改建议**：在 `downgrade()` 开头定义数据库内守卫：检查 `status IN ('pending','running') AND lease_required`，存在则以明确异常中止、不得执行任何 DDL；无活动行时才删表删列。人工步骤仍需保留，用于停回收器和回退应用。增加 pending、running 拒绝、仅终态行允许、无行允许三个迁移测试，并断言拒绝后 schema 完整未变。

#### R2-P2-03：`ck_workflow_step_runs_lease_state` 没有强制人工 running 行 generation 为 0

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:189-206,217-221`；测试计划 `:866`。
- **证据**：约束第二支是“四个租约列为空，且 `(status = 'running' OR lease_generation = 0 OR lease_required)`”。当 `status='running'` 时，第三个 OR 已直接为真，因此 `lease_required=false`、四列为空但 `lease_generation` 任意大于 0 的 running 行也能通过。可第 221 行明确写“人工模式的 `running` 行要求 `lease_generation = 0`”。同理，`lease_required=true` 的 pending 行只要四列为空，`lease_generation > 0` 也可通过。
- **影响**：数据库没有兑现文字声称的 generation 不变量。错误写入或未来路径可能留下“人工运行但已发过 generation”的行，后续条件更新和审计诊断会产生歧义；现有测试第 20 项没有负向覆盖该约束。
- **修改建议**：把 CHECK 拆成互斥分支：租约 running 行要求 `lease_required AND generation>=1 AND 四列完整`；人工 running 行要求 `NOT lease_required AND generation=0 AND 四列为空`；pending/终态行也分别约束 generation 与 lease 列。补充人工 running + generation=1、pending leased + generation=1、终态残留任一租约列、运行租约缺任一列等负向测试。

#### R2-P2-04：取消和恢复两条终态路径没有给出精确清列、审计和测试合同

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:181,291-300,506-513,675-702,845-866,917-920`；`apps/api/app/services/workflow_step_runs.py:960-1008,1011-1087`。
- **证据**：4.2 节要求所有终态路径在同一条 UPDATE 清空四列，约束能阻止残留；7.3 节给出成功/失败 UPDATE，10.2 节给出回收 UPDATE。但取消（`_cancel_locked` 当前批量更新活动行 `:973-987`）和人工恢复（`_recover_locked` 当前更新旧行 `:1052-1068`、插入新行 `:1071-1084`）没有对应 SQL/步骤，13.2 与 OI-05-B 测试清单也没有要求断言这两条路径清空租约列并写入 `released`。
- **影响**：清列遗漏会被 CHECK 在运行时挡住，但缺审计不会被数据库发现；实现者可能只改成功、失败和回收，导致取消/恢复缺少 `released` 事件。恢复同时要发放新行凭证并写 `issued`，是 B 批高风险事务路径，缺少精确合同会增加实现分叉。
- **修改建议**：在 7 节补充 `_cancel_locked` 对活动租约行的更新（清四列；仅对 `lease_generation >= 1` 且存在凭证的行写 `released`，未 start 的 pending 行不写事件）以及 `_recover_locked` 对旧行更新+新行 INSERT 的完整字段和审计事件。把成功、失败、取消、恢复、回收五条路径列入同一组测试，逐条断言四列为空、generation/required 保留、审计事件准确。

#### R2-P2-05：租约模式开启与回收器可用性之间没有代码级门禁

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:369-371,443,813-818,923-925`。
- **证据**：设计允许参数校验失败时 API 继续启动，只把回收器状态记为 `config_invalid`；`WORKFLOW_LEASE_MODE_ENABLED` 与 `WORKFLOW_REAPER_ENABLED` 又是两个独立开关。虽然启用门槛和文字要求说“存在 true 行时回收器必须继续运行”，但没有规定 lease mode 开启时若回收器关闭或配置非法，新建 attempt 应拒绝或应用应拒绝启动。
- **影响**：一次错误重启即可让 API 继续发放租约凭证和 deadline，却没有回收循环。执行方在截止后会被安全拒绝，但行会一直停在 `running`，自动恢复目标失效，只能人工恢复或再次修正配置。这不是 fencing 绕过，但属于新的运维状态机缺口。
- **修改建议**：在第一阶段单进程边界下增加启动门禁：`WORKFLOW_LEASE_MODE_ENABLED=true` 时要求回收器启用且参数校验通过，否则拒绝应用启动或在创建任何 lease-required 行前返回 503；至少不得一边创建租约行一边永久 `config_invalid`。补“lease mode 开 + reaper 关/非法配置”的启动测试。

#### R2-P2-06：后台回收器没有 `workspace_id` 的注入或解析合同

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:660-668,813-818`；`apps/api/app/api/deps.py:26-38`；`apps/api/app/bootstrap/local_workspace.py:38-39`。
- **证据**：候选查询固定使用 `workspace_id = :workspace_id`，但回收器不是请求路径，12.3 节列出的注入项只有“会话工厂、专用连接的引擎、启用开关、轮询参数”，没有 workspace。现有 API 每请求通过 `get_local_workspace -> find_local_workspace` 获取 `slug='local'` 的工作区；后台循环没有对应步骤。
- **影响**：OI-05-D 无法仅按设计确定查询参数来源；若实现者从环境变量随意拼接，可能与实际写入行的 workspace 不一致。工作区尚未初始化时也没有“本轮空闲”的定义。
- **修改建议**：明确通过应用工厂注入 workspace 解析器或 `local_workspace_id`，每轮无锁读取；未初始化时记录状态并跳过，不创建业务连接写操作。若坚持单工作区，写出只解析 `slug='local'`；未来多工作区则改为枚举并逐工作区限流，不能偷偷扫描全部。

#### R2-P2-07：租约 SQL 把整数秒直接加到 `timestamptz`，未定义 interval 转换

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:320-333,360-367,463-474`。
- **证据**：配置表定义 `WORKFLOW_LEASE_TTL_SECONDS`、`WORKFLOW_EXECUTION_LIMIT_SECONDS` 为整数秒，但“完整语句”写的是 `clock_timestamp() + :lease_ttl`、`clock_timestamp() + :execution_limit` 和 `LEAST(:lease_ttl, :execution_limit)`。PostgreSQL 没有 `timestamptz + integer` 运算符，整数参数不能直接执行；必须绑定 `datetime.timedelta`/interval，或用 SQL `make_interval(secs => :... )`。
- **影响**：设计中的续租和 start SQL 不能按字面实现，参数绑定类型在实现时容易在 int 与 timedelta 之间分叉，导致启动或心跳 SQL 失败。
- **修改建议**：在 5.3 和 7.2 的 SQL 中明确使用 interval，例如 `clock_timestamp() + make_interval(secs => :lease_ttl)` 和 `clock_timestamp() + LEAST(make_interval(secs => :lease_ttl), make_interval(secs => :execution_limit))`，或明确所有绑定均转换为 `timedelta`；补充真实 PostgreSQL 的类型/边界测试。

#### R2-P2-08：专用咨询锁连接没有规定 SQLAlchemy 事务结束和“是否已取得锁”状态

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:789-809`；`apps/api/pyproject.toml:12`。
- **证据**：项目使用 SQLAlchemy 2，`engine.connect()` 后调用 `connection.execute(...)` 会自动开启事务。设计没有说明在 `pg_try_advisory_lock` 后提交/回滚或使用 `AUTOCOMMIT`，也没有说明仅当 `try` 返回 true 时才在 `finally` 解锁。当前文字在返回 false 的轮次也把解锁写入每轮结束逻辑，而解锁返回 false 又要求 `invalidate()`。
- **影响**：按普通 `Connection.execute` 实现会让专用连接长期处于 `idle in transaction`，增加事务状态和连接恢复复杂度；多实例并存时，每轮“抢锁失败”还会把本来健康的连接无效化，造成每 15 秒重建连接。锁本身不会回到业务池，但这属于新的连接生命周期缺陷。
- **修改建议**：明确专用连接使用 `AUTOCOMMIT`，或在每次 `pg_try_advisory_lock`/`pg_advisory_unlock` 后显式结束事务；用 `acquired` 布尔值控制 `finally`，只有本轮确实取得锁才解锁。`try=false` 只记 `lock_busy` 并结束事务，不 invalidate；只有“已取得但解锁抛错或返回 false”才废弃连接。

### P3

#### R2-P3-01：审计表允许 generation 为 0 的事件，但设计没有任何 generation 0 写入路径

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:252-261,291-300`。
- **证据**：`ck_workflow_step_run_lease_events_generation` 只要求 `lease_generation >= 0`；但 `issued` 发生在 generation 从 0 增到 1 后，回收终态只处理 running 租约行，`released` 只针对“持有凭证的行”，因此所有事实事件都应有 `lease_generation >= 1`。
- **影响**：不影响正常流程，但 DDL 接受与业务语义不符的 generation 0 审计行，削弱审计完整性。
- **修改建议**：把审计表 generation CHECK 收紧为 `>= 1`，并在第 20 项约束测试中加入 generation 0 拒绝用例；如果确实要为未发放凭证的事件留 0，则应新增明确事件类型和写入路径，不能复用现有四种事件。

#### R2-P3-02：“常量时间比较”测试要求与 SQL 哈希等值比较不一致

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:329-330,498-499,840-842`。
- **证据**：13.1 节要求“凭证哈希与常量时间比较”，但续租、成功、失败都通过 PostgreSQL `lease_token_hash = :token_hash` 比较；设计没有定义先锁行再用 `hmac.compare_digest` 的应用层比较步骤。数据库文本等值比较不承诺常量时间。
- **影响**：高熵 SHA-256 哈希使远程计时攻击的实际风险很低，所以这不是 P1；但测试计划要求了无法由 SQL 等值比较满足的性质，可能产生虚假的安全宣称或难以实现的测试。
- **修改建议**：要么删去“常量时间”承诺并明确只使用高熵 token 的 SHA-256 等值比较；要么在持锁重读行后用 `hmac.compare_digest` 比较哈希，并仍保留 generation/hash 的原子 UPDATE 条件作为数据库防线。测试只验证设计实际承诺的行为。

#### R2-P3-03：固定最老 50 行且持续锁超时时可能饥饿后续候选

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:660-668,729-737,820-825`。
- **证据**：候选查询按最老到期时间排序并 `LIMIT 50`；单候选 `lock_timeout` 只回滚并继续本轮，下一轮仍按同一排序选出同样最老的行。没有游标、跳过期限或候选退避。
- **影响**：如果前 50 个候选持续被长事务占锁，其他已过期行会无限延后。单机低并发下概率较低，不改变安全性。
- **修改建议**：为持续锁超时的行设置短时退避/下一可尝试时间，或在单轮内按固定 `id` 游标推进并限制总尝试数，保证后续候选最终被访问；保留最老优先但在长期失败后降权。

## 5. 额外复核结论

| 复核项 | 结论 | 依据 |
| --- | --- | --- |
| 1. 新并发、事务或状态机问题 | **有** | 清理链二次归档拒绝（R2-P1-01）、租约开关与回收器解耦（R2-P2-05）、专用锁连接事务未闭合（R2-P2-08）。核心行锁顺序、条件更新和旧执行方隔离方向未发现新的竞态。 |
| 2. 五条终态路径清空租约列并满足 4.2 | **部分落实** | 成功、失败、回收有明确 UPDATE；4.2 的总规则和 CHECK 会阻止终态残留；但取消、恢复没有精确 SQL、审计步骤和测试编号，见 R2-P2-04。恢复的新 running 行粘贴字段也仅有文字，没有完整 INSERT。 |
| 3. 8.3 顺序与现有前置检查及错误码 | **兼容** | 基线顺序为：`_instance_id` 不存在 404 → `_lock_execution` 项目/选题归档 422 → 实例关闭 422 → `_locked_run` 状态 422（`workflow_step_runs.py:435-460,463-559,1321-1343`）。8.3 第 3–7 步与此一致；`project_archived`、`content_idea_archived`、`workflow_instance_closed`、`workflow_step_run_transition` 与路由 `_map_write` 一致。实现时需保持执行路径的“实例关闭”仍是 `{succeeded,cancelled}`，回收后的 `failed` 实例由第 7 步返回 transition。 |
| 4. 锁模块是否最小改动、是否需单独审查 | **需单独审查，且当前设计不完全** | 新增两个清理函数而不改现有函数，保持原锁等级和现有业务归档拒绝，方向最小；但必须一并处理 `lock_instance_chain` 第二次调用，见 R2-P1-01。OI-05-L 独立批次和独立审查是必要的。 |
| 5. 迁移、回滚和测试清单与三个测试文件断言 | **不一致** | `test_b2_scope` 的精确集合断言必须调整；`test_content_workflow_schema.py:939` 与 `test_asset_status_migration.py:90` 的工作室库 `e6b` 精确断言不能靠人工确认消除；降级拒止没有进入 `downgrade()`，见 R2-P2-01、R2-P2-02。 |
| 6. 第一轮审查报告是否原样保留 | **是** | 文件修改时间早于第二轮改动，清单与工作区哈希均为 `1dbcac80…`，整改表明确写未修改；没有独立 Git 或第一轮包内副本可做第二份字节基线。 |
| 7. OI-05 状态与未实现功能表述 | **符合要求** | 第二轮设计头部、开发计划和 OPEN_ITEMS 均写明未实现、未迁移、仍为部分解决、OI-05-A 未批准；没有把租约、心跳、回收或迁移写成已完成。 |

## 6. 进入 OI-05-A 的准入建议

**当前不建议、也不批准 OI-05-A。**

复审前至少完成：

1. 修正清理锁链，确保 `_lock_execution_for_cleanup` 不经过普通归档拒绝函数（R2-P1-01）。
2. 写出与三个现有测试文件一致的确定迁移测试方案，并把活动租约行降级守卫写进 `downgrade()`（R2-P2-01、R2-P2-02）。
3. 修正 `ck_workflow_step_runs_lease_state` 的 generation 分支并增加负向测试（R2-P2-03）。
4. 补齐取消、恢复两条终态 UPDATE、审计写入和五条终态路径测试（R2-P2-04）。

其余 P2/P3 可以在同一轮设计定稿时一并关闭，避免带入 OI-05-B/D。完成这些修订并再次独立复核后，可单独批准 OI-05-A 的迁移、模型、约束和迁移测试；该批准仍不包含 OI-05-B–G 的实现。
