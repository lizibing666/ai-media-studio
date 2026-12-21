# 6D-4B 实施报告

日期：2026-12-21。基线 HEAD：`168b3a3f1c97732cc7b974ce615d5cbdcf0a441d`（已含正式验收的 6D-4A/4C）。分支 `main`，与 `origin/main` 同步。本轮没有 commit、push、reset、clean、stash 或 checkout。没有新迁移。没有修改 `workflow_locks.py`。没有改 VideoTask 状态机。没有接入模型或 Agent。没有实现自动超时、租约、心跳或 worker 失联检测。

合同以 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` 第 2 节为准。

验收状态：2026-12-21 依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 正式验收通过，见第 8 节。

`workflow_locks.py` SHA-256：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。

## 1. 行为

### 1.1 人工取消

路由：`POST /api/v1/workflow-instances/{instance_id}/cancel`。请求体为空。不插入 attempt。

1. `_lock_execution`。归档项目或选题返回现有 422。
2. 实例已是 `cancelled`：返回当前实例，HTTP 200，不改 attempt。
3. 实例是 `succeeded` 或 `failed`：422 `workflow_instance_closed`。`failed` 没有到 `cancelled` 的边。
4. 实例是 `draft` 或 `running`：条件更新全部 `pending`/`running` attempt 为 `cancelled`，`error_code = user_cancel`。更新 0 行合法。
5. 已是 `failed`/`succeeded` 的 attempt 不动。
6. 实例改为 `cancelled`。实例更新必须正好 1 行，否则整笔回滚。
7. 时间字段使用数据库 `clock_timestamp()`：
   - 有 `started_at`：`finished_at = GREATEST(clock_timestamp(), started_at)`。
   - `draft` 或 `pending`：`started_at` 保持为空，`finished_at = clock_timestamp()`，`duration_ms` 为空。

### 1.2 人工恢复

路由：`POST /api/v1/workflow-step-runs/{run_id}/recover`。

请求体只有 `idempotency_key` 和 `confirm_not_running: true`。出现 `error_message` 或其他字段时，422 `recovery_message_not_allowed`，不读业务行。确认缺失或不是 JSON `true` 时，422 `recovery_not_confirmed`。

固定 `error_message`：`manual recovery abandoned this running attempt`。

键裁决在改旧行之前，顺序与 4A 直接后继规则相同：

| 情况 | 结果 |
| --- | --- |
| 键是父行的直接后继 | 200，返回该行。后继后来成功、失败或取消，或实例随后取消、选题归档，仍返回 200 |
| 键是父行键或同一步骤其它 attempt | 409，不修改 |
| 键不存在，目标仍是最新 `running`，实例未关闭 | 201：同一事务把父行改为 `failed`/`manual_recovery`，插入新的 `running`/`retry`，实例保持 `running` |
| 键不存在，目标已不是最新 `running`，或实例已是 `succeeded`/`failed`/`cancelled` | 422 |
| 插入失败 | 整笔回滚，父行仍是 `running` |

迟到的旧 run `succeed`/`fail` 仍要求 `status = 'running'`，匹配 0 行后 422。

### 1.3 前端

- 执行控制台增加「取消实例」按钮，仅 `draft`/`running` 显示，二次确认后调用取消接口，沿用请求守卫。
- 恢复按钮按合同 2.7 本轮不做。前端 API 客户端提供 `recoverStep`，供后续界面接入。
- Vitest 覆盖取消确认与取消后状态。

## 2. 文件

| 文件 | 变更 |
| --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | `cancel_workflow_instance`、`recover_step_run` 及数据库时钟辅助 |
| `apps/api/app/api/v1/workflow_step_runs.py` | `/cancel`、`/recover` 路由与错误码 |
| `apps/api/app/schemas/workflow_step_run.py` | `StepRunRecover` |
| `apps/api/tests/test_workflow_step_runs.py` | 4B 正常、异常、并发、隔离、回归 |
| `apps/web/src/api/workflows.ts` | `cancelInstance`、`recoverStep` |
| `apps/web/src/views/WorkflowConsoleView.vue` | 取消入口 |
| `apps/web/src/workflowConsole.test.ts` | 取消用例与按钮选择器修正 |
| `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md` | 本报告 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | OI-04/OI-05 状态 |
| `docs/TECHNICAL_ARCHITECTURE.md` | 取消与恢复合同索引 |
| `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` | 4B 已实施标注 |

未改：`workflow_locks.py`、模型、Alembic、VideoTask、提示词读取、4A 重试主体合同。

## 3. 测试

本节是首轮实施时的结果。整改后的结果见 6.1。

隔离 PostgreSQL 16.16 夹具，不连接工作室库。未执行 Alembic。

| 命令 | 结果 |
| --- | --- |
| `pytest tests/test_workflow_step_runs.py -q` | **71 passed** |
| 其中 4B 关键字 `cancel or recover` | **19 passed** |
| `npm test`（`apps/web`） | **3 文件，44 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` | 退出码 0 |
| `npx vue-tsc --noEmit -p tsconfig.node.json` | 退出码 0 |

