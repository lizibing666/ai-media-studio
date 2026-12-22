# OI-05 执行租约、心跳、超时回收与旧执行方隔离设计独立架构审查报告

审查日期：2026-12-21。审查角色：独立架构审查。

审查对象：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md`。

审查基线：`bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。

审查限制：未修改业务代码、测试、模型、迁移或既有文档；未执行 Alembic，未修改数据库，未连接工作室数据库，未启动数据库夹具；未执行 Git add、commit、push、reset、clean、stash、checkout；未删除或移动文件；仅新增本报告。本轮没有实现代码和迁移，因此没有运行测试，结论基于审查包、当前工作区和基线代码的静态核对。

## 1. 总体结论

**总体结论：有条件通过。**

推荐方案 B 的方向成立：把租约状态保存在 attempt 行、沿用既有锁顺序、使用数据库时钟判断租约、以随机凭证哈希和 generation 隔离旧执行方，均适合当前单机、单工作区、单 PostgreSQL 的部署边界。设计第 1 节对现状的核对总体准确，OI-05 也正确保持“部分解决”。

但当前稿存在 **6 项 P1**，其中总执行期限未进入最终提交流程的 fencing 条件、归档项目/选题导致过期行永远无法回收、过渡期 `lease_required` 没有安全切换路径、进程内咨询锁可能因连接池生命周期永久卡住、`start` 签发唯一明文凭证却仍依赖响应后的 `get_db` 提交，以及 OI-05-A 审计表缺少可实施 DDL 合同。这些问题不会阻止方案方向，但必须在定稿前关闭。

**OI-05-A 批准建议：当前不建议批准该设计直接进入 OI-05-A 迁移批次。** 至少要完成 P1-06 的审计表完整 DDL、P2-04 的回滚与迁移测试合同，并对全部 P1 修订后再做一次设计复核；复核通过后，再单独批准 OI-05-A。

未发现 P0。

## 2. 审查材料完整性与工作区核对

### 2.1 ZIP 与 MANIFEST

- 审查包：`ai-media-studio-OI-05-design-review.zip`。
- 给定 SHA-256 与实际 SHA-256 均为 `729d13342e74adb7f745359613f8a40f93bad5961e926d8c37be4a7d9904dd16`，一致。
- `unzip -t` 通过：压缩数据无损坏。
- `MANIFEST.txt` 自身 SHA-256：`6ec84b6a8d9b88bca43cc0f61cbdb232429cba169ad356a53b6257c31025567a`。
- `MANIFEST.txt` 列出 24 个文件；逐成员计算 ZIP 内 SHA-256 并与清单比对，**24/24 一致**；ZIP 除 `MANIFEST.txt` 外没有额外成员，清单没有缺失成员。
- 24 个成员同时与当前工作区逐字节比对，**24/24 与工作区一致**。

