# 6D-4B「工作流人工取消与人工恢复」整改第二轮独立审查报告

审查日期：2026-12-21。审查角色：独立代码审查。

审查基线：`168b3a3f1c97732cc7b974ce615d5cbdcf0a441d`（`main`，已含 6D-4A/4C）。

审查材料：整改后的 `ai-media-studio-6D-4B-review.zip`，并结合当前仓库实际代码、测试、上一轮审查报告和架构合同逐项核对。审查期间未修改既有业务代码、测试或文档，未执行 Alembic，未连接工作室数据库，未执行 Git add/commit/push，未删除、移动或覆盖任何既有文件；仅新增本报告。

## 1. 总体结论

**总体结论：通过。**

上一轮 P2-01 至 P2-05 已全部实质修复，没有发现 6D-4B 整改引入新的 P0、P1 或 P2 问题。新增的严格布尔校验、取消事务提交、不同键并发恢复、恢复与取消并发、同步路由及 P3 回归测试均有效，不是仅验证表面调用。

6D-4A 重试机制、6D-4C 提示词读取、锁模块和数据库结构未出现回归。建议正式验收 6D-4B。

剩余事项仅为非阻断的 P3 文案/文档一致性问题、已登记且非本批引入的 OI-51，以及按原合同继续开放的 OI-05 自动超时/租约/心跳部分。

## 2. ZIP 完整性、成员清单与工作区一致性

### 2.1 压缩包整体校验

- 实际 SHA-256：`911d8e89dc013cf19004b5643e77439805633b36d7c4e9698784ed546a951146`
- 给定 SHA-256：`911d8e89dc013cf19004b5643e77439805633b36d7c4e9698784ed546a951146`
- 结果：**一致**。
- `unzip -t ai-media-studio-6D-4B-review.zip`：`No errors detected in compressed data`。
- 成员数：12 个，全部为普通文件；无重复名称、绝对路径、`..` 路径穿越或反斜杠路径。
- ZIP 内没有单独的 `MANIFEST` / `CHECKSUMS` 文件，因此逐成员计算 SHA-256 并与当前工作区比对。

### 2.2 成员逐项校验

12 个成员与当前工作区文件逐字节一致。

| ZIP 成员 | 字节数 | CRC32 | SHA-256 | 与工作区一致 |
| --- | ---: | --- | --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | 43443 | `74f498ba` | `5357a2a9a6ec6a048b37a38063d42db8164a04513dc22e47f794f8884fa9d609` | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 14804 | `f8e4c5f7` | `2cdca92228e088562e211fad75e8bf22d502eef49c0605a93699547ae9241c62` | 是 |
| `apps/api/app/schemas/workflow_step_run.py` | 3617 | `5726e99b` | `ad8c35877d5982d9e94df455474ddb61e357570ca863b42eeea7c1ee37da0b33` | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 122241 | `ebafed9c` | `8732e5a3dd2d8f1d1c1c22d312041528ceda109469e4728dd445d8c899856286` | 是 |
| `apps/web/src/api/workflows.ts` | 5795 | `7a281617` | `66cf0ace84a296e97a11f5d67bcd1165fb1ac377f10d342aa2bdf092fe6ef126` | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 18786 | `900825d4` | `59c31d373e107d8ec05f3a2c50dd6ab64a49e2edd707dd290aff1502bc336344` | 是 |
| `apps/web/src/workflowConsole.test.ts` | 26246 | `01400643` | `4433cdbc65753438bfe9f1d05a0990fc6accd32253556a5539c2e0b2c3d93203` | 是 |
| `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md` | 10752 | `ae6f78a3` | `c36d34e76fe2393c86d775eba754f379dc6ddf8bfc504ffa82ddde42bbdcc2db` | 是 |
| `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` | 51304 | `b53f77fa` | `58138960659fe5cbbdbcb309514fa415fabd6862d035324d598b4b02fce769fa` | 是 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 18911 | `f4bccb34` | `4e6c0123a4eea4c2a7a88462bb5a7ba423968b4866eacd2af24e66b955c8adf8` | 是 |
| `docs/architecture/6D-4B_INDEPENDENT_REVIEW.md` | 19669 | `ef361605` | `4c3b9ece518b1aa7f0911bf565c700cc5c8023f6b12140e83de61fa22a288a6d` | 是 |
| `docs/TECHNICAL_ARCHITECTURE.md` | 3998 | `96edb00e` | `9ac7698c644dff540bf230c2d48e034e069693a865b6adcfe6226e3f77c9d015` | 是 |