覆盖要点：零活动取消、pending/running 取消、重复取消、succeeded/failed 拒绝、取消与成功竞态、快应用时钟、恢复 201/200/409、插入失败回滚、迟到旧成功、取消后重放、HTTP 确认字段、跨工作区与归档。

## 4. 未做与边界

- 自动超时、租约、心跳、崩溃检测、worker 失联：仍待架构决策。崩溃后的 `running` 在无人调用时继续占槽位。
- 恢复控制台按钮：按合同 2.7 本轮不做；确认文案已写入合同，待后续界面接入。
- OI-05 中自动超时部分不能因人工恢复关闭；人工恢复验收条件已满足，见未完成事项清单。
- 已知遗留：两个迁移测试文件相对工作室库版本写死旧 head，与 4B 无关。

## 5. 独立审查 ZIP

打包命令：

```bash
zip -X ai-media-studio-6D-4B-review.zip \
  apps/api/app/services/workflow_step_runs.py \
  apps/api/app/api/v1/workflow_step_runs.py \
  apps/api/app/schemas/workflow_step_run.py \
  apps/api/tests/test_workflow_step_runs.py \
  apps/web/src/api/workflows.ts \
  apps/web/src/views/WorkflowConsoleView.vue \
  apps/web/src/workflowConsole.test.ts \
  docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md \
  docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md \
  docs/architecture/6D-3_OPEN_ITEMS.md \
  docs/architecture/6D-4B_INDEPENDENT_REVIEW.md \
  docs/TECHNICAL_ARCHITECTURE.md
```

| 项 | 值 |
| --- | --- |
| 文件 | `ai-media-studio-6D-4B-review.zip`（整改后重建） |
| 成员数 | 12 |
| `unzip -t` | No errors detected |
| `.gitignore` | 根目录 `/*.zip` 已忽略，未跟踪 |

ZIP 与各成员文件的 SHA-256 写在交付说明中，不写入本报告，避免自引用哈希无法收敛。打包后应解压抽检，并与工作区文件逐字节比对。

## 6. 独立审查整改（2026-12-21）

