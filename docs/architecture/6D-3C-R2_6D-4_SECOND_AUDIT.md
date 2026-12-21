# 6D-3C-R2 / 6D-4 第二轮独立准入审查

日期：2026-12-18。  
角色：独立代码审查员、数据库并发审查员、安全架构审查员。  
结论日期基线：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`，分支 `main`。

本次只审查，没有修改业务代码、迁移、已有文档或 ZIP，没有提交 Git。审查发现只记录在本文。

## 1. 审查基线和 Git 状态

开始审查时的 HEAD 与任务给定基线一致：

```text
b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43
```

HEAD 一致，因此继续审查。开始审查时：

- 分支：`main`。
- 暂存区：为空，`git diff --cached --name-status` 无输出。
- 已跟踪未暂存修改：11 个前端文件，统计为 `11 files changed, 456 insertions(+), 133 deletions(-)`。
- `apps/api`、`workflow_locks.py`、Alembic 迁移和既有已跟踪文档没有 diff。
- 未跟踪项共 17 项：9 个 ZIP、2 个前端新文件、6 个文档/报告文件。

已跟踪修改文件：

```text
apps/web/src/api/workflows.ts
apps/web/src/state/projects.ts
apps/web/src/views/ArtifactsView.vue
apps/web/src/views/AssetsView.vue
apps/web/src/views/DashboardView.vue
apps/web/src/views/IdeasView.vue
apps/web/src/views/ReviewsView.vue
apps/web/src/views/SettingsView.vue
apps/web/src/views/WorkflowConsoleView.vue
apps/web/src/views/WorkflowListView.vue
apps/web/src/workflowConsole.test.ts
```

审查开始时的未跟踪文件：

```text
apps/web/src/staleResponse.test.ts
apps/web/src/state/requestGuard.ts
docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md
docs/architecture/6D-3C_FRONTEND_RACE_FIX_R2_REPORT.md
docs/architecture/6D-3_6D-4_INDEPENDENT_AUDIT.md
docs/architecture/6D-3_FINAL_ACCEPTANCE_REPORT.md
docs/architecture/6D-3_OPEN_ITEMS.md
docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md
```

审查前的 9 个 ZIP 及 SHA-256：

| ZIP | SHA-256 |
| --- | --- |
| `ai-media-studio-6D-3A-review.zip` | `a3164201d88d5d63b378db4d2258093856dafa2d0a4872343d8e0113cbd04895` |
| `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` | `0dac5cc0fcb79ec8cac5b54522d3080990ee4367c49610259a00415d438d7c01` |
| `ai-media-studio-6D-3B-B1-R1-review.zip` | `a2964489f891dd4fad32a20b871531f974e4698f5d25587a9094491661760df8` |
| `ai-media-studio-6D-3B-B1-review.zip` | `608a67cadd862e75a6e854f29d120855e68a652ab710174731e115ef22d026c8` |
| `ai-media-studio-6D-3B-B2-1-review.zip` | `a5ea098437a382f3f1dbbb98ec429903108008178cfd63bf7387637a627f615a` |
| `ai-media-studio-6D-3B-B2-2-review.zip` | `aea532fdad8314f3177ef565089f70d121784646acb71c93dcd0f7bbecb070d2` |
| `ai-media-studio-6D-3B-B2-3-review.zip` | `cddfe307697e2e16627b370f7a9b8189153e605aa2acdf3b9a621a2a9acf4500` |
| `ai-media-studio-6D-3C-review.zip` | `510130df3249b0c4c3d6f0fa14f7100a7c0462e30e81648befa97757b84ac745` |
| `ai-media-studio-6D-3C-R2-4D-design-review.zip`（本轮 ZIP） | `6eef3e19d2c4c51fce751b20eb2bd662b8abbe7d81aaa085078a308164c664f6` |

审查过程没有执行 commit、reset、clean、checkout、restore、stash，没有连接工作室数据库，没有运行真实模型、Agent 或视频生产，没有运行会覆盖 `apps/web/dist/` 的生产构建。

## 2. 实际审查文件清单

前端实现和测试：

```text
apps/web/src/state/requestGuard.ts
apps/web/src/state/projects.ts
apps/web/src/api/workflows.ts
apps/web/src/views/WorkflowConsoleView.vue
apps/web/src/views/WorkflowListView.vue
apps/web/src/views/DashboardView.vue
apps/web/src/views/ArtifactsView.vue
apps/web/src/views/ReviewsView.vue
apps/web/src/views/IdeasView.vue
apps/web/src/views/AssetsView.vue
apps/web/src/views/SettingsView.vue
apps/web/src/staleResponse.test.ts
apps/web/src/workflowConsole.test.ts
apps/web/src/home.test.ts
```

设计与验收依据：

```text
docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md
docs/architecture/6D-3C_FRONTEND_RACE_FIX_R2_REPORT.md
docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md
docs/architecture/6D-3_OPEN_ITEMS.md
docs/architecture/6D-3_6D-4_INDEPENDENT_AUDIT.md
```

后端和数据库对照：

```text
apps/api/app/services/workflow_step_runs.py
apps/api/app/api/v1/workflow_step_runs.py
apps/api/app/models/workflow_step_run.py
apps/api/app/models/content_checks.py
apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py
apps/api/app/services/workflow_locks.py
apps/api/app/db/session.py
apps/api/app/services/prompt_files.py
apps/api/app/main.py
apps/api/app/api/deps.py
apps/api/app/bootstrap/local_workspace.py
apps/api/app/core/config.py
apps/api/tests/test_workflow_step_runs.py
apps/api/tests/test_prompt_files.py
apps/api/tests/conftest.py
```

## 3. 前端 R2 独立验收

### 3.1 必查事项逐项结论

| # | 必查事项 | 结论 | 证据与判断 |
| --- | --- | --- | --- |
| 1 | 使用后端真实 `project_id` | 通过 | `apps/web/src/api/workflows.ts:71-85` 为 `ExecutionView` 增加 `project_id`；`WorkflowConsoleView.vue:108-111,141-149` 用后端返回值和当前项目、路由实例同时核对，不靠前端推导。 |
| 2 | 项目切换后旧实例立即失效 | 通过 | `WorkflowConsoleView.vue:108-111` 的 `canOperate` 随 `projectId` 立即变为 false；`:122-131,313-316` 清除执行视图、成果、审核和按钮 busy。 |
| 3 | 各操作同时验证项目和实例归属 | 通过 | `WorkflowConsoleView.vue:113-120,177-201,203-300` 捕获 `project + instance + run/artifact/step id`，调用前、成功、失败和 `finally` 都检查 `actionGuard + project + instance + execution`。 |
| 4 | 可直接调用处理函数绕过按钮禁用 | 通过 | `claim/begin/succeed/fail/retry/submit/decide/saveNext` 在进入 `runAction` 前执行 `operableNow`，`runAction` 自身再次检查 busy、mounted 和实体归属；不能仅靠按钮 disabled 绕过。 |
| 5 | 旧请求迟到成功、失败、`finally` 不污染新项目 | **部分通过** | 详情加载、操作失败和 `finally` 守卫正确；但控制台动作的成功闭包在 `runAction` 的守卫检查之前直接清空 `nextBodies`、`reviewComments`、`resultText`、`failureText`，可污染新上下文或卸载后的状态。见 `SEC-R2-01`。 |
| 6 | 成果提交、审核、选题归档、素材归档旧失败不回写新上下文 | 通过 | `ArtifactsView.vue:67-73,205-224`、`ReviewsView.vue:44-49,124-147`、`IdeasView.vue:52-58,162-204`、`AssetsView.vue:79-84,125-144` 均在通知、刷新、改页码前核对项目与实体。 |
| 7 | 不同实体数据守卫正确隔离 | 通过 | `pageGuard`、`artifactGuard/detailGuard/reviewGuard`、`actionGuard` 分开；成果、选题、素材和审核分别使用实体 id 校验，没有用一个页面级代际代替实体归属。 |
| 8 | 组件卸载后不再写状态 | **部分通过** | 守卫通过 `onScopeDispose` 置为 disposed，加载、catch 和 `finally` 不会回写；控制台动作闭包在 `await` 后、外层守卫检查前仍会写表单 ref，见 `SEC-R2-01`。 |
| 9 | 对已发服务端写操作的描述准确 | 通过 | `docs/architecture/6D-3C_FRONTEND_RACE_FIX_R2_REPORT.md:13` 明确说明没有取消接口，只丢弃旧响应，不撤销已发出的服务端写入。 |
| 10 | OI-41 保持部分解决 | 通过 | `docs/architecture/6D-3_OPEN_ITEMS.md:51` 和 R2 报告 `:75,84` 都保持“部分解决”，没有把设置页健康检查标为已解决。 |

### 3.2 已验证的积极结论

- `WorkflowConsoleView` 不再只依赖路由 `instanceId`；从项目 A 切到 B 后，即使旧实例详情迟到，也会被 `samePlace` 和 `project_id/instance_id` 双重拒绝。
- 所有点击动作都使用发起时捕获的 run/artifact/step id，旧失败不会改去操作新选中的实体。
- 成果、审核、选题和素材动作的成功、失败、`finally` 都通过独立 `actionGuard` 判断；旧 `finally` 不会清掉新动作的 busy。
- 已发出的写请求没有被描述成可撤销；文档口径正确。

### 3.3 未闭合点

`WorkflowConsoleView.vue` 中 `saveNext`、`decide`、`succeed`、`fail` 把请求后的共享 ref 清理放在传给 `runAction` 的异步闭包内。`runAction` 只有在闭包返回后才检查 `actionGuard`。因此：

1. 旧实例的 `succeed` 请求迟到成功后，会先执行 `resultText.value = ""`，再被外层守卫丢弃；若用户已切换项目/实例并输入新结果，旧响应会清空新输入。
2. `fail` 的 `failureText` 同样跨实例共享，会被旧成功清空。
3. `saveNext` 和 `decide` 在组件卸载或项目切换后仍会写 `nextBodies` / `reviewComments` 旧键；虽然当前页面不再显示旧键，但仍违反“卸载后不再写状态”。

这是本轮 R2 未覆盖的历史闭包问题，不是新引入的跨项目服务端写入。服务端操作已经发生，前端只能丢弃响应。

### 3.4 前端 R2 结论

**有条件通过。** 核心跨项目/跨实体竞态已经修复，旧操作不会再错误地通知或刷新新实体；但在 `SEC-R2-01` 修复并补充“迟到成功 + 切换项目/实例/卸载”用例前，不能宣称“旧成功不会污染新上下文”或把 R2 竞态完全关闭。该问题不阻断 6D-4 后端编码。

## 4. 29 项测试的实际覆盖判断

本次实际执行：

```text
cd apps/web && npm test -- --reporter=verbose
```

结果：**3 个测试文件，29 项全部通过**。

| 文件 | 数量 | 实际内容 |
| --- | --- | --- |
| `home.test.ts` | 4 | 本地 API 基址；首页读取真实项目/实例且无模拟任务；空素材列表不伪造文件；设置页无供应商配置。 |
| `workflowConsole.test.ts` | 8 | 实例空态；API 错误与实例列表；领取→开始→成功及刷新后服务端状态；失败与 409 提示；404；成果提交与审核冲突；步骤版本链隔离；并发第二次点击只发一次领取。 |
| `staleResponse.test.ts` | 17 | 8 项原有守卫/加载竞态断言，加 9 项 R2 可控 Promise 用例；详见下表。 |

R2 报告写“保留原先 8 项，并新增”后列了 10 条，但其中第 10 条是第 5、6、7 项中的额外交付断言，不是独立测试。当前实际是原先 8 项加新增 9 项，共 17 项；加上 `home.test.ts` 4 项、`workflowConsole.test.ts` 8 项，合计 29 项。这个文字计数问题列为 `SEC-R2-03`（P3），不改变 29 项通过的事实。

### 4.1 指定竞态证据核对

| 必须确认的测试证据 | 实际位置 | 是否真正执行竞态时序 |
| --- | --- | --- |
| 旧项目迟到成功 | `staleResponse.test.ts:167-207`（首页成果统计）、`:467-481`（控制台详情） | 是。挂载真实页面，使用 Deferred Promise，先加载新项目再解决旧请求。 |
| 旧项目迟到失败 | `:209-251`、`:483-493` | 是。先让新项目成功，再拒绝旧请求，检查旧错误不写入。 |
| 工作流控制台切换后按钮失效 | `:495-503` | 是。真实切换项目选择器，确认旧“领取”消失。 |
| 旧成果提交失败 | `:505-543` | 是。旧提交挂起，改选成果乙，再让旧提交失败；断言成果乙保留、无旧通知、无额外刷新。 |
| 旧审核失败 | `:545-584` | 是。旧审核挂起，切到审核乙，再让旧 POST 失败；断言未向乙发审核请求、列表不刷新。 |
| 旧选题归档失败 | `:586-597` | 是。旧归档挂起，选择选题乙，再让旧归档失败；断言乙仍在、归档只打到甲、无刷新。 |
| 旧素材归档失败 | `:599-641` | 是。旧素材归档挂起，选择素材乙，再失败；断言乙保持、未归档乙、无刷新。 |
| 旧 `finally` 不关闭新 loading | `:643-657` | 是。旧归档失败与新归档挂起交错，检查新归档按钮仍禁用。 |
| 组件卸载 | `:142-165` 直接守卫探针；`:397-417` 首页卸载；`:659-668` 控制台详情卸载 | 是；但只覆盖详情/加载请求，没有覆盖控制台动作请求在途中卸载。 |
| 旧操作不作用于新实体 | `:505-584,586-641` | 是。审核、选题、素材测试检查旧 POST 目标，确保没有向新实体提交。 |

这些竞态用例不是只检查静态函数或 mock 调用次数：它们实际挂载组件、操作 DOM 选择器/按钮，并控制 Promise 解决顺序。唯一较直接的是 `:142-165` 的 `createRequestGuard` 卸载探针，但另外还有真实控制台卸载用例补足。

### 4.2 测试缺口

- 设置页健康检查没有独立的迟到成功、迟到失败和卸载用例；`home.test.ts:95-102` 只检查设置页不展示供应商配置。
- 控制台没有“动作已发出、项目切换后动作迟到成功”或“动作在途中卸载”的用例；`SEC-R2-01` 正是该缺口对应的真实代码路径。
- 其他列表/详情在迟到成功后仍可能回写旧通知或旧选中项的路径，报告已承认为未逐页点验，不应继续扩大成已验证结论。

设置页缺口风险等级：**P2，非阻断**。健康检查是只读请求，缺失测试可能导致旧状态/旧错误短暂显示或 spinner 状态判断回归，但不产生跨项目业务写入或数据损坏。`OI-41` 保持“部分解决”是正确的。

## 5. 4A 幂等重试设计审查

### 5.1 键归属、作用域和数据库约束

当前数据库已经具备：

- `apps/api/app/models/workflow_step_run.py:52-65`：
  - `uq_workflow_step_runs_attempt`：`workspace_id + workflow_instance_id + workflow_step_id + attempt_number`。
  - `uq_workflow_step_runs_idempotency`：`workspace_id + workflow_instance_id + workflow_step_id + idempotency_key`。
- `apps/api/app/models/workflow_step_run.py:89-96`：部分唯一索引 `uq_workflow_step_runs_one_active`，约束同一步骤的 `pending/running` 活动行。
- 迁移定义在 `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py:141-142,146`，与模型一致。

计划的四元组作用域与现有唯一约束完全一致。键的归属是一行 attempt，而不是“同一步骤任意行”。现有唯一约束足以阻止同一作用域出现第二把相同键；4A 不需要新迁移、不需要补唯一索引，也不需要新增 `parent_attempt_id`。

### 5.2 合同表核对

| 情况 | 4A 计划规定 | 判断 |
| --- | --- | --- |
| 复用父行自己或更早/跳跃 attempt 的键 | 409 `workflow_step_run_conflict`，不插入 | 正确。直接后继规则排除旧行、更早行和 `attempt_number > parent + 1`。 |
| 新键首次创建直接后继 | 201，`attempt_number = parent + 1`、`trigger = retry`、`status = pending` | 正确。实例若为 `failed` 在同一事务回到 `running`。 |
| 同一新键再次重放 | 200，返回该键原 attempt，id 不变 | 正确。 |
| 同一步骤其他键的 attempt | 不得作为当前键回放 | 正确。存在其他键行时按状态返回 409 或 422，绝不返回那一行。 |
| 同键并发 | 最终只有一个 attempt；成功回放指向同一行；锁超时为 409 | 基本正确，但需明确“超时请求不是成功回放”和回放状态优先级，见 5.3 和 `SEC-4A-01`。 |
| 不同键并发 | 不产生错误 attempt 或孤儿记录 | 正确。实例锁串行化；后到请求看到最新行已变化，返回 422。 |
| 锁等待超过 2 秒 | 409 `lock_timeout`，不补偿读取；客户端可用同一键重试 | 正确。`workflow_locks.py:54-55` 固定 2 秒，`services/workflow_step_runs.py:169-172` 和 `api/v1/workflow_step_runs.py:166-167` 映射为独立 `lock_timeout`。 |

### 5.3 高风险事务时序

设父行是 attempt 1，状态 `failed`，键 `K1`。

#### 同键首次创建与重放交错

1. A 请求 `POST /workflow-step-runs/{attempt1}/retry`，键 `K`，取得 project/idea/definition/instance/step-run 锁。
2. 重放请求 C 也带 `K`，在 A 持有的项目或实例行锁上等待。
3. A 按四元组查不到 `K`，确认最新行仍是失败的 attempt 1，插入 attempt 2（`K`、`retry`、`pending`）并提交，返回 201。
4. C 获得锁后查 `K`，命中的 attempt 2 同时满足同一步骤、`attempt_number = parent + 1`、`trigger = retry`，返回 200 和同一个 attempt id，不插入第二行。
5. 如果 A 持锁超过 2 秒，C 在进入补偿读取前得到 `55P03`，回滚并返回 409 `lock_timeout`；客户端重试后可得到 200。这个 409 不是“成功回放”，不应计入“所有成功回放”。

#### 不同键与唯一约束补偿交错

1. A 用 `K`，B 用 `K2`，都指向父行 attempt 1。
2. 正常路径下双方都经过 `_lock_execution`，B 在 A 提交前等待；A 提交 attempt 2 后，B 看到 `K2` 不存在且最新行已不是 attempt 1，返回 422，不插入。
3. 如果某条异常路径绕过了应用层串行化，A 先提交 `K`，B 的插入触发唯一约束。B 的当前 PostgreSQL 事务已经失败，不能在原事务里查询；必须先回滚。
4. B 新开只读事务，按四元组查 `K2`：查不到，返回 409；不得返回 `K` 的 attempt 2。若 B 自己也使用 `K`，新事务读到 A 的直接后继，才可返回 200。
5. 若 A 实际回滚，B 的插入可在约束解除后成功并返回 201；若 B 因锁超时先返回 409，则没有插入，也没有孤儿记录。

当前 `_write`（`services/workflow_step_runs.py:156-172`）会在 `workflow_write` 内把三类 `IntegrityError` 映射为 `StepRunConflictError`。实现 4A 时必须把“唯一键冲突后的新事务补偿读取”放在 `workflow_write` 回滚之外，不能在已失败事务中继续查询；计划第 1.4 节已经写出该顺序。

### 5.4 隔离级别和 API 合同

- `apps/api/app/db/session.py:11-15` 的 engine 没有显式设置隔离级别，PostgreSQL 默认是 `READ COMMITTED`。在该隔离级别下，回滚后新开的事务能看到获胜事务已提交的行，设计成立。
- 如果未来部署改成 `REPEATABLE READ` 或 `SERIALIZABLE`，锁等待或并发写入可能以 `40001` 串行化失败返回。目前 `_write` 只映射 `55P03`，`_map_write` 没有 `40001` 分支。当前基线不受影响，但设计应把 `READ COMMITTED` 写成前提，或把 `40001` 映射为可重试冲突并补测试。
- 响应体继续使用现有 `StepRunResponse`，明确区分 201 新建、200 回放、409 键冲突/锁超时、422 状态冲突，状态码与响应体合同整体清楚。
- **未闭合点**：计划没有明确“键重放裁决”和“归档项目/已关闭实例拒绝”的先后顺序。当前 `_lock_execution` 会在归档项目上先拒绝，现有 `retry_step_run` 在 `services/workflow_step_runs.py:508-514` 也先检查 `_CLOSED_INSTANCE`；若实现人员沿用这个顺序，attempt 2 已成功使实例变为 `succeeded` 后，同一 `K` 的重放会得到 422，而 1.3 表要求返回直接后继的 200。见 `SEC-4A-01`。

### 5.5 4A 明确回答

- **是否确实不需要新迁移？** 是。
- **现有唯一约束是否足够？** 是。现有四元组唯一约束、attempt 唯一约束和活动部分唯一索引足够；不需要新索引或新列。
- **是否需要补充约束？** 不需要。直接后继规则由服务层按现有列判定，数据库唯一约束作为防重复后路。
- **4A 是否可以直接编码？** **条件通过，暂不能按现稿直接开工。** 先补写“重放查找先于 `_CLOSED_INSTANCE`/归档拒绝还是这些拒绝优先”的唯一合同，并补一条“直接后继已成功或实例已关闭后同键重放”的测试合同；补明后 4A 可以编码，无迁移。

## 6. 4B 人工取消与恢复设计审查

### 6.1 范围尊重

本轮只实现：

- 用户主动取消实例。
- 人工触发恢复。

自动超时、租约、心跳、worker 崩溃自动检测不在本轮实现。计划 `:134-156` 明确区分五种情况，并在 `:230-234` 说明自动超时/租约需要单独架构决策和可能的迁移。**不把未实现的自动恢复当作已有能力，也不将缺少自动超时本身判为本轮失败。**

### 6.2 取消与成功的并发裁决

`succeed_step_run` 和取消都从 `_lock_execution` 进入，锁同一组 project/idea/definition/instance/step-run，因此二者串行化。

- 取消先提交：活动 `pending/running` attempt 被条件更新为 `cancelled`，实例变为 `cancelled`；随后成功的 `status = 'running'` 条件更新匹配 0 行，返回 422，不补成果。
- 最后一步成功先提交：实例变为 `succeeded`，随后取消看到已关闭实例，返回 422，成果保留。
- 多步骤中的非最后一步成功先提交：该步骤 succeeded，但实例仍可能 `running`；随后取消仍可取消实例，并允许活动 attempt 数为 0。这一点与“取消允许 0 到多条活动行”一致，但计划 `:179` 的“成功先提交后，取消看到 succeeded 返回 422”只对最后一步成立，见 `SEC-4B-04`。

取消设计明确：

- attempt 条件更新允许 0 到多条，不能把“行数不等于 1”套到 attempt 更新上。
- 实例更新必须命中 1 行，否则整笔回滚。
- `draft` 取消保持 `started_at` 为空并写 `finished_at`；`pending` attempt 取消时 `started_at`、`duration_ms` 为空；`running` attempt 取消时同时写 `finished_at` 和 `duration_ms`。这与 `apps/api/app/models/content_checks.py:19-40,43-77` 的现有 CHECK 一致。
- 已 `failed/succeeded` 的旧 attempt 不被取消改动。

### 6.3 人工恢复事务

人工恢复只接受仍为 `running` 且是该步骤最新行的父 attempt；先完成键裁决，再在同一事务里：

1. 把父行从 `running` 条件改为 `failed`，写 `error_code = manual_recovery`、`finished_at`、`duration_ms`。
2. 插入 `attempt_number = max + 1`、`trigger = retry`、`status = running`、新键的 attempt。
3. 把实例保持或恢复到 `running`。
4. 提交；任一步失败整笔回滚，旧行仍为 `running`，不留下“旧行 failed、没有新行”的孤儿状态。

两个恢复请求并发时，实例/步骤锁串行化：先到的新键提交后，后到不同键看到目标不再 running，返回 422 且不插入；同键则可回放。旧 attempt 迟到的 succeed/fail 因为旧行已是 `failed`，条件更新 0 行并返回 422，不会改新 attempt。

**边界说明**：数据库把旧 `running` 改为 `failed` 不能证明模型调用或 worker 进程已经停止。第一阶段没有 worker/模型执行器，人工恢复依赖操作者对“当前执行确实不再活动”的显式确认；以后接真实模型时还需要执行令牌、租约/供应商幂等或等价防重机制，不能只靠数据库状态。

### 6.4 必须由架构负责人确认的边界

1. 人工恢复 API 的路径、请求体、必需确认字段和 UI 二次确认文案尚未写死；需要把“操作者确认当前执行不再活动”变成可审查的接口合同。
2. 恢复同键重放、键冲突、状态冲突、已取消/已成功实例和已归档资源的优先级尚未像 4A 一样逐项列表；当前 `:185-195` 对“后继必须仍为 running”的要求会导致响应丢失后合法重放变成 422。
3. 跨时钟问题需要明确：现有步骤写入使用 `datetime.now(UTC)`，计划要求 4B 使用数据库 `clock_timestamp()`；历史 `running` 行或应用/数据库时钟偏差可能使 `finished_at < started_at` 或 `duration_ms` 不合法，触发 `ck_workflow_step_runs_times` 回滚。
4. “无权操作”的含义需要说明：当前系统没有用户、成员表或行级权限，`get_local_workspace` 只绑定单本地工作区；跨工作区资源应按现有约定返回 404，归档/关闭状态应按现有规则返回 422，不能虚构 403 角色授权。

### 6.5 4B 明确回答

- **当前人工恢复是否具备安全实施条件？** 事务主体、锁顺序、旧 attempt 拒绝和回滚方向正确，但**还不能按现稿直接编码**：应先补全恢复 API/确认合同、重放优先级和时钟兼容合同。属于“受条件约束的人工恢复”，不是自动超时恢复。
- **是否需要新的数据库字段或迁移？** 仅做本轮人工取消和人工恢复不需要新字段、不需要迁移；将来做自动超时、租约或心跳才需要新列，并单独设计迁移。
- **哪些边界必须先由架构负责人确认？** 操作者确认如何进入 API/UI、恢复重放和冲突的状态码优先级、已关闭/归档实例的处理顺序、时钟与历史行兼容方式、以及没有用户权限系统时的“无权”边界。
- **4B 是否必须等待 4A？** 是。4B 复用 4A 的直接后继键规则，并且 4A/4B 修改同一服务与路由文件，必须在 4A 实现并验收之后实施和验收。

4B 结论：**有条件通过（且必须等待 4A 验收）**。先补齐 `SEC-4B-01` 至 `SEC-4B-04` 后再编码。

## 7. 4C 提示词安全根和 HTTP 读取设计审查

### 7.1 可信根和逐段 openat

计划要求的服务端根锚点方向正确：

- 根只来自服务端配置 `prompt_root`，不从请求查询、路径或 body 取。
- 启动期在 FastAPI lifespan 中从文件系统根开始，按配置绝对路径逐段 `openat`，每段使用 `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC`；中间 FD 打开下一段后关闭。
- 任一段是符号链接、不是目录或打不开时，关闭本次已打开 FD，启动失败，不对外服务。
- 不在导入 `create_app()` 时打开 FD；当前 `apps/api/app/main.py:8-20` 导入即创建 app，因此必须把打开动作放进 lifespan，计划已经识别。

这能防止祖先 symlink：不是先做 `realpath()` 再按字符串打开，而是从固定根锚点逐段 `openat`；即便目录在打开后被替换成 symlink，已拿到的目录 FD 仍指向打开时的目录，后续只使用 FD。

### 7.2 FD 所有权和生命周期

- `app.state` 只保存最终根目录 FD；请求通过 `F_DUPFD_CLOEXEC` 复制副本，读取函数只接收并操作副本和子 FD，不关闭缓存根 FD。
- 请求 `finally` 关闭副本及内部打开的子 FD；启动失败关闭本次已打开的中间 FD；lifespan 关闭缓存根 FD。
- 多 worker/多进程部署时，每个进程各自运行 lifespan、各自打开一个进程本地 FD；不能用父进程 FD 跨 `exec` 共享，计划中的 `O_CLOEXEC` 与此一致。当前实现方案仍需把这点写成实现约束，见 `SEC-4C-03`。

### 7.3 复用 B1 加载器

`apps/api/app/services/prompt_files.py:69-95` 现有 `load_prompt_text` 总是关闭传入的根目录 FD，因此**不能直接把缓存根 FD 传给它**；计划新增 `load_prompt_text_at(dir_fd, prompt_key)` 并复用 `_segments`、`_open_child_directory`、`_open_regular_file`、`_read_limited` 的方向正确。请求路径使用副本，临时目录测试仍可保留 `load_prompt_text(root)`。

现有 B1 已经具备：

- 整段 `PROMPT_KEY_REGEX` 校验和长度上限，不先 URL 解码（框架路径参数已解码的部分仍会被整段正则拒绝）；
- `..`、`.`、绝对路径、反斜杠、空段拒绝；
- 逐段 `openat`、`O_NOFOLLOW`、`O_DIRECTORY`、`O_CLOEXEC`；
- 最终文件 `O_NOFOLLOW | O_NONBLOCK`、`fstat` 普通文件检查、`stat` inode/device 对照；
- 从文件 FD 读取、`MAX_PROMPT_BYTES` 限制、UTF-8 解码错误和关闭 FD 不吞原异常。

4C 不需要修改 `apps/api/app/services/workflow_locks.py`，也不需要新增 Python 依赖；FastAPI 内置 lifespan 和标准库 POSIX FD API 足够。

### 7.4 权限和作用域

当前系统的真实授权模型是：

- `apps/api/app/api/deps.py:13-39` 的 `reject_client_workspace_id` 和 `get_local_workspace`；
- `apps/api/app/bootstrap/local_workspace.py:38-45` 只按 `slug = local` 找到单本地工作区；
- 没有用户表、成员表、登录、角色或行级权限；
- 现有产品文档定位本机单用户工作室，API 只应在本机监听。

因此 4C 的共享库在当前单一本地工作区下只能声明为：**同一本地工作区共享提示词库，所有能访问该本机 API 的调用方都能读取配置根下的提示词；不是项目级授权，也没有用户级权限隔离。**

“请求不能传 `project_id`”只是拒绝客户端选择项目作用域，不等于在客户端身份层面做了授权。若未来暴露到非本机网络、增加多用户/多工作区、或允许同一进程持有多个不同工作区的提示词根，单一全局根 FD 会成为跨工作区读取边界。计划必须把“单本地工作区 + 本机部署”写成 4C 的显式架构前置条件；在该前提下不需要新增权限中间件或依赖，偏离该前提则在 4C 前先增加认证/工作区授权和按工作区选择的可信根。

### 7.5 读取防护和错误映射

计划已覆盖：

- `PromptPathInvalidError` → 422 `prompt_path_invalid`
- `PromptNotFoundError` → 404 `prompt_not_found`
- `PromptSymlinkError` → 422 `prompt_symlink`
- `PromptFileTypeError` → 422 `prompt_not_file`
- `PromptEncodingError` → 422 `prompt_encoding`
- `PromptTooLargeError` → 413 `prompt_too_large`
- `PromptRootError` → 503 `prompt_root_unavailable`
- `PromptAccessError` → 503 `prompt_unavailable`

目录替换和 TOCTOU 风险通过 FD 路径、`O_NOFOLLOW`、打开后 `fstat` 和 `os.stat` inode/device 对照覆盖；最终读取只来自已打开文件 FD。文件内容、绝对路径和密钥不进入响应或日志，方向正确。

当前缺口在文件名边界：`PROMPT_KEY_REGEX` 允许整段键最长 512 字符，单个路径段可能超过文件系统 `NAME_MAX` 并返回 `ENAMETOOLONG`；`prompt_files.py:207-220` 当前把未列出的 errno 统一落到 `PromptAccessError`，将客户端非法文件名误报为 503 服务不可用。见 `SEC-4C-02`。

### 7.6 4C 明确回答

- **是否需要新迁移？** 不需要。
- **是否需要新增权限中间件或依赖？** 在当前“单本地工作区、本机部署”的明确前提下不需要；若超出该前提，必须新增身份/工作区授权和按工作区隔离的根 FD，不能复用单一全局根。报告必须把这写成前提。
- **是否可复用现有 B1 安全加载器？** 可以复用其路径校验、逐段打开、普通文件和大小限制逻辑；必须新增 FD 入口，避免直接调用会关闭缓存根的 `load_prompt_text`。
- **是否需要修改 `workflow_locks.py`？** 不需要；4C 不进入业务行锁，也不使用 `workflow_write`。
- **4C 是否可以实施？** **有条件通过**。满足单本地工作区/本机部署前提、补明默认根构造和多 worker FD 约束、补齐 `ENAMETOOLONG` 等文件名错误映射后，4C 可与 4A 并行实施。

## 8. P0 / P1 / P2 / P3 缺陷清单

本次独立发现分级统计：**P0=0，P1=0，P2=8，P3=3**。  
下面的“历史”指基线 `HEAD` 已存在的问题；“本轮未闭合”指 R2 已开始修但尚未覆盖的路径；“设计缺口”指 6D-4 尚未编码。

### P0

无。未发现已证实的数据破坏、跨项目服务端写入、密钥泄漏或被审查设计引入的严重安全漏洞。

### P1

无。当前核心事务、锁顺序和 FD 隔离方向没有需要推翻重做的关键缺陷；但下列 P2 条件在关闭前不能直接宣布相应批次已完成。

### P2

#### SEC-R2-01：控制台动作迟到成功在守卫检查前清空共享表单 ref，卸载时仍写状态

- **来源**：历史实现，R2 修复未覆盖。
- **文件/位置**：`apps/web/src/views/WorkflowConsoleView.vue:177-201`（`runAction` 在 `await action()` 之后才检查 `actionGuard`）；`:211-241`（`nextBodies`、`reviewComments` 在异步闭包内清空）；`:262-291`（`resultText`、`failureText` 在异步闭包内清空）。
- **触发条件**：在项目 A/实例 A 发起“标记成功”“标记失败”“保存为新版本”或审核，请求未返回时切到项目 B/实例 B，或卸载组件；旧请求随后成功。
- **风险**：旧请求的闭包先写共享 ref，外层守卫来不及阻止；用户在新上下文输入的 `resultText`/`failureText` 可被旧成功清空，卸载后仍发生状态写入。服务端写入本身已经提交，不能由前端撤销。
- **修复建议**：把请求成功后的表单清理移到 `runAction` 的 `actionGuard.active && operableNow` 分支之后；`nextBodies`/`reviewComments` 按项目、实例或实体键隔离，并在 `leaveProject` 清理；补充迟到成功、切换项目、组件卸载的 Deferred Promise 用例。
- **阻断范围**：阻断宣称前端 R2 完全关闭和 OI-41 全部完成；不阻断 6D-4 后端编码。

#### SEC-R2-02：设置页健康检查缺少独立迟到测试，OI-41 仍为部分解决

- **来源**：既有测试缺口，R2 报告已正确承认。
- **文件/位置**：`apps/web/src/views/SettingsView.vue:10-27` 已接 `healthGuard`；`apps/web/src/home.test.ts:95-102` 只断言页面无供应商配置，没有调用健康接口和竞态时序。
- **触发条件**：设置页连续点击“检查服务”，或请求在组件卸载后返回；旧的健康成功/失败可能覆盖新检查或显示过期结果。
- **风险**：只读健康信息显示错误、 spinner/错误信息回归；不涉及业务写入或跨项目数据。风险等级 **P2，非阻断**。
- **修复建议**：增加设置页 Deferred Promise 的迟到成功、迟到失败和卸载用例；保留 `OI-41` 为部分解决直至补测完成。
- **阻断范围**：不阻断任何后端批次；阻断前端测试完整性声明。

#### SEC-4A-01：4A 未写明幂等重放与已关闭/已归档状态的优先级

- **来源**：设计缺口。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:63-70,95-104` 规定直接后继键应返回 200，但没有单列已归档项目、已关闭实例与重放的先后；现有 `apps/api/app/services/workflow_step_runs.py:508-514` 在查找键前先检查 `_CLOSED_INSTANCE`，`workflow_locks.py:158-188` 会先拒绝归档项目/选题。
- **触发条件**：attempt 1 失败后用键 K 创建 attempt 2，attempt 2 继续成功使实例进入 `succeeded`（或项目随后归档）；客户端因响应丢失，带同一父行和 K 重试 `/retry`。按 1.3 表期望返回 attempt 2 的 200，但沿用现有状态检查顺序会得到 422。
- **风险**：幂等重放依赖当前实例状态，客户端无法区分“原操作未执行”“重放被状态拒绝”和真实重试冲突；不会造成重复 attempt 或数据损坏。
- **修复建议**：在 4A 合同明确：先做只读的四元组键查找与直接后继判定；直接后继匹配返回 200，即使父行不再是最新失败行或实例已关闭。若产品决定归档/关闭优先拒绝，也必须明确写入合同并提供不同状态测试。编码后补“后继已成功/实例已关闭后同键重放”和“归档后同键重放”用例。
- **阻断范围**：阻断 4A 直接开工和验收声明；不影响现有唯一约束，无迁移。