与上一轮 ZIP 相比，本轮实际修改了服务、路由、schema、后端测试、前端视图、前端测试、实施报告和开放项清单；`workflows.ts`、合同计划、技术架构和锁模块未变。ZIP 覆盖了本轮实现、测试和文档范围，没有遗漏必要文件。

## 3. 上一轮 P2-01 至 P2-05 复核

| 上一轮问题 | 复核结论 | 代码与独立验证证据 |
| --- | --- | --- |
| P2-01 恢复请求体验证和错误码 | **已修复** | `apps/api/app/api/v1/workflow_step_runs.py:98-107,323-353` 使用 `StepRunRecover` 解析；`apps/api/app/schemas/workflow_step_run.py:29-42` 使用 `StrictBool`。缺失/空/超长/非字符串键返回标准 422 校验详情；确认缺失、`false`、`1`、`0`、字符串或 `null` 返回 `recovery_not_confirmed`；额外字段返回 `recovery_message_not_allowed`；畸形 JSON 和非法 UTF-8 返回 422 `json_invalid`。`test_recover_route_body_validation` 和独立探针均验证，数据库行不变。 |
| P2-02 取消提交时机 | **已修复** | `apps/api/app/services/workflow_step_runs.py:934-957` 在返回前调用 `_commit_write`，提交成功后再重载实例；提交阶段 `40001` 在确认回滚后映射为 409，未知提交结果返回 500。`test_cancel_commits_before_returning` 验证返回后无活动事务；两类提交失败测试验证旧行仍为 `running`；HTTP 测试验证失败不返回 200。 |
| P2-03 不同键并发恢复和恢复/取消竞态 | **已修复** | `apps/api/tests/test_workflow_step_runs.py:2603-2771` 用真实 PostgreSQL、双 Session、Barrier/Event 和确定顺序锁持有，覆盖不同键并发、第一方持锁时第二方真实等待、取消先赢、恢复先赢、双取消以及迟到旧失败。断言最终尝试数、状态、键、活动数和实例状态。`test_recover_route_runs_off_the_event_loop` 还验证锁等待期间健康检查可响应。 |
| P2-04 恢复路由阻塞事件循环 | **已修复** | `apps/api/app/api/v1/workflow_step_runs.py:373-387` 的 `recover_step_run_route` 为同步 `def`；只有读取请求体的 `reject_body_workspace_id` 和 `recover_payload` 是异步依赖，不执行数据库工作。同步服务和最长 2 秒行锁等待在 FastAPI 线程池执行。独立检查确认路由不是协程函数；并发健康检查用例通过。 |
| P2-05 取消后的节点状态文案 | **已修复** | `apps/web/src/views/WorkflowConsoleView.vue:58-66` 显式映射 `cancelled → 已取消`、`pending → 待执行`，取消实例中没有 attempt 的步骤显示“未执行”。`apps/web/src/workflowConsole.test.ts:618-637` 断言取消节点、未执行步骤和运行中空步骤的准确文本。 |

## 4. 重点专项复核

### 4.1 严格布尔校验

`StepRunRecover.confirm_not_running` 使用 Pydantic `StrictBool`，随后由字段校验器只接受 `True`。独立矩阵验证结果：

- 接受：JSON `true` / Python `True`。
- 拒绝：`false`、`1`、`0`、`1.0`、`"true"`、`"false"`、`null`、列表、对象。

