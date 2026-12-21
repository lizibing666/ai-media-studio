# 6D-4B「工作流人工取消与人工恢复」独立审查报告

审查日期：2026-12-21。审查角色：独立代码审查。

审查基线：`168b3a3f1c97732cc7b974ce615d5cbdcf0a441d`（`main`，已含 6D-4A/4C）。

审查材料：`ai-media-studio-6D-4B-review.zip`，结合当前仓库实际代码、测试和架构合同核对。审查期间未修改既有业务代码、测试或文档，未执行 Alembic，未连接工作室数据库，未执行 Git add/commit/push，未删除、移动或覆盖任何既有文件；仅新增本报告。

## 1. 总体结论

**总体结论：有条件通过。**

人工取消与人工恢复的核心数据路径、锁顺序、同一事务更新、旧 attempt 终态化、新 attempt 字段和时间戳、workspace 隔离均成立；没有发现 P0 或 P1 问题。6D-4A 重试语义、6D-4C 提示词读取和既有锁模块未见回归。

但审查发现 5 项 P2 问题，涉及恢复请求体错误映射、取消提交与 HTTP 响应的边界、恢复路由阻塞事件循环、取消后的节点状态文案，以及不同键并发恢复缺少直接回归证据。P2 数量为 5，P3 为 1。

**是否建议现在正式验收：暂不建议无条件正式验收。** 建议完成 P2-01、P2-02、P2-04、P2-05，并补齐 P2-03 的并发回归后再正式验收 6D-4B。P3 项可在验收前一并处理，或作为后续小修。

## 2. ZIP 完整性、成员清单和哈希验证

### 2.1 压缩包整体校验

- 实际 SHA-256：`aa68d6580931bc2571f1f175ce6ca268cff69b05b93f5980af3e44a8cdabadfb`
- 给定 SHA-256：`aa68d6580931bc2571f1f175ce6ca268cff69b05b93f5980af3e44a8cdabadfb`
- 结果：**一致**。
- `unzip -t ai-media-studio-6D-4B-review.zip`：`No errors detected in compressed data`。
- 成员数：11 个，全部为普通文件；无重复名称、绝对路径、`..` 路径穿越或反斜杠路径。
- ZIP 内没有单独的 `MANIFEST` / `CHECKSUMS` 文件，因此使用 ZIP 成员清单和逐成员 SHA-256 与当前工作区比对。

### 2.2 成员逐项校验

11 个成员与当前工作区文件逐字节一致：

| ZIP 成员 | 字节数 | SHA-256 | 与工作区一致 |
| --- | ---: | --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | 41996 | `bc23d99b0da8ceeea1301c06c9b33ed411795a6a44a166f4e1d75586aa3972ec` | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 14087 | `a1d4e83af380d61a6077cd3b0a21197466c6d59e9cd7573e892916b4e1b9a56e` | 是 |
| `apps/api/app/schemas/workflow_step_run.py` | 3364 | `fe66c76bfc4f7c5819c986c7eec8bf74195a2951f9d18b69e0137e220b3ee21f` | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 103088 | `e3e40297d0b6aaf783ac0c7917395b989d1e079b5d1488600c51c58a85a430da` | 是 |
| `apps/web/src/api/workflows.ts` | 5795 | `66cf0ace84a296e97a11f5d67bcd1165fb1ac377f10d342aa2bdf092fe6ef126` | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 18591 | `a6588e1df18bbee3dc43da2b0a03b779726cfb94846eccd3b58d0e65a58f81c2` | 是 |
| `apps/web/src/workflowConsole.test.ts` | 18829 | `013c60aa3881bed3063a6720429c133f4b3a93202367501d73b1c9a4637625e5` | 是 |
| `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md` | 6383 | `d49b44b48a8618eaff6b45cfa20e1f62ebcaf108c38d8955e80421e6b5ca846a` | 是 |
| `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` | 51304 | `58138960659fe5cbbdbcb309514fa415fabd6862d035324d598b4b02fce769fa` | 是 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 17700 | `894d9cfb685b57a50dc05377a1027b345035192c98dded87e0ab29d495509f34` | 是 |
| `docs/TECHNICAL_ARCHITECTURE.md` | 3998 | `9ac7698c644dff540bf230c2d48e034e069693a865b6adcfe6226e3f77c9d015` | 是 |