#### SEC-4B-01：人工恢复的幂等重放依赖后继仍为 running，且状态拒绝优先于键冲突判定

- **来源**：设计缺口。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:185-195,214`。第 2 步先按 target 非最新/非 running 返回或只允许 `running` 后继重放，第 3 步才检查键冲突；第 187 行又要求先拒绝已关闭实例。
- **触发条件**：人工恢复 R1 已提交 attempt 2；在客户端重放 R1 前，attempt 2 已成功，或用户取消使实例为 `cancelled`，或 target 已变化且请求键其实等于同一步骤其他已存在行。
- **风险**：合法同键重放得到 422 而不是返回原运行行的 200；已有键冲突在状态分支先返回 422 而不是 409；客户端难以判断恢复是否已执行、是否应改用新键。不会产生第二个 attempt，因为无新键不会插入，但幂等合同不闭合。
- **修复建议**：把只读键裁决前置：同作用域键存在且是父行直接后继（不要求后继当前仍 running）→200 原行；键存在但不是直接后继→409；键不存在再检查目标最新且 running→201，否则 422。补充恢复后后继成功/取消、旧键、其他键和服务重启后重放测试。
- **阻断范围**：阻断 4B 直接编码；需要在 4A 验收后另行实现，不需要迁移。

#### SEC-4B-02：人工恢复没有具体 API/确认字段，取消、恢复冲突与无权操作的区分不完整

- **来源**：设计缺口。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:144,150,181-195` 只有“显式 API/调用方声明放弃”的文字，没有新增路由、请求 schema、必需的确认布尔字段或 UI 二次确认；`:166-228` 没有像 4A 那样列出每个操作/错误的 HTTP 路由和响应体。`apps/api/app/api/deps.py:26-39` 当前也只能绑定单一本地工作区，没有用户级权限依赖。
- **触发条件**：任何能访问本机 API 的客户端直接对仍健康的 running attempt 发起恢复；或调用取消/恢复时混用已归档项目、跨工作区 UUID、已关闭实例和键冲突。
- **风险**：没有结构性证据证明操作者确认“执行确实不再活动”，人工工作可能被误放弃；实现者可能自行发明路径、状态码或把跨工作区/归档错误混为同一类。当前系统没有用户权限，不能据此声称有 403 角色授权。
- **修复建议**：在计划明确取消/恢复端点、请求体和响应体；为恢复要求必需的 `confirm_abandoned` 布尔字段（或等价显式确认字段）并在 UI 加二次确认；把 200/201/404/409/422/503 的适用条件逐项列出，明确无用户身份时不提供角色级 403，本机单工作区边界。
- **阻断范围**：阻断 4B 编码准入和前端取消/恢复按钮设计；不影响 4A/4C。