| ZIP 成员 | 字节数 | SHA-256 | 清单/工作区一致 |
| --- | ---: | --- | --- |
| `docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md` | 30360 | `37a6bb8e8f4fb260625738ab5ff615357719be1b98278069ba63994822c0506b` | 是 |
| `docs/architecture/OI-05_REVIEW_PROMPT.md` | 3308 | `82c51d02718a2678f27d7c529f010cee452104c95fb1051529a98e403f8ac4c0` | 是 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 22285 | `0abebfab3065a700b5521559c73ce7544d03b089d9c1e2a51eb769e37df7c49f` | 是 |
| `docs/DEVELOPMENT_PLAN.md` | 4786 | `80af358b98de8034a467ab2ad869ae9239f6a7148b3dbc86ded573ff7db2e15c` | 是 |
| `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` | 51709 | `ae3db874c84de195a2809e9c90a47f40bb7c79b3b8491bec8b5561cb399dc7c1` | 是 |
| `docs/TECHNICAL_ARCHITECTURE.md` | 4058 | `5b673a50bef32875c3c2d7626d5cf15f486b2d72caa47ce71b5ffdc04a2d8119` | 是 |
| `apps/api/app/models/workflow_step_run.py` | 4991 | `7590efcd0f37bd4dfc26505a1600eb49d913dddb47337242a81de0e7f154c4bd` | 是 |
| `apps/api/app/models/workflow_instance.py` | 3436 | `cf4ea1159e730ac66577453f9aae032cc9601db15603b1313f3bec9fbc720947` | 是 |
| `apps/api/app/models/workflow_step.py` | 2924 | `ea668a90befba14a71cb00aed34ecd12e896789bebb7da5dfb861921f61f7f7d` | 是 |
| `apps/api/app/models/content_checks.py` | 2012 | `da47ca2ff0d6f0004b3bc2f227b649f0241b622f7b078c6e2adc3b90a5b3c7eb` | 是 |
| `apps/api/app/models/artifact_version.py` | 6934 | `0dac09abe6a80100f7e5e38b59b676ed714a7896068f75e1c84f27dd4ce830f9` | 是 |
| `apps/api/app/services/workflow_step_runs.py` | 43443 | `5357a2a9a6ec6a048b37a38063d42db8164a04513dc22e47f794f8884fa9d609` | 是 |
| `apps/api/app/services/workflow_locks.py` | 13841 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` | 是 |
| `apps/api/app/services/artifact_versions.py` | 8702 | `1b4a7387acef9f6e0ac77a3b203a7d846cc6a94e7e00224d2858800afd394753` | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 15315 | `97ebdebecee740f60dee17fd1604de75446062b0d1d23d55589ca5443ad5580b` | 是 |
| `apps/api/app/db/session.py` | 829 | `7095ca44b7ab1ea386faa45226d7274c48f50d86a1371460527f51dbbf57e46f` | 是 |
| `apps/api/app/main.py` | 1029 | `dc1f3f2e0dea9e1954888d5ef3fa0c8e4806a131cf9f161f97fab37233a77b64` | 是 |
| `apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py` | 11421 | `0f61beffd5038e08f31ea32ce9c904c5bf129ef39afd09b528e66c10fcde3809` | 是 |
| `apps/api/alembic/versions/e6b14c9f2a73_add_asset_status.py` | 879 | `63c7ad767ddfc3ab8be92eb91e84baa2461d7bca0df7ef74515d77347db6ba44` | 是 |
| `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py` | 24764 | `6423e61496a76dad14647a5a5132bb9a335576f3b481a1621d9da5ff15919ba9` | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 125029 | `a36e248e2c49b1454d375f874843260010cb5e0a829f35fd9692e75502d74b24` | 是 |
| `apps/api/tests/test_workflow_locks_postgres.py` | 23881 | `df55bb55e95a5990a7f4b523f168f4eadb8f7aa90e47ccdbccfde09e64fb4d81` | 是 |
| `apps/api/tests/conftest.py` | 5182 | `7b232cbbd4c49f9f8edf4e65c1e7340709e731428c054fd50d2e933e0e4f8862` | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 18940 | `03d807e17e227df54a64129fd8b6074e2d7bdf236e80e4dc82b936e1edd4b531` | 是 |

### 2.2 Git 范围

- 当前 HEAD 为 `bc53f9869a5a38e16de8db738f0a011c4a791a0b`，分支 `main`，与给定基线一致。
- 工作区只有声明的四项：修改 `docs/DEVELOPMENT_PLAN.md`、`docs/architecture/6D-3_OPEN_ITEMS.md`；未跟踪 `docs/architecture/OI-05_REVIEW_PROMPT.md`、`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md`。
- 未发现业务代码、测试、模型、迁移或 `workflow_locks.py` 改动。

## 3. 十项必须核对结论

| 核对项 | 结论 | 关键证据与说明 |
| --- | --- | --- |
| 1. 现状证据 | 基本通过 | 第 1 节的路径、行号、函数、约束、提交边界、应用/数据库时钟和 `_lock_execution` 全部 attempt 锁均与代码一致；全仓库 `apps/api/app` 检索不到心跳、租约、worker 实现。迁移测试的表述不够精确，见 P2-04。 |
| 2. 并发与事务 | 不通过，需修订 | 无锁候选查询后再加锁重读在 `READ COMMITTED` 下正确，`_lock_execution` 使用 `populate_existing=True` 可读到最新提交状态；但归档行无法进入该路径，咨询锁、`start` 凭证提交和故障矩阵仍有缺口，见 P1-02、P1-04、P1-05、P2-01。 |
| 3. 锁顺序 | 部分成立 | 业务路径均按 project → content_idea → workflow_definition → workflow_instance → workflow_step_run，方向正确；但回收必须处理归档项目/选题时，现有“完全不改 `workflow_locks.py`”的结论不成立，见 P1-02。 |
| 4. fencing | 不通过，需修订 | 32 字节随机凭证、SHA-256 存储、run/generation/hash 组合和成功写成果同事务的设计正确；但最终写条件遗漏 `deadline_at`，且 `lease_required` 的写法和过渡期切换未定义，见 P1-01、P1-03、P2-02。 |
| 5. 旧执行方迟到结果 | 基本成立，错误合同需统一 | 恢复、回收、取消都会先把旧行变为终态，旧行的成功、失败、心跳随后被状态条件和凭证条件拒绝，成果也只在成功更新之后写入；但 409/422 的契约互相冲突，见 P2-03。 |
| 6. 时间 | 部分成立 | 心跳、回收判断和边界使用 `clock_timestamp()`，`<=` 与 `>` 边界在租约上不会两边同时成功；但最终写遗漏 deadline，回收写 `finished_at`/实例汇总的数据库时钟落地方式未写明，见 P1-01、P2-01。 |
| 7. 状态机与原因码 | 通过 | 不新增状态枚举；`worker_lost`、`execution_timeout`、`user_cancel`、`manual_recovery` 语义分开；取消先则回收跳过，回收先则实例 failed、取消返回 422，符合现有规则。 |
| 8. 迁移兼容与回滚 | 不通过，需修订 | 新增列默认值可保持旧行行为；但审计表 DDL 不完整，回滚前置条件和迁移测试变更不充分，见 P1-06、P2-04。 |
| 9. 调度 | 方向通过，实现合同不足 | 单机单进程采用 lifespan 内后台循环合适；调度停摆时，已过期租约仍被 lease 条件挡住；但会话级咨询锁可能泄漏，且未设计测试隔离，见 P1-04、P2-06。 |
| 10. 文档状态 | 通过 | 设计稿头部、`docs/DEVELOPMENT_PLAN.md` 和 `docs/architecture/6D-3_OPEN_ITEMS.md` 均明确“未实现、未迁移、OI-05 仍为部分解决”，没有把自动部分写成已完成。 |

## 4. 问题清单

### P0

无。

### P1

#### P1-01：总执行截止时间未进入成功/失败的条件更新，`execution_timeout` 可以被绕过

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:171-174,184-197,236-244,311-321,329-339`。
- **证据**：心跳 SQL 在 `:195` 检查 `(deadline_at IS NULL OR deadline_at > clock_timestamp())`，回收查询在 `:311` 检查 `deadline_at <= clock_timestamp()`；但第 7.3 节供心跳、成功、失败共用的 fencing 条件在 `:239-241` 只有状态、凭证和 `lease_expires_at`，没有 `deadline_at`。
- **影响**：执行方只要在 `deadline_at` 前刚续租，租约就可能继续覆盖到截止时间之后。此时执行方在截止后调用成功或失败，条件更新仍可通过，并在同一事务写入成果、汇总实例；只要回收循环尚未运行或停摆，结果就被接受。这使“不可续的总执行上限”失效，也形成“截止后执行方成功”和“回收器认定 `execution_timeout`”之间的竞态窗口，破坏调度停摆时不会产生错误写入的承诺。
- **修改建议**：把所有执行方最终写操作的条件更新统一改为同时验证持久化列 `NOT lease_required OR ...`、`lease_expires_at IS NULL OR lease_expires_at > clock_timestamp()`、`deadline_at IS NULL OR deadline_at > clock_timestamp()`；不要从请求参数传入 `lease_required`。在成果写入和 `_aggregate` 之前判断零行并返回明确错误。增加“租约仍未过期但 deadline 已过、回收器暂停”的成功/失败拒绝测试和精确边界测试。