ZIP 覆盖了本轮实现范围中的全部 11 个变更/新增文件，没有遗漏实现、测试和文档文件。ZIP 是审查增量的集合，不包含未改动的模型、`workflow_locks.py`、数据库会话和测试夹具；这些依赖已从当前仓库核对。

## 3. 重点审查结果

| 审查项 | 结论 | 依据与限制 |
| --- | --- | --- |
| cancel 对 `draft/running/succeeded/failed` 的处理 | 基本通过 | `draft/running` 可取消；`pending/running` attempt 被取消；`succeeded/failed` attempt 保留；实例 `succeeded/failed` 返回 422；已是 `cancelled` 返回 200 且不新增 attempt。见 `workflow_step_runs.py:908-962`。 |
| 活动 attempt 取消与实例更新的事务边界 | 有条件通过 | 两次更新在同一 `workflow_write` 事务内，实例更新行数不为 1 会回滚 attempt 更新；但取消走 `_write()`，实际提交发生在 `get_db()`，晚于 HTTP 响应，见 P2-02。 |
| recover 幂等键竞争、重复 attempt、旧 attempt 终结 | 核心逻辑通过 | 先按四元组查键，再在 `_lock_execution` 的行锁内重新裁决；旧 `running` 条件更新为 `failed` 后插入新 `running`；唯一约束冲突回滚后只读回查。见 `workflow_step_runs.py:965-1116`。缺少不同键并发恢复的仓库回归，见 P2-03。 |
| 新旧 attempt 状态、键、时间戳和关联 | 通过 | 旧行 `failed/manual_recovery`、固定错误句、数据库时钟 `finished_at`/`duration_ms`；新行 `attempt_number + 1`、`trigger=retry`、新键、`running`、`started_at=clock_timestamp()`；同实例、步骤和工作区关联正确。 |
| 并发恢复、并发取消、回滚安全 | 核心逻辑通过，存在边界问题 | 行锁顺序为项目→选题→模板→实例→排序 step runs；恢复插入失败整笔回滚；取消与成功竞态只有一方提交。存在异步路由阻塞事件循环和部分竞态回归缺口，见 P2-03、P2-04。 |
| workspace 隔离和权限边界 | 通过 | 取消与恢复的服务查询、锁和执行更新都带 `workspace_id`；跨工作区为 404；归档项目和选题为 422；当前无用户/角色，不返回 403，符合合同。 |
| 前端取消按钮、请求守卫、二次确认和刷新 | 部分通过 | 仅 `draft/running` 显示按钮；确认后通过 `runAction` 的 token 防重入，并在成功后重新读取执行状态。确认取消请求正确发出。取消后节点文案错误，见 P2-05；负向/竞态前端用例不足，见 P3-01。 |
| 6D-4A 重试机制回归 | 通过 | 4A 重试函数和直接后继判定未被改写；`workflow_locks.py` 哈希未变；71 项步骤执行测试全部通过。 |
| 6D-4C 提示词读取回归 | 通过 | 提示词服务、路由和测试未改动；42 项提示词/范围测试全部通过。 |
| OI-04、OI-05 状态 | 基本通过 | OI-04 关闭证据覆盖主要取消路径；OI-05 保持“部分解决”，明确自动超时、租约、心跳和 worker 失联未完成，没有把人工恢复冒充自动恢复。OI-05 并发恢复证据仍缺不同键并发用例。 |
| 人工恢复前端按钮 | 符合合同 | 计划 2.7 明确本轮不实现恢复确认按钮；当前只有 `recoverStep` API 客户端函数，没有恢复按钮，符合已批准合同。 |
| 实现文件、测试和文档遗漏 | 无遗漏 | 本轮新增/修改文件全部包含在 ZIP 中；没有新增模型、迁移或锁模块改动；文档更新见实施报告、计划、技术架构和开放项清单。 |

## 4. 问题清单

### P0

无。

### P1

无。

### P2

#### P2-01：恢复请求体绕过 Pydantic 校验，幂等键错误码错误，非法编码返回 500