#### SEC-4B-03：4B 使用数据库时钟但未处理既有行/时钟偏差与 CHECK 的兼容

- **来源**：设计缺口，涉及既有时间约束。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:152,173-176,190` 要求事务使用 `clock_timestamp()`；现有 `apps/api/app/services/workflow_step_runs.py:348,377,412,466` 使用应用进程 `datetime.now(UTC)`；`apps/api/app/models/content_checks.py:43-77` 要求 `finished_at >= started_at`、`duration_ms >= 0`，running 取消还要求 duration 非空。
- **触发条件**：应用服务器时钟领先数据库时钟，已有 `running` attempt 的 `started_at` 由旧应用时钟写入；4B 用数据库 `clock_timestamp()` 结束该行，或实例 `started_at` 来自旧时钟。
- **风险**：`finished_at < started_at` 或 duration 计算不合法，取消/恢复触发 CHECK 失败并整体回滚，客户端收到 500；数据库时间与历史行语义不一致。
- **修复建议**：规定 4A/4B 所有新写入时间的唯一权威时钟；对历史行定义兼容公式（例如以已存 `started_at` 和数据库时间较大者为完成时间，或迁移/校验既有行），并补“应用时钟领先/落后数据库时钟”的隔离测试。
- **阻断范围**：阻断 4B 编码实现的时间合同；不需要新列，但需明确是否允许改写既有时间基线。

#### SEC-4C-01：共享提示词根缺少单本地工作区/本机部署的显式安全前提和多工作区根隔离规则

- **来源**：设计缺口。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:270-283` 说明提示词是本地工作区共享库、当前没有成员表、拒绝 `project_id`；但没有把“单本地工作区 + 仅本机访问”写成 4C 的必要前提，也没有定义多工作区时每个 workspace 使用独立根 FD。当前 `apps/api/app/api/deps.py:26-39` 只取 `slug = local`，没有用户认证；`apps/api/app/bootstrap/local_workspace.py:38-45` 也没有成员授权。
- **触发条件**：API 绑定到非本机网络；或在同一部署中增加多个工作区并复用同一个进程级 `prompt_root` FD，同时保留当前无身份认证的路由。
- **风险**：任意能访问 API 的调用方可以读取配置根下的所有提示词；跨工作区文件读取，CORS 只能限制浏览器来源，不能代替网络/身份授权。
- **修复建议**：把“单一 local 工作区、仅 loopback 本机服务、无多租户”列为 4C 前置条件并写入验收/部署合同；限制服务绑定本机地址；未来增加多用户/多工作区前，改为鉴权后的按 workspace 解析根 FD，不能沿用全局 FD。当前阶段不要求为单租户新增权限中间件，但必须显式承认该边界。
- **阻断范围**：阻断在非本机或多租户部署下启用 4C；单本地工作区部署在写入前置条件后可实施。