#### P1-02：回收复用 `_lock_execution` 时会被归档项目或选题拒绝，过期行可能永远无法回收

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:291-318`；`apps/api/app/services/workflow_locks.py:158-188`；`apps/api/app/services/workflow_step_runs.py:276-320`；`apps/api/tests/test_workflow_step_runs.py:448-468,2567-2600`。
- **证据**：`lock_project` 和 `lock_content_idea` 在取得行锁后会因归档状态抛出 `WorkflowProjectArchivedError` 或 `WorkflowIdeaArchivedError`。`_lock_execution` 直接调用二者且不捕获，所以它不能用于归档项目/选题下的清理。现有测试明确允许实例运行中项目或选题被归档，并断言归档后 `cancel`/`recover`/`succeed` 都因归档被拒绝、attempt 仍保持 `running`。设计第 10 节却要求回收对每个候选调用 `_lock_execution`，只处理 2 秒锁超时，未处理归档异常。
- **影响**：一个正在执行或已过期的租约模式 attempt，只要项目或选题后来被归档，就会拒绝心跳、拒绝最终提交、也拒绝回收，实例和活动行会永久停在 `running`。如果批量循环不捕获单个候选的非锁超时异常，排在前面的归档行还会中止整轮回收，阻塞其他正常候选。设计声称“不修改 `workflow_locks.py`”因此不成立，除非明确接受归档行永远不自动回收。
- **修改建议**：先明确归档对运行中租约的语义。若自动回收是硬要求，应在 `workflow_locks.py` 增加只供清理路径使用的“按同一锁顺序加锁、但忽略 archived 状态”的明确 API，或在锁模块中正式承诺异常时仍保留已取得的锁并给出可组合接口；不能依赖 `_lock_execution` 的当前抛出行为。回收循环还应对每个候选隔离归档、缺失和锁超时错误，记录后继续处理下一个候选。增加归档项目、归档选题、同一批次混合正常/归档候选的集成测试。

#### P1-03：没有定义 `lease_required` 的赋值时点和切换顺序，现控制台会在 B–D 阶段造成破坏或使自动回收静默失效

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:201-218,275-277,399-405,410-422`；`apps/api/app/models/workflow_step.py:57,76`；`apps/api/app/services/workflow_step_runs.py:391-460,730-799,1011-1120`；`apps/web/src/api/workflows.ts:97-126`。
- **证据**：设计说模板的 `executor_kind` 决定模式，但全文没有定义 `claim`、`retry`、`start`、`recover` 在何时写入 `lease_required`，也没有定义迁移前已存在的 `agent`/`system` 行如何处理。现有代码允许创建 `executor_kind IN ('manual','agent','system')` 的步骤，而领取、开始、成功、失败都不读取 `executor_kind`，现有控制台也不检查类型，会对任意当前步骤使用无凭证的 claim/start/succeed/fail。实施顺序是 B（凭证）→ C（心跳）→ D（自动回收）→ E（控制台接入）。
- **影响**：若 B 按 `executor_kind` 给新 `agent`/`system` 行写 `lease_required = true`，未升级的现有控制台在 E 之前会因缺少凭证而无法完成这些步骤；若为了兼容继续保持 `false`，D 的扫描查询会跳过这些行，自动回收和凭证隔离实际处于关闭状态；若在运行中把 `false` 翻成 `true`，执行方既未持有凭证也未发送心跳，只能被回收或卡死。该问题会使 OI-05 的过渡期没有一条既兼容又真正启用的路径。
- **修改建议**：补充 `lease_required` 的完整状态迁移表：在哪一行、按哪个不可变输入赋值，现有行与在途行如何处理，何时允许从 false 切换到 true。当前控制台既然可执行所有类型，应二选一：先交付能携带凭证的 E，再启用 true/D；或在 B 中限制控制台只能执行 `manual` 步骤，并为 `agent`/`system` 另设明确入口。D 只能对已经保证有心跳和凭证的执行模式启用，并增加覆盖旧控制台、新控制台、迁移前在途行的端到端测试。