HTTP 层只有 JSON `true` 能进入恢复依赖；其余值统一得到 422 `recovery_not_confirmed`。这修复了 `Literal[True]` 可能接受整数 `1` 的隐式类型转换风险。

### 4.2 取消事务边界与提交失败

- attempt 取消与实例取消仍在同一个 `_write` 事务内。
- 实例更新行数不是 1 时，`_write` 回滚整个事务。
- 正常路径由 `cancel_workflow_instance` 主动提交，提交成功后再读回实例；HTTP 200 不再依赖响应后的 `get_db()` 提交。
- `40001` 进入 `_SerializationFailure` 分支，仅在 `_rollback_confirmed()` 成功后转为 `SerializationConflictError`；无法确认回滚时转为 `UncertainCommitError`。
- 非 `40001` 的提交异常映射为 `UncertainCommitError`，路由返回 500，且事务尝试回滚。
- 测试同时覆盖服务层返回后的 `in_transaction() == False`、提交失败时 attempt/instance 均保持 `running`、以及 HTTP 不为 200。

### 4.3 并发恢复和取消

并发测试具有实质约束：

- `_race()` 使用 Barrier 让两个 Session 同时进入操作；
- `_ordered()` 在第一个线程拿到 `_lock_execution` 全部锁后暂停，启动第二个线程并断言其确实仍在等待，再释放锁，能证明不是顺序调用；
- 不同键恢复最终仅保留一个 `failed` 父行和一个 `running` 后继；
- 取消先提交时恢复得到 `WorkflowInstanceClosedError`，不插入新 attempt；
- 恢复先提交时取消关闭新 `running` attempt，旧 `failed/manual_recovery` 行保持不动；
- 双取消均返回已取消状态，只保留一行；
- 恢复后旧 attempt 的迟到成功和迟到失败都被拒绝。

### 4.4 同步路由与事件循环

`recover_step_run_route` 已为同步函数。依赖中的 JSON/Pydantic 解析在事件循环中完成，数据库事务和行锁等待在 FastAPI 线程池运行。`/api/v1/health` 也是同步路由；在另一线程持有项目锁、恢复请求阻塞时，健康检查在 1 秒内返回，测试能够真实区分同步线程池和事件循环阻塞两种行为。

### 4.5 P3 测试有效性

本轮新增测试检查的是实际行为，不是只断言函数被调用：

- 确认框拒绝后请求方法列表中没有 POST；
- 连续三次触发取消按钮时只发出一次 POST，并由受控 Promise 保证第一次请求仍未完成；
- 409、422 和网络失败后断言提示文本、GET 次数增加和服务器状态刷新；
- `recoverStep` 实际发送的 URL、方法、精确请求体以及 `ApiError` 映射；
- 后端负向矩阵覆盖不存在、跨工作区、`succeeded`、`failed`、归档项目和归档选题，并断言数据库状态不变。

## 5. 剩余问题

### P0

无。

### P1

本轮未引入 P1。按原合同继续开放的 OI-05 自动部分（自动超时、租约、心跳、worker 失联）仍为开放项，不属于 6D-4B 人工恢复缺陷。

### P2

本轮未引入 P2。

**非本批遗留 P2：OI-51。** `prompt_files` 以及 `artifact_versions`、`workflow_instances`、`workflow_definitions`、`content_ideas`、`assets`、`executions`、`tasks` 的手工请求体解析仍只捕获 `json.JSONDecodeError`，非法 UTF-8 请求体在未先被其他校验拦截时可能成为 500。该问题在 6D-4B 整改前已存在，不影响执行路由的本轮修复，已登记于 `docs/architecture/6D-3_OPEN_ITEMS.md:41`。它不阻塞 6D-4B 验收，但应继续保留为开放项。

### P3

#### P3-R2-01：取消遇到提交阶段序列化冲突时，后端错误文案仍写“retry”，实施报告中的错误码名称也不一致