- 文件与位置：`apps/api/app/api/v1/workflow_step_runs.py:96-105,321-331,351-370`；`apps/api/app/schemas/workflow_step_run.py:29-35`。
- 现象：`_parse_recover_body` 将缺失、空串、非字符串或超过 200 字符的 `idempotency_key` 都映射为 `RecoveryNotConfirmedError`，返回 422 `recovery_not_confirmed`，提示“confirm_not_running must be true”。但合同 2.6 说 `idempotency_key` 规则与 4A 相同，4A 由 Pydantic 产生标准校验错误，`recovery_not_confirmed` 只应对应确认字段缺失或不为 `true`。此外 `reject_body_workspace_id` 和恢复路由只捕获 `json.JSONDecodeError`，非法 UTF-8 请求体会抛出 `UnicodeDecodeError`，成为 500。
- 独立探针证据：
  - `{"confirm_not_running":true}` → 422 `recovery_not_confirmed`
  - `{"idempotency_key":"","confirm_not_running":true}` → 422 `recovery_not_confirmed`
  - 201 字符键 → 422 `recovery_not_confirmed`
  - 非法 UTF-8 JSON → 500 `Internal Server Error`
- 影响：客户端无法区分“确认字段缺失”和“幂等键格式错误”；自动客户端会看到错误业务码；畸形编码可以触发未处理异常。不会修改数据库，但公共 API 合同不完整。
- 修复建议：优先直接声明 `payload: StepRunRecover`，使用 Pydantic `extra="forbid"` 和字段约束统一校验；若为了定制错误码必须手工解析，则分别对 `idempotency_key` 产生标准键校验错误，只在 `confirm_not_running` 缺失/非 `true` 时返回 `recovery_not_confirmed`，并捕获 `UnicodeDecodeError`。补路由测试覆盖缺失键、空键、超长键、非法 UTF-8 和额外字段。

#### P2-02：取消的数据库提交发生在 HTTP 响应之后，提交失败可能仍向客户端返回 200

- 文件与位置：`apps/api/app/services/workflow_step_runs.py:224-240,908-962`；`apps/api/app/api/v1/workflow_step_runs.py:334-348`；`apps/api/app/db/session.py:25-34`。
- 现象：`cancel_workflow_instance` 通过 `_write()` 执行更新，但 `_write()` 只建立/回滚事务，不调用 `session.commit()`。路由返回后，依赖 `get_db()` 才执行 `session.commit()`。在当前 FastAPI 0.168.1 的 ASGI 流程中，响应先发送，依赖退出阶段的提交异常无法再转换为 409/500；客户端可能收到 200 `cancelled`，但提交实际失败。
- 影响：正常回滚和锁超时路径是安全的，但连接中断、提交阶段故障或不确定提交时，HTTP 成功响应和数据库状态可能不一致。取消虽然可以重试，但客户端会错误地认为已成功完成。
- 修复建议：在服务或路由内于构造响应前显式提交取消事务（复用或扩展现有提交错误映射）；提交成功后再返回实例表示。增加注入提交失败的测试，断言不返回 200，并验证 attempt 和 instance 都没有部分提交。

#### P2-03：缺少不同键并发恢复及恢复/取消竞态的直接回归证据