#### P1-04：会话级 `pg_try_advisory_lock` 未规定释放和连接归属，可能在 SQLAlchemy 连接池中永久滞留

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:341-356`；`apps/api/app/db/session.py:11-15,25-34`；`apps/api/app/main.py:12-22`。
- **证据**：设计提出每轮先取会话级 `pg_try_advisory_lock`，再按候选逐行提交，但未说明是专用连接、何时 `pg_advisory_unlock`、异常时如何释放。`session.commit()` 不会释放会话级咨询锁；只有显式解锁或数据库后端断线才会释放。当前引擎使用 SQLAlchemy 默认连接池，关闭 `Session` 会把连接归还池中而不一定终止后端会话。
- **影响**：如果某轮在普通池化连接上取得锁后直接关闭 Session，该连接会带着锁回到池中；下一轮若取到另一条连接，会一直得到“锁已被其他会话持有”并跳过，回收器可能永久停摆，直到连接被逐出或进程重启。异常路径同样可能泄漏。单进程部署并不能消除这个问题，因为同一连接池内可以有多个数据库会话。
- **修改建议**：明确锁的持有边界。简单可靠的方式是单独检出一条长期连接只用于调度锁，在 `finally` 中显式 unlock，解锁失败则 invalidate/dispose 该连接；或者把回收改成每个候选事务内使用 `pg_try_advisory_xact_lock`，随事务提交/回滚自动释放。无论哪种方式，都必须说明锁超时、数据库断线和应用关闭时的行为，并增加“取得锁后抛异常、连接归还池、下一轮仍能继续回收”的真实 PostgreSQL 测试。

#### P1-05：`start` 返回唯一明文凭证，却未把凭证持久化提交移到响应前的服务边界内

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:61-66,223-226,281-289,295-299`；`apps/api/app/db/session.py:25-34`；`apps/api/app/services/workflow_step_runs.py:435-460,802-823,1090-1120`；`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:126-131`。
- **证据**：现有 `start_step_run` 只调用不提交的 `_write`，由 `get_db` 在路由返回后提交。本设计明确只把心跳和回收改为服务内提交，B 批的 `start` 仍沿用现状。仓库 6D-4 计划已经记录：`get_db` 提交发生在响应产生之后，失败无法再改写响应；因此 4A/4B 已把 retry、cancel、recover 改为在服务返回前提交。凭证明文又只在本次响应返回一次，之后不保存明文。
- **影响**：如果 `start` 的数据库提交在响应构造后失败或提交结果不确定，客户端可能已经拿到或按成功处理一个从未持久化的凭证，之后再次 `start` 又会产生另一份凭证，破坏“仅发放一次”的语义和故障诊断。把安全凭证的颁发和持久化放在不同边界，也不符合本设计自己强调的原子发放。
- **修改建议**：让 `start`（以及任何首次返回凭证的路径）在服务内完成写入、提交、成功后的重载与关闭只读事务，再允许路由构造响应；沿用 `_commit_write`、已确认回滚和不确定提交错误映射。补充提交失败/连接中断时不会返回有效 token、数据库仍为 pending、没有第二份凭证的测试。