#### SEC-4C-02：超长路径组件/文件名错误没有明确映射，默认为 503

- **来源**：当前加载器行为与设计错误表之间的缺口。
- **文件/位置**：`apps/api/app/services/prompt_files.py:98-108` 用整段长度上限 512 校验，单个路径段可能超过常见文件系统的 255 字节限制；`:145-178` 的 `os.open` 得到 `ENAMETOOLONG` 后走 `_raise_entry`；`:207-220` 只显式处理 ELOOP/ENOENT/ENOTDIR/EACCES/EPERM/EMFILE/ENFILE/EIO，其他 errno 全部变成 `PromptAccessError`。计划 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:291-302` 没有 `ENAMETOOLONG` 的映射行。
- **触发条件**：请求合法正则但包含超过 NAME_MAX 的单个目录或文件名段。
- **风险**：客户端路径错误被报成 503 `prompt_unavailable`，误导调用方和监控；不会造成越界读取。
- **修复建议**：在 `load_prompt_text_at` 的错误映射中区分 `ENAMETOOLONG`/`EINVAL` 等客户端路径错误为 422（例如 `prompt_path_invalid`），保留权限/资源耗尽为 503，并增加超长单段、空段和不存在文件测试。
- **阻断范围**：不阻断 4C 核心安全机制；编码验收前需补齐错误合同。

### P3

#### SEC-R2-03：R2 报告测试计数文字与 29 项实际分组不一致

- **来源**：报告文字问题。
- **文件/位置**：`docs/architecture/6D-3C_FRONTEND_RACE_FIX_R2_REPORT.md:54-65`。
- **触发条件**：按报告“保留原先 8 项，并新增”逐项清点。
- **风险**：读者会按 8+10+12 误算为 30 项，或把第 10 条断言误认为独立用例；不影响真实测试执行。
- **修复建议**：改为“原 8 项 + 新增 9 个 `it`，`staleResponse.test.ts` 共 17 项；加首页 4 项、控制台 8 项，共 29 项”，并把第 10 条标记为在第 5-7 项中的额外交付断言。
- **阻断范围**：无，仅文档准确性。

#### SEC-4B-04：4B 对多步骤“成功先提交后取消”的表述过宽

- **来源**：设计文字问题。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:179`。
- **触发条件**：两步流程中第 1 步成功后、第 2 步领取前，实例仍为 `running`，此时取消请求与第 1 步成功交错。
- **风险**：实现者可能误以为所有成功先提交都应该让取消 422，从而破坏“0 活动行也可取消”的合同；当前 2.3 第 4-5 步实际上已允许该情形。
- **修复建议**：把 179 行限定为“最后一步成功后实例变为 `succeeded` 时取消 422”；补充非最后一步成功与取消交错、0 活动行的测试。
- **阻断范围**：不阻断 4B；编码前随 4A 一起修正文档。