- 文件与位置：`apps/api/tests/test_workflow_step_runs.py:2404-2413,2416-2445`；`docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md:73-81`；合同要求见 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:275-306,377-382`。
- 现象：现有 `test_recover_two_sessions_same_key_one_row` 验证的是同一把键并发时一个创建、一个回放，二者都成功；`test_recover_second_key_rejects_after_first_succeeds` 是顺序调用，不是并发。仓库没有两个不同键同时恢复时“仅一方创建、另一方 422”的双 Session/Barrier 用例，也没有恢复与取消真正并发时的两种顺序用例。实施报告第 81 行笼统写“并发恢复”，证据表述偏强。
- 影响：当前代码通过 `_lock_execution` 和“目标仍为最新 `running`”条件看起来能正确处理，但 OI-05 人工部分的关闭条件“并发恢复只有一方成功”缺少直接回归保护，未来改动容易破坏该性质而测试仍全绿。
- 修复建议：新增双 Session/Barrier 测试：
  1. `R1` 与 `R2` 同时恢复同一父行，期望一个成功、另一个 `StepRunTransitionError`，数据库只有一条新 attempt；
  2. 恢复与取消同时执行，分别覆盖取消先获锁和恢复先获锁；
  3. 恢复成功后旧 attempt 的迟到 `fail` 被拒绝（当前仅测迟到 `succeed`）；
  4. 两次取消并发只产生一个终态、不增加 attempt。

#### P2-04：恢复路由是 `async def`，在事件循环中执行同步 SQLAlchemy 与最长 2 秒的行锁等待

- 文件与位置：`apps/api/app/api/v1/workflow_step_runs.py:351-370`；`apps/api/app/services/workflow_step_runs.py:1044-1116`；`apps/api/app/services/workflow_locks.py:54-55,121-144`。
- 现象：`recover_step_run_route` 为异步路由，但在事件循环中直接调用同步的 `recover_step_run()` 及同步 SQLAlchemy Session。遇到行锁竞争时，`workflow_write` 设置的 `lock_timeout = '2s'` 会让该事件循环线程阻塞等待；连接池等待还可能更久。
- 影响：数据库层的串行化是正确的，但一个恢复请求在等待行锁时，会使同一 worker 上的其他请求（包括健康检查、取消、提示词读取和普通读取）无法及时进入事件循环，削弱并发可用性。
- 修复建议：让恢复路由使用同步 `def` 并在 FastAPI 线程池中执行，或将同步的 `recover_step_run` 调用通过 `run_in_threadpool`/`anyio.to_thread.run_sync` 移出事件循环。保留错误码映射和响应状态码逻辑，并补并发请求不阻塞其他路由的测试。

#### P2-05：取消成功后，节点列表把 `cancelled` attempt 显示成“待执行”

- 文件与位置：`apps/web/src/views/WorkflowConsoleView.vue:58-63,405-410`；后端状态映射见 `apps/api/app/services/workflow_step_runs.py:1230-1250`；测试遗漏见 `apps/web/src/workflowConsole.test.ts:476-549`。
- 现象：`stepLabel()` 只处理 `running`、`succeeded`、`failed`，其余状态一律返回“待执行”。取消后 API 返回 `latest_status: "cancelled"`，实例指标显示“已取消”，但节点行显示“写作 · 待执行”，两个状态互相矛盾。现有前端取消测试只检查实例级“已取消”和按钮消失，没有断言节点文案。
- 影响：执行控制台在最重要的取消结果页给出误导性的节点状态，操作者可能误以为节点仍等待执行。
- 修复建议：在 `stepLabel()` 中显式映射 `cancelled -> 已取消`（并按现有约定处理 `pending`），并在 Vitest 中同时断言取消后的实例状态、节点状态及不再显示可执行按钮。

### P3

#### P3-01：取消/恢复的负向、失败刷新和前端竞态测试覆盖不足

- 文件与位置：`apps/web/src/workflowConsole.test.ts:476-549`；`apps/api/tests/test_workflow_step_runs.py:2509-2598`。
- 现状：前端只测试“确认返回 true 且取消成功”的主路径，未直接覆盖用户点击取消确认框的取消分支、取消请求挂起时重复点击、409 锁超时/422 已关闭后重新加载、网络异常和离开页面后的旧响应。后端 HTTP 层只覆盖恢复 201/200/422 和取消 200/重复 200，未直接覆盖新路由的跨工作区 404、项目/选题归档 422、succeeded/failed 422、取消事务注入失败后的回滚。`recoverStep` API 客户端也没有单独测试。
- 影响：核心实现已有服务级测试或静态保护，但回归信号不如 OI-04 的主要取消用例完整；后续重构可能只破坏错误分支而不被主路径测试发现。
- 修复建议：补充上述负向和失败刷新用例；保留 `ConfirmDialog` 或浏览器原生确认的任一种可靠实现，但测试必须验证：确认框拒绝时不发请求，重复点击只发一次请求，失败后重新读取服务器状态，成功/失败通知正确。

## 5. 测试证据

### 5.1 已独立执行

所有命令均未连接工作室数据库，未执行 Alembic；后端 pytest 使用 `PYTHONDONTWRITEBYTECODE=1` 和 `-p no:cacheprovider`，测试夹具使用一次性本地 PostgreSQL 16.16 容器和随机临时数据库，结束时由夹具清理容器。

| 命令 | 结果 |
| --- | --- |
| `apps/api/.venv/bin/pytest -p no:cacheprovider tests/test_workflow_step_runs.py -q` | **71 passed**，1 条既有 StarletteTestClient 弃用警告 |
| `apps/api/.venv/bin/pytest -p no:cacheprovider tests/test_prompt_files.py tests/test_prompt_http.py tests/test_b2_scope.py -q` | **42 passed**，1 条同源弃用警告 |
| `npm test`（`apps/web`） | **3 个测试文件，44 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json`（`apps/web`） | 退出码 0 |
| `npx vue-tsc --noEmit -p tsconfig.node.json`（`apps/web`） | 退出码 0 |
| `git diff --check` | 退出码 0 |
| `apps/api/app/services/workflow_locks.py` SHA-256 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` |
| 独立 HTTP 请求体探针 | 确认缺失键/空键/超长键返回错误 `recovery_not_confirmed`；非法 UTF-8 返回 500 |

执行后工作区状态与审查开始时一致，测试没有产生新的仓库文件或修改既有代码。

### 5.2 已覆盖的关键场景

- 取消：`draft` 零活动 attempt；`running` 零活动 attempt；`pending` 和 `running` attempt 取消；重复取消 200；`succeeded`/`failed` 拒绝；取消与成功竞态只有一个终态；应用时钟快于数据库时钟时 `finished_at >= started_at`。
- 恢复：首次创建 `running`/`retry` 后继、旧行 `failed/manual_recovery`、固定错误消息、同键重放 200、父键冲突 409、第二把键顺序恢复被拒绝 422、同键双 Session 只留一条、插入失败整体回滚、迟到旧成功被拒绝、取消后重放/新键拒绝、跨工作区和归档拒绝。
- 4A 回归：直接后继规则、旧 attempt 迟到成功/失败、双 Session 重试、约束名区分、`40001`、回滚和锁超时测试均在本次 71 项中保留并通过。
- 4C 回归：提示词可信根、祖先符号链接、FD 关闭、HTTP 读取、路径穿越和长路径用例通过。

### 5.3 尚未覆盖或证据不足

1. 不同键双 Session 并发恢复（一个成功、一个 422）的直接断言。
2. 恢复与取消、两次取消、取消与恢复真正并发的双 Session/Barrier 用例。
3. 恢复后旧 attempt 的迟到 `fail` 被拒绝；现有 4B 用例只直接覆盖旧 `succeed`。
4. 取消在实例更新失败、提交失败和不确定提交时的 HTTP 级断言。
5. 新路由的跨工作区 404、归档 422、succeeded/failed 422 的 HTTP 全链路断言。
6. 前端取消确认框拒绝、重复点击 guard、409/422/网络失败后刷新、路由切换后的陈旧响应。
7. `recoverStep` 客户端函数的单独契约测试；恢复按钮本身按合同不实现。

## 6. OI-04、OI-05 与自动超时边界

- **OI-04：关闭结论基本充分。** `draft/running` 取消、活动 attempt 传播、已成功步骤保留、重复取消、成功/取消竞态和服务路由均已有代码和测试证据。建议在补充 P2-03 的取消/恢复竞态后保持关闭。
- **OI-05：保持部分解决是正确的。** 人工恢复已实现并覆盖同事务终态化、回滚、同键重放和迟到旧结果；自动超时、租约、心跳、进程崩溃检测和 worker 失联没有实现，文档明确保留了这一边界，没有把自动恢复标成完成。不同键并发恢复缺少直接并发回归，因此其人工部分证据应补强后再进入正式验收。

## 7. 正式验收建议

**当前不建议无条件正式验收 6D-4B。**

建议的验收停止条件：

1. 修复 P2-01，使恢复请求体使用一致的校验和错误码，非法编码不再返回 500。
2. 修复 P2-02，使取消在返回 200 前完成提交并正确处理提交错误。
3. 修复 P2-04，避免恢复路由的同步数据库调用阻塞事件循环。
4. 修复 P2-05，使取消后的节点文案与实例状态一致。
5. 补齐 P2-03 的不同键并发恢复和恢复/取消竞态回归，重新运行 71 项后端测试、42 项提示词/范围测试、44 项前端测试和两套 TypeScript 检查。

P3-01 可与上述整改一并完成；完成后本审查建议将 6D-4B 结论更新为通过并进入正式验收，OI-05 仍保持“部分解决”，直到自动恢复/租约/心跳完成单独的架构决策和迁移审查。