#### P1-06：`workflow_step_run_lease_events` 只有字段名，没有可用于 OI-05-A 的完整 DDL 合同

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:176-180,307-318,395-408,410-414`。
- **证据**：设计第 4.4 节只列出审计表列名、事件值和 actor 值，没有给出各列类型、可空性、主键/默认 UUID、工作区一致性外键、`ON DELETE` 行为、`event`/`actor` 的 CHECK 约束、索引、`detail` 的类型和大小，也没有说明“只追加”由服务约束还是数据库权限保证。与之相比，现有内容工作流迁移对复合外键、匹配方式、部分索引和检查约束都有精确合同。
- **影响**：OI-05-A 无法据此进行无歧义实现和迁移审查；不正确的唯一/外键设计可能导致跨工作区引用、无法关联 run、审计查询无索引，或后续业务批次需要再次改表。作为“迁移与模型”批次的第一批，这属于直接阻断项。
- **修改建议**：在设计中给出完整表 DDL 语义：列类型与默认值、主键、`workspace_id + workflow_step_run_id` 或等价复合外键及删除策略、`lease_generation >= 0`、事件和 actor 白名单 CHECK、按执行时间线查询的索引、`detail` 的类型/长度和写入规则。明确审计只追加由服务保证，还是需要数据库权限/触发器；并把升级、降级、约束和再升级验证列入 OI-05-A。

### P2

#### P2-01：回收写入 `finished_at`、`duration_ms` 和实例汇总时没有明确如何使用数据库时钟

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:184,201-219,307-317`；`apps/api/app/services/workflow_step_runs.py:344-382,886-905,1080-1084`。
- **证据**：第 5 节说回收使用 `clock_timestamp()`，第 6 节却说调用现有 `_aggregate`。现有 `_aggregate` 的参数是 Python `when: datetime`，当前调用方传入 `datetime.now(UTC)`；人工恢复插入的新行 `started_at` 则用数据库 `clock_timestamp()`。设计没有说明回收 UPDATE 如何计算 `finished_at`、`duration_ms`，也没有说明传入 `_aggregate` 的值如何保持数据库时钟。
- **影响**：若实现按现有调用方式把应用时间传给 `_aggregate`，或直接复用 `_duration_ms(started_at, finished_at)`，在应用时钟落后于数据库或回收的是数据库时钟启动的恢复行时，可能出现 `finished_at < started_at` 违反 `ck_workflow_step_runs_times`，或产生错误耗时与实例结束时间，导致回收提交失败。
- **修改建议**：把回收的精确 SQL 写清楚：`finished_at` 必须用 `GREATEST(clock_timestamp(), started_at)`，`duration_ms` 用现有数据库表达式 `_duration_ms_expr`，实例汇总也传入数据库时间表达式或提供专用 `_aggregate_at_db_clock`。增加应用时钟相对数据库快/慢的测试，并断言实例和 attempt 的约束始终成立。