#### SEC-4C-03：默认根路径、配置写入和多 worker FD 生命周期需写成实现约束

- **来源**：设计文字未完全落到实现位点。
- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:244-258`；`apps/api/app/main.py:8-20`；`apps/api/app/core/config.py:1-22`。
- **触发条件**：默认路径用 `Path.resolve()` 先解析符号链接再按字符串打开；或未来以多个 ASGI worker 运行，开发者误以为父进程 FD 可共享给子进程；或配置了相对/带符号链接祖先的 `prompt_root`。
- **风险**：默认锚点绕过祖先 symlink 检查、跨进程 FD 生命周期误用或启动行为不确定。
- **修复建议**：在配置/实现说明中写死：`prompt_root` 必须为服务端绝对路径；默认值不得通过 `resolve()` 隐藏祖先符号链接；每个 worker 在自身 lifespan 打开并关闭自己的 FD；配置根变化只在启动时读取一次。
- **阻断范围**：无；补充实现约束和启动/关闭测试即可。

## 9. 是否需要数据库迁移

| 批次 | 本轮是否需要迁移 | 说明 |
| --- | --- | --- |
| 4A 重试幂等 | **不需要** | 现有 `uq_workflow_step_runs_idempotency`、`uq_workflow_step_runs_attempt` 和 `uq_workflow_step_runs_one_active` 已覆盖。 |
| 4B 人工取消/人工恢复 | **不需要** | 现有状态、键、活动唯一索引和时间字段足够；自动超时/租约不在本轮，若以后加入才需要单独设计迁移。 |
| 4C 提示词根/HTTP 读取 | **不需要** | 仅服务层/配置/lifespan/路由和测试，不改数据库。 |

结论：**当前审查范围内不需要新迁移，也不需要新增数据库字段或唯一索引。**

## 10. 各批次实施准入结论

| 批次 | 结论 | 准入条件与阻断说明 |
| --- | --- | --- |
| 前端 R2 | **有条件通过** | 核心项目和实体竞态已修复，29 项测试通过；先修 `SEC-R2-01` 并补设置页/动作迟到测试，再宣称完全关闭。P2 非阻断 6D-4。 |
| 4A 幂等重试 | **有条件通过** | 唯一约束、直接后继规则、锁顺序、唯一冲突回滚后新事务、200/201 和锁超时方向均正确；先明确 `SEC-4A-01` 的重放/关闭/归档优先级，且明确 `READ COMMITTED` 或 `40001` 映射，随后可编码。无需迁移。 |
| 4B 人工取消/恢复 | **有条件通过，且必须等待 4A 验收** | 不加自动超时/租约，事务与迟到旧 attempt 拒绝方向正确；先补 `SEC-4B-01` 至 `SEC-4B-03` 及 `SEC-4B-04` 文档口径，完成 API/确认/时钟合同后再编码。无需迁移。 |
| 4C 提示词安全根/HTTP 读取 | **有条件通过** | 逐段 `openat`、FD 复制/关闭、lifespan、拒绝客户端根和键错误映射方向正确；先写死 `SEC-4C-01` 的单本地工作区/本机部署前提、补 `SEC-4C-02` 的 errno 映射和 `SEC-4C-03` 实现约束。可与 4A 并行，不需要修改 `workflow_locks.py`。 |

**是否存在权限或并发架构阻断：** 当前没有需要推翻现有行锁模块或数据库结构的 P0/P1 并发阻断；4B 的直接后继重放优先级和人工恢复确认合同、4C 的单工作区/本机部署前提属于编码前必须写明的架构条件。

## 11. 下一步实施顺序

1. **先收口前端 R2**：修 `WorkflowConsoleView` 守卫内迟到成功清理顺序，补设置页健康检查与动作卸载测试；不需要改后端或 `dist/`。
2. **修订 4A 设计后再开工**：在 `6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` 明确键重放优先于已关闭/已归档状态，以及 `READ COMMITTED`/`40001` 合同；然后实现 4A 并在隔离 PostgreSQL 中验证同键并发、不同键并发、唯一约束回滚补偿和 2 秒锁超时。
3. **4C 可在条件闭环后与 4A 并行**：先写死单本地工作区/loopback 前提、默认根/多 worker FD 约束和 `ENAMETOOLONG` 映射；实现时沿用现有 B1 路径防护，不修改 `workflow_locks.py`。
4. **4A 验收后再做 4B**：先补恢复 API/确认字段、恢复键重放和跨时钟合同，再实现人工取消/恢复；自动超时、租约、心跳和 worker 崩溃检测继续留作单独架构决策。
5. **真实模型接入继续保持关闭**：在 4A、人工 4B、4C 全部实现并独立验收，且自动超时/租约或等价执行失效判据、供应商去重边界完成前，不接入 GPT/DeepSeek、Agent 自动执行或视频生产。

## 12. 未验证范围与最终保护检查

本次实际执行并通过：

```text
apps/web: npm test -- --reporter=verbose
结果：3 files, 29 passed