依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW.md`。本轮仍没有迁移，没有改 `workflow_locks.py`、模型和 VideoTask，没有 commit。

| 审查项 | 整改 | 证据 |
| --- | --- | --- |
| P2-01 恢复请求体 | 路由改用 `StepRunRecover` 依赖解析：缺失、空串、超过 200 字符或非字符串键返回标准 422（`detail` 为列表）；畸形 JSON、非法 UTF-8 返回 422 `json_invalid`；非对象返回 422；多余字段返回 `recovery_message_not_allowed`；确认缺失或不是 JSON `true` 返回 `recovery_not_confirmed`。`confirm_not_running` 改为 `StrictBool` 加只接受 `true` 的校验，原 `Literal[True]` 会把整数 `1` 当成确认。`reject_body_workspace_id` 同时捕获 `UnicodeDecodeError`。幂等合同和错误码不变 | `test_recover_route_body_validation` |
| P2-02 取消提交时机 | `cancel_workflow_instance` 在服务内提交，提交成功后再读回实例并返回；提交失败按现有规则映射为 409 `serialization_failure` 或 500 `uncertain_commit`，不会返回 200 | `test_cancel_commits_before_returning`、`test_cancel_commit_failure_keeps_rows_unchanged`（两种失败）、`test_cancel_route_commit_failure_is_not_200` |
| P2-03 双 Session 并发 | 新增真实 PostgreSQL 双 Session 用例。确定顺序用例让第一方拿到执行锁后暂停，断言第二方确实在等锁，再放行 | `test_recover_two_sessions_different_keys_only_one_creates`、`test_recover_different_keys_ordered_second_is_rejected`、`test_cancel_wins_lock_then_recover_is_rejected`、`test_recover_wins_lock_then_cancel_closes_new_attempt`、`test_two_cancels_race_one_terminal_no_new_attempt`、`test_late_old_failure_after_recover_is_rejected` |
| P2-04 事件循环 | 恢复路由改为同步 `def`，由 FastAPI 线程池执行；只有读取请求体的依赖是 `async`。没有引入新数据库框架 | `test_recover_route_runs_off_the_event_loop`：另一线程持项目锁时恢复请求在等锁，同时健康检查 1 秒内返回 |
| P2-05 终态文案 | `stepLabel()` 增加 `cancelled → 已取消`；已取消实例中没有 attempt 的步骤显示 `未执行`；`pending` 和运行中实例的空步骤仍是 `待执行`。其余终态 `succeeded`/`failed` 文案已核对 | Vitest「labels cancelled attempts…」「keeps pending…」 |
| P3 测试 | 确认框拒绝不发请求；连续点击只发一次；取消 409、422、网络失败后显示通知并重新读取；`recoverStep` 请求体合同与错误映射；后端取消/恢复 404（不存在与跨工作区）、归档项目/选题 422、`succeeded`/`failed` 422 | `workflowConsole.test.ts` 新增 9 个用例；`test_cancel_and_recover_routes_negative_matrix` |

确定顺序的并发用例和事件循环用例连续运行 5 次均通过。

### 6.1 整改后测试

| 命令 | 结果 |
| --- | --- |
| `pytest tests/test_workflow_step_runs.py -q`（4A + 4B） | **84 passed** |
| 后端全量（排除两个已知迁移测试文件） | **339 passed** |
| 4C 回归 `test_prompt_files.py test_prompt_http.py test_b2_scope.py` | **42 passed** |
| 两个迁移测试文件 | 4 failed、22 passed，与整改前相同，仍是已知遗留，未修复 |
| `npx vitest run`（`apps/web`） | **3 文件，53 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` / `tsconfig.node.json` | 均退出码 0 |
| `git diff --check` | 通过 |
| `workflow_locks.py` SHA-256 | 未变 |

### 6.2 仍未解决

- OI-05 自动部分：自动超时、租约、心跳、worker 失联仍待架构决策。
- 恢复按钮仍按合同 2.7 不做，只有 API 客户端。
- 其他路由文件（`prompt_files`、`artifact_versions`、`workflow_instances`、`workflow_definitions`、`content_ideas`、`assets`、`executions`、`tasks`）的 `reject_body_workspace_id` 仍只捕获 `JSONDecodeError`，按代码判断非法 UTF-8 请求体可能返回 500。不在 4B 范围，登记为 OI-51。
- 取消遇到 409 时控制台沿用通用文案「节点正在被其他操作领取」，对取消不够准确。登记为 OI-52。
- 两个迁移测试文件的 4 个已知失败。
- OI-19、OI-43 等原有未关闭项不变。

## 7. 停止条件

实现、整改、测试、文档和审查 ZIP 已完成。等待独立审查。本轮不 commit、不 push。

## 8. 正式验收

**结论：6D-4B 正式验收通过（2026-12-21）。**

| 审查 | 文件 | 结论 |
| --- | --- | --- |
| 第一轮独立审查 | `docs/architecture/6D-4B_INDEPENDENT_REVIEW.md` | 暂不建议验收：P2-01 至 P2-05，P3-01 |
| 整改 | 本报告第 6 节 | P2-01 至 P2-05 与 P3 测试逐项整改 |
| 第二轮独立审查 | `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` | **通过**。P2 全部关闭，未引入 P0/P1/P2；6D-4A、6D-4C、锁模块和数据库结构无回归 |

第二轮审查核对的审查 ZIP 为 `ai-media-studio-6D-4B-review.zip`，SHA-256 `911d8e89dc013cf19004b5643e77439805633b36d7c4e9698784ed546a951146`，12 个成员与当时工作区逐字节一致。归档时本报告、开放项清单、6D-4 计划和开发计划只增加了验收记录和文档更正，代码与测试文件未再改动。

验收边界：

- 验收的是人工取消与人工恢复。OI-05 的自动超时、租约、心跳和 worker 失联不在本次验收内，OI-05 保持部分解决。
- 恢复按钮按合同 2.7 未做，不属于本次验收内容。
- 第二轮审查的 P3-R2-01：取消提交冲突返回的错误码是 `serialization_failure`，本报告第 6 节原先误写为 `serialization_conflict`，归档时已更正；后端文案仍是 “The retry could not be committed.”，改代码不在归档范围内，登记为 OI-53。
- 第二轮审查的 P3-R2-02 即 OI-52，保持未解决。
- OI-51 不是本批引入，保持未解决。