#### P2-02：`deadline_at` 的配置来源和人工模式 token 语义没有定义，二者还存在冲突

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:148-174,218,223-242,281-286,373,429-431`。
- **证据**：设计没有说明租约模式每次执行的 `deadline_at` 由哪个服务端配置、模板字段或默认值产生，约束也不要求 `lease_required = true` 的行必须带 `deadline_at`。第 7.1 节又说人工模式在 `start` 时也发放凭证，但第 6 节规定人工模式不需要心跳、回收器不处理；同时第 7.3 节的 `lease_expires_at > clock_timestamp()` 检查并不以 `lease_required` 为前提。
- **影响**：如果 `deadline_at` 始终为空，`execution_timeout` 永远不会发生；如果给人工运行设置短租约到期时间，人工长步骤会在没有心跳的情况下被 final fencing 条件拒绝；如果人工只保存 token 而 `lease_expires_at` 为空，token 在该模式下不提供任何校验作用。
- **修改建议**：定义服务端参数和模式矩阵：租约模式的租约 TTL、执行上限默认值、是否允许覆盖、`deadline_at` 是否强制非空；在 `start`/首次恢复的同一条件更新中原子写入 generation、token hash、lease_required、expires_at、heartbeat_at 和 deadline_at。人工模式应明确选择“不发放 token/不设过期”或“发放仅用于 identities 的 token，且所有 lease/token 条件按 lease_required 限定”，并写清响应中的 null 行为。

#### P2-03：迟到结果的 409/422 合同自相矛盾，且与现有服务的提前状态检查不兼容

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:268-277,281-287,327-339`；`apps/api/app/services/workflow_step_runs.py:463-559`；`apps/api/app/api/v1/workflow_step_runs.py:166-237`。
- **证据**：第 7.6 节说 `lease_required = true` 时缺少或错误凭证“一律 409 `lease_lost`”，第 8 节却写缺少 lease 返回 422 `lease_required`。故障矩阵说回收先提交后成功/失败“条件更新 0 行，409”，但现有 `succeed_step_run`/`fail_step_run` 在 UPDATE 前先检查 `run.status != 'running'` 并抛出映射为 422 `workflow_step_run_transition` 的错误；同一矩阵又写重复成功/失败为 422。终态行还会按约束清空 `lease_token_hash`，因此服务无法再以存储哈希区分“重复成功”和“旧凭证迟到”。
- **影响**：实现者必须在相互冲突的错误码之间自行选择；客户端重试逻辑和测试无法稳定区分状态冲突、重复提交和租约丢失。虽然三种情况都会拒绝写入，但 API 合同不确定，预期测试会互相矛盾。
- **修改建议**：给出按顺序执行的错误判定表，明确请求形状错误、行不存在、实例关闭、行已终态、凭证缺失/错误、租约过期、deadline 超限各自的状态码和 `code`，并决定终态行是否保留足够的 generation/hash 供诊断。若坚持终态清空 hash，就必须明确“携带 lease 的终态请求统一返回 409 `lease_lost`”或统一返回 422，并同步所有章节和现有服务的检查顺序。