- 位置：`apps/api/app/api/v1/workflow_step_runs.py:202-203`；`docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md:128`。
- 证据：代码把 `SerializationConflictError` 映射为 HTTP 409，`code = serialization_failure`，`message = "The retry could not be committed."`；实施报告写的是 409 `serialization_conflict`。
- 影响：只影响取消接口极少数 40001 场景的错误码命名和错误文案，不影响回滚、状态或 HTTP 状态码。
- 建议：统一为实际使用的 `serialization_failure`，并把取消路径文案改成不限定“retry”的提交冲突描述；同步修正实施报告。

#### P3-R2-02：取消实例遇到通用 409 时，控制台文案仍描述为节点领取冲突（OI-52）

- 位置：`apps/web/src/views/WorkflowConsoleView.vue:226-230`；`apps/web/src/workflowConsole.test.ts:684-724`；`docs/architecture/6D-3_OPEN_ITEMS.md:49`。
- 证据：所有操作共用「节点正在被其他操作领取，已重新读取服务器状态。」取消遇到 `lock_timeout` 或其他 409 时文案不准确。新增测试验证了该通用文案和重新读取行为。
- 影响：只影响提示准确性，数据和状态刷新正确，已登记为 OI-52。
- 建议：按操作目标区分 409 文案，例如取消实例显示“取消时发生并发冲突或锁超时，已重新读取服务器状态。”

## 6. 测试与回归证据

### 6.1 已独立执行

所有后端 pytest 均使用 `PYTHONDONTWRITEBYTECODE=1` 和 `-p no:cacheprovider`。真实 PostgreSQL 测试通过 `apps/api/tests/conftest.py` 启动一次性本地 PostgreSQL 16.16 容器、随机高位端口和临时 `wf6d3b_` 数据库，结束时由夹具清理，不使用 Alembic，不连接工作室数据库。

| 命令 | 结果 |
| --- | --- |
| `.venv/bin/pytest -p no:cacheprovider tests/test_workflow_step_runs.py -q` | **84 passed**，1 条既有 Starlette/httpx 弃用警告 |
| `.venv/bin/pytest -p no:cacheprovider tests/test_prompt_files.py tests/test_prompt_http.py tests/test_b2_scope.py -q` | **42 passed**，1 条同源警告 |
| `npm test`（`apps/web`） | **3 个测试文件，53 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` | 退出码 0 |
| `npx vue-tsc --noEmit -p tsconfig.node.json` | 退出码 0 |
| `git diff --check` | 退出码 0 |
| `apps/api/app/services/workflow_locks.py` SHA-256 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，未变 |
| 独立 StrictBool 矩阵和 HTTP 探针 | 只有 `true` 被接受；其余值均返回 422，数据库不读写；缺失/空/超长键为结构校验错误，非法 UTF-8 为 422 `json_invalid` |

### 6.2 6D-4A 与 6D-4C 回归结论

- **6D-4A：通过。** 84 项 `test_workflow_step_runs.py` 全部通过，包含重试直接后继、同键/不同键并发、旧 attempt 迟到结果、约束名区分、`40001`、事务回滚和锁超时。4A 重试主体未改写。
- **6D-4C：通过。** 提示词服务、路由、测试和锁模块均未修改；42 项提示词/范围测试全部通过。OI-51 是既有的跨路由异常编码覆盖缺口，不是 6D-4C 功能回归。
- **锁模块：通过。** `workflow_locks.py` 未改，SHA-256 与基线一致；没有新增模型或 Alembic 迁移。

## 7. 正式验收建议

**结论：通过。建议正式验收 6D-4B。**

上一轮全部 P2 已关闭，当前 6D-4B 范围内没有剩余 P0/P1/P2。P3-R2-01、P3-R2-02 可在验收后作为小修处理；OI-51 继续保持开放，OI-05 仍保持“部分解决”，直到自动超时、租约、心跳和 worker 失联完成独立架构决策与迁移审查。