apps/web: npx vue-tsc --noEmit --incremental false
结果：退出码 0

apps/api: PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -q --tb=short tests/test_prompt_files.py
结果：14 passed, 1 Starlette/httpx 弃用警告（既有依赖警告）
```

没有执行或没有验证的内容：

- 没有运行后端 `workflow_pg`、`test_workflow_step_runs.py`、锁模块 PostgreSQL 并发测试或任何 Alembic 测试；本次并发判断依据真实模型、迁移、锁代码和事务逻辑，未连接数据库重跑。
- 没有运行 `npm run build`，避免覆盖现有 `apps/web/dist/` 和生成新的构建产物。
- 没有做浏览器真实点击、网络延迟、多标签和窄屏复验。
- 没有启动真实模型、Agent、视频生产，也没有连接工作室数据库。
- 4A、4B、4C 尚是设计审查，没有实现代码；计划中的并发用例是实施后必须新增的验收，不是当前已有测试。

最终保护检查（报告写入后执行）：

- HEAD 仍为 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。
- 分支仍为 `main`，暂存区仍为空。
- 已跟踪 diff 仍只有开始时的 11 个前端文件，`apps/api`、迁移、`workflow_locks.py` 和既有文档没有改动。
- 未跟踪项只新增本报告 `docs/architecture/6D-3C-R2_6D-4_SECOND_AUDIT.md`，没有新增其他文件。
- 9 个 ZIP（8 个旧 ZIP + 本轮 ZIP）仍存在，SHA-256 与审查前记录一致。
- `apps/api/app/services/workflow_locks.py` SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。
- 未执行 commit、reset、clean、checkout、restore 或 stash。