#### P2-04：回滚前置条件和“两个迁移测试”的描述不足以安全实施迁移批次

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:395-408,410-415`；`apps/api/tests/test_b2_scope.py:12-16,45-47`；`apps/api/tests/test_content_workflow_schema.py:37-44,935-939`；`apps/api/tests/test_asset_status_migration.py:23-28,89-90`。
- **证据**：回滚只要求“没有 `lease_required = true` 的活动行”，没有定义 active 是否同时包含 `pending` 和 `running`，也没有要求先停用回收器、把应用代码回退到不使用新列/新表的版本。设计说“现有两个迁移测试文件写死旧 head”，但未给出文件路径和修改性质：`test_b2_scope.py` 实际断言迁移文件集合精确等于三个旧文件，增加迁移必然失败；`test_content_workflow_schema.py` 显式升级到历史修订 `9c4e7b2a1d60` 并校验工作室库尚未升级；`test_asset_status_migration.py` 针对更早的 `e6b14c9f2a73`，不是当前 head。设计还断言“现有行全部是人工模式”，但现有数据库允许步骤声明为 `agent`/`system` 且服务不限制人工执行。
- **影响**：代码尚未回退就降级会立刻让 B/C/D 批次访问不存在的新列或表；已存在的 `agent`/`system` 草稿或活动行会被错误归类；按“修改两个旧 head 测试”执行可能改坏历史迁移测试的目的，却遗漏真正阻断新增迁移的 `test_b2_scope.py`。
- **修改建议**：写出回滚步骤顺序：先停止并排空回收器、回退到不含新列引用的应用版本、检查不存在 `pending`/`running` 的 `lease_required = true` 行、明确审计历史删除的接受条件，然后允许降级；把“legacy 行按 `lease_required = false` 处理，不推断执行类型”写入兼容合同。逐一列出 `test_b2_scope.py`、`test_content_workflow_schema.py`、新增 OI-05 迁移测试分别需要修改或新增什么，并覆盖升级、降级、再升级及有数据回滚拒绝。

#### P2-05：90 秒租约、30 秒心跳与“允许连续丢失两次”及参数校验公式不一致

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:119-120,184-186,360-363,429-431`。
- **证据**：建议值为租约 90 秒、心跳 30 秒，并说“允许连续丢失两次心跳”；测试计划要求“心跳间隔必须小于租约的三分之一”。30 秒并不小于 30 秒。又因为 `lease_expires_at <= clock_timestamp()` 即视为过期，成功心跳在 0 秒、30 秒和 60 秒连续丢失后，90 秒的第三次心跳已落在严格过期边界，不能续租。
- **影响**：按测试校验实现时建议值会被拒绝；放宽为 `<=` 时又与本设计的严格过期边界不一致。即使采用 90/30，也没有为扫描周期、网络和调度抖动预留余量，活跃任务会比“容忍两次丢失”更早被回收。
- **修改建议**：用带余量的公式统一参数，例如 `lease >= (连续丢失次数 + 1) × heartbeat_interval + 调度/网络余量`，并给出满足该公式的一组默认值（如 90/20 或 120/30）。把相同公式写入配置校验、心跳周期、测试边界和故障矩阵。

#### P2-06：lifespan 内启动回收器没有设计会话工厂注入和测试关闭开关

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:341-356,365-393`；`apps/api/app/main.py:12-22`；`apps/api/app/db/session.py:8-22`；`apps/api/tests/conftest.py:142-162`。
- **证据**：设计推荐把循环放进 `lifespan`，但没有规定它如何取得数据库会话，也没有规定测试或非回收任务如何关闭它。当前 `TestClient` 会进入 `lifespan`，而测试夹具只覆盖 `get_db`；`get_engine()` 仍是全局配置引擎，可能指向工作室数据库。现有隔离测试明确要求工作流夹具不连接工作室库。
- **影响**：添加后台循环后，任何进入 `lifespan` 的测试或本地工具都可能按默认配置启动回收器并访问错误数据库；多个测试客户端还会带来未释放锁、后台任务未取消和竞态波动。即使隔离数据库可用，也无法单独测试“停摆”“首轮延迟”和关停行为。
- **修改建议**：通过 app factory／lifespan 依赖注入回收器服务、会话工厂、启用开关和轮询参数；默认在测试配置关闭，只有显式使用隔离 PostgreSQL 夹具的测试才开启。明确优雅停机时取消任务、等待线程池工作结束并释放咨询锁；增加不访问工作室库的探针测试。

### P3

#### P3-01：`rejected_stale` 等审计事件没有定义写入路径和独立提交方式

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:176-180,219,244,315-317`。
- **证据**：事件枚举包含 `rejected_stale`，但只有回收路径明确写 `expired`/`deadline_exceeded`。旧执行方被 fencing 拒绝时，如果审计事件和主事务一起写入，事务回滚会把事件一起丢掉；如果另开事务写，设计没有给出规则，也没有定义哪些类型的拒绝需要审计、如何避免日志放大。
- **影响**：审计表承诺与行为不一致，安全审计时无法追溯旧执行方是否确实尝试写入；也可能让实现者把被拒绝的请求错误地留在成功事务中。
- **修改建议**：明确首期是否真的记录 `rejected_stale`。若记录，规定使用独立短事务、仅记录必要字段、失败不改变主拒绝结果；若不记录，从枚举和表设计中删除，避免无实现的事件类型。

#### P3-02：回收查询、部分索引和未来人工 deadline 的口径不完全一致

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:163-165,171-174,218,311,321`。
- **证据**：`ix_workflow_step_runs_deadline` 的谓词允许任何 `running` 且 `deadline_at IS NOT NULL` 的行，但扫描查询还要求 `lease_required`；第 6 节又说人工模式未来可选设置长 `deadline_at`，第一阶段不启用。按“到期时间排序”也没有说明当 `lease_expires_at` 与 `deadline_at` 都触发时应按哪一个表达式排序。
- **影响**：第一阶段暂不触发；一旦启用人工 deadline，索引能覆盖但查询不会选中这些行，造成“设计上有期限、实际不回收”的偏差。未来排序语句也可能不稳定，影响 50 行批次的公平性。
- **修改建议**：决定 deadline 是否只对租约模式有效。若只对租约有效，收紧索引和 CHECK 谓词并删除人工 deadline 表述；若未来允许人工 deadline，查询必须去掉 `lease_required` 限制并明确原因判定。排序统一使用 `LEAST(COALESCE(lease_expires_at, deadline_at), COALESCE(deadline_at, lease_expires_at))` 或等价表达式，并加稳定 tie-breaker。

#### P3-03：`reaper_last_run_at` 的存储位置、启动宽限和设置页数据源未定义

- **文件与位置**：`docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md:350-356,419`；`apps/api/app/api/v1/health.py:8-15`。
- **证据**：目前健康响应只有 `status` 和 `service`，没有数据库或后台任务状态。设计提出健康检查增加 `reaper_last_run_at`、设置页超过 3 轮显示告警，但未说明该值存内存还是数据库、进程刚启动时是否应告警、健康接口是否暴露给前端，以及事件循环被阻塞时如何观测。
- **影响**：只影响运维可见性，不改变租约写入安全；但实现时可能出现每次重启都误报、循环首次启动就告警，或设置页拿不到数据源。
- **修改建议**：定义最小可观测合同：内存状态至少包含 `started_at`、`last_attempt_at`、`last_success_at`、最近错误和本轮回收数；启动后的首个宽限期内不告警；健康接口只在明确启用时返回脱敏摘要，设置页通过现有查询路径取得状态。说明进程级阻塞通过请求超时而非自报发现。

## 5. 对进入 OI-05-A 的明确建议

**当前不建议批准直接进入 OI-05-A。**

OI-05-A 自身至少需要先完成以下修改并复核：

1. 补齐 `workflow_step_run_lease_events` 的完整 DDL、约束、索引和只追加规则（P1-06）。
2. 明确 `lease_generation`／`lease_required`、CHECK、部分索引和所有终态清理规则；尤其是所有 terminal 路径清空 `lease_token_hash`、`lease_expires_at`、`deadline_at` 的责任（P1-03、P2-02）。
3. 补齐回滚前置条件、应用版本顺序和精确迁移测试清单（P2-04）。

P1-01、P1-02、P1-04、P1-05 可以不在 OI-05-A 的迁移 DDL 中实现，但它们分别是 OI-05-B、D 和运行时合同的阻断条件；在 B/D 开工前必须关闭，不能用“先迁移再决定”绕过。修订完成后，建议只批准 OI-05-A，仍按批次停点逐批独立审查，不把 B–G 合并验收。

## 6. 审查验证范围说明

本次完成的是设计审查和静态证据核对：

- 校验 ZIP 整体 SHA-256、压缩完整性和 MANIFEST 全部 24 个成员；
- 逐成员核对 ZIP、MANIFEST 与工作区；
- 核对 Git HEAD、工作区变更范围和设计文档状态；
- 逐行核对模型、锁模块、执行服务、成果服务、路由、迁移、前端 API 和迁移测试；
- 未运行测试、未运行 Alembic、未启动 PostgreSQL 夹具、未连接任何数据库。由于本轮没有实现和迁移，这符合“设计审查”的验证边界。
