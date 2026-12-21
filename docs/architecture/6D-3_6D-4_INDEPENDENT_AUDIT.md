# 6D-3 修订验收与 6D-4 实施前独立审查

审查日期：2026-12-18。审查角色：独立代码审查员、架构审查员。审查期间未修改业务代码、迁移、`workflow_locks.py` 或既有文档，未提交 Git，未连接工作室数据库，未启动模型、Agent 或视频生产流程，未解压或改动 8 个审查 ZIP。

总体结论：**6D-3 文档修订整体准确，但前端工作区修复尚未完全通过；6D-4A 与 6D-4B 当前不具备实施准入，4C 核心安全方向成立但需先补齐实施合同。** 本报告只列本次独立发现或下一批开工前必须处理的事项；既有 `6D-3_OPEN_ITEMS.md` 的 0/5/29/10 计数仍独立有效。

## 1. 审查基线与 Git 状态

| 项 | 审查开始时 |
| --- | --- |
| 分支 | `main` |
| HEAD | `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43` |
| 暂存区 | 空；`git diff --cached` 为空 |
| 已跟踪未暂存修改 | 10 个文件 |
| 未跟踪项 | 14 项：8 个审查 ZIP、2 个前端文件、4 份架构文档 |
| `workflow_locks.py` SHA-256 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` |

已跟踪修改：`apps/web/src/state/projects.ts`、`apps/web/src/views/ArtifactsView.vue`、`AssetsView.vue`、`DashboardView.vue`、`IdeasView.vue`、`ReviewsView.vue`、`SettingsView.vue`、`WorkflowConsoleView.vue`、`WorkflowListView.vue`、`apps/web/src/workflowConsole.test.ts`。

审查开始时未跟踪文件：8 个 ZIP、`apps/web/src/state/requestGuard.ts`、`apps/web/src/staleResponse.test.ts`、`docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md`、`6D-3_FINAL_ACCEPTANCE_REPORT.md`、`6D-3_OPEN_ITEMS.md`、`6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`。

8 个审查 ZIP 均存在且 `zipfile.testzip()` 通过；审查前后的 SHA-256 前 16 位保持不变：

| ZIP | 字节 | SHA-256 前 16 位 |
| --- | ---: | --- |
| `ai-media-studio-6D-3A-review.zip` | 100632 | `a3164201d88d5d63` |
| `ai-media-studio-6D-3B-B1-review.zip` | 58695 | `608a67cadd862e75` |
| `ai-media-studio-6D-3B-B1-R1-review.zip` | 85323 | `a2964489f891dd4f` |
| `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` | 8657 | `0dac5cc0fcb79ec8` |
| `ai-media-studio-6D-3B-B2-1-review.zip` | 36073 | `a5ea098437a382f3` |
| `ai-media-studio-6D-3B-B2-2-review.zip` | 43663 | `aea532fdad8314f3` |
| `ai-media-studio-6D-3B-B2-3-review.zip` | 57732 | `cddfe307697e2e16` |
| `ai-media-studio-6D-3C-review.zip` | 36277 | `510130df3249b0c4` |

Git 历史核对：`f5c0b74..HEAD` 的 9 个提交父子链、提交说明和清单一致；提交范围未包含 `.env`、ZIP、`node_modules`、`dist`、`__pycache__` 或 pytest 缓存。`router.py`、`workflows.ts` 和 `WorkflowConsoleView.vue` 的指定历史快照与相应 ZIP 成员、清单摘要一致。

## 2. 审查文件清单

- 6D-3 文档：`6D-3_FINAL_ACCEPTANCE_REPORT.md`、`6D-3_OPEN_ITEMS.md`、`6D-3_FULL_REPOSITORY_AUDIT.md`、`6D-3_GIT_COMMIT_MANIFEST.md`、`6D-3_GIT_SUBMISSION_LOG.md`、`6D-3C_FRONTEND_RACE_FIX_REPORT.md`、相关 B1/B2/6D-3C 实施报告和独立审计。
- 前端：`requestGuard.ts`、`projects.ts`、8 个页面组件、`api/workflows.ts`、`api/client.ts`、`router/index.ts`、`Header.vue`、`staleResponse.test.ts`、`workflowConsole.test.ts`、`home.test.ts`、`package.json`、`tsconfig*.json`。
- 后端与模型：`workflow_step_runs.py` 服务/路由/schema，`workflow_locks.py`，`workflow_definitions.py`，`artifact_versions.py`，`prompt_files.py`，`config.py`、`main.py`，7 张工作流表和约束，`9c4e7b2a1d60` 迁移，相关 PostgreSQL/models/lock/prompt/step-run 测试与夹具。
- 6D-4：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`，并对照正式设计第 7、8.1、9、10 节和现有实现。
- Git 与 ZIP：提交父子链、快照摘要、`git status`、暂存区、审查 ZIP 成员与摘要（全部在内存中读取）。

## 3. 文档事实核对结果

| 核对项 | 结论 | 依据与说明 |
| --- | --- | --- |
| `/retry` 旧键与新 attempt 同键 | **准确** | 现有 `retry_step_run` 总是尝试插入：复用旧 attempt 键触发 `uq_workflow_step_runs_idempotency`，映射为 409；新 attempt 已存在后对旧行重放同键，先命中 `current.status != failed`，映射 422。两种情况都不返回已有 attempt。 |
| `loadSerial` 覆盖范围 | **准确** | `b93bdc2` 中工作流列表无代际，成果列表在等待后直接写，工作台 `scanProject` 在代际检查前写入，选题详情在等待后直接写且失败会清空。最终验收报告明确区分“已提交代码”和“工作区未提交修复”。 |
| P2/P3 数量 | **准确** | 按 `OPEN_ITEMS.md` 未关闭行重新计数：P0=0、P1=5、P2=29、P3=10；部分解决和待验证均计为未关闭。最终验收报告数字一致。 |
| 测试数据库名称 | **准确** | `conftest.py` 业务工作流库为 `wf6d3b_` + 16 位十六进制；锁 PostgreSQL 测试的连接用户和库均为 `wf_lock`，容器名 `wf6d3b-r1-*` 不改变数据库名。 |
| B2-3、6D-3C 独立审查原文 | **准确且仍待验证** | 仓库无单独 B2-3/6D-3C 审查 Markdown；ZIP 成员清单也确认无独立审查原文。实施报告中的外部审查引用不能替代仓库原文，OI-50 保持待验证。 |
| OI-R1、OI-R2、OI-R4 | **正确保持未关闭/拆分** | OI-R1 拆到 OI-22 仍未解决；OI-R2 仅窄范围关闭，OI-25 仍未解决；OI-R4 保留为 OI-41 部分解决。 |
| 模板版本并发 409 | **已降为 P2** | OI-01 为 P2；`create_workflow_definition_version` 仍用 `max(version)+1` 加唯一约束，失败方可收到 409，而非新建连续版本。 |
| 提示词 HTTP 读取 | **准确登记为未实现** | `router.py` 无提示词路由；`prompt_files.py` 只被模板校验引用格式，没有生产读取入口。OI-21 为 P1。 |
| `@types/node` | **最新清单分类正确** | `tsconfig.node.json` 的 `"types": ["node"]` 使用该包，最终验收和 OPEN_ITEMS 已将其归为构建配置依赖；历史全仓库审计仍保留旧 P3 判断，见 O-DOC-1。 |
| B1/B2 历史问题继承 | **完整** | B1 根 FD 祖先链接、CHECK 一致性、旧夹具、回滚失败、errno/close、监听器和测试边界均在 OPEN_ITEMS；B2-1 版本并发、B2-2 重试/回滚/归档/并发/前端刷新/冲突映射、B2-3 成果链和独立审查缺口均已继承。 |
| 实现、测试、验证、关闭用语 | **最新两文档基本区分正确** | 最新验收与 OPEN_ITEMS 未把已有测试写成已复跑，也未把未提交前端改动写成 `b93bdc2` 已完成。历史 `FULL_REPOSITORY_AUDIT.md` 仍有两处“已解决”过度结论，见 O-DOC-1。 |
| 明确排除项 | **完整** | 真实模型、Agent 自动执行、自动发布、任务队列/Redis、模型供应商表/`ai_invocations`、`VideoTask` 状态机、工作室库迁移、第八张业务表/用户/成员/Agent 配置、n8n 生产编排均明确排除。 |
| 未跟踪文件数量 | **历史口径准确，当前总数未在最终报告明确** | FULL_REPOSITORY_AUDIT 声明时点 92/93、提交清单 93、提交日志提交完成后 8 个 ZIP 均与其历史时点一致。当前审查开始实际为 14 个未跟踪项；最终验收第 38 行引用仓库外“工作包 E”，没有给出当前总数，见 O-DOC-2。 |

**6D-3_FULL_REPOSITORY_AUDIT.md 的时效问题**：它是 `f5c0b74` 时点的历史审计，其 92/93 未跟踪计数和旧 HEAD 在历史语境下成立；但它仍保留与最新结论矛盾的表述：把 `@types/node` 记为可能多余的 P3（第 244、287 行）、把模板并发列为 P1（第 257、285 行）、把“同键并发领取”标为已解决（第 260 行，实际测试用 `race-1`/`race-2` 两把不同键）、把成果回滚标为已解决（第 262 行，校验和失败发生在成果插入前）。最终验收报告和 OPEN_ITEMS 已纠正实质结论，但四份文档之间没有明确的“历史快照/已被取代”标记。

## 4. 前端竞态修复审查结果

`createRequestGuard()` 本身设计正确：`next()` 递增代际，`active(token)` 同时检查组件是否释放，组件卸载通过 `onScopeDispose` 作废，计数器不重置。页面加载、选题/成果/审核详情分别使用独立守卫，旧的列表响应、错误和 `finally` 在正常加载路径上不会覆盖新代际。

| 页面 | 守卫与结论 |
| --- | --- |
| DashboardView | 同一页面加载共用一个守卫；`scanProject` 改为返回结果后再写状态，旧项目迟到结果/失败被丢弃。**通过**。 |
| ArtifactsView | 页面、成果列表、审核历史分别使用三个守卫；项目/选题切换能丢弃旧列表和旧审核。**加载路径通过**，但提交失败分支有 O-FE-2。 |
| IdeasView | 列表与详情分别使用守卫；详情返回前后能阻止过期详情写回，保存按钮在详情未就绪时不出现。**加载与保存路径通过**，归档失败分支有 O-FE-2。 |
| WorkflowListView | 单列表守卫能阻止项目切换后的旧列表覆盖。API 本身仍返回工作区级列表，不按项目过滤；这与文档一致。**通过**。 |
| ReviewsView | 列表与审核历史守卫正确；但审核失败分支没有校验当前选中条目，见 O-FE-2；且无迟到响应用例。 |
| AssetsView | 列表守卫能丢弃旧项目/旧筛选结果；归档失败分支没有校验当前素材，见 O-FE-2；且无迟到响应用例。 |
| WorkflowConsoleView | 执行加载和重载有代际；动作调用记录实例/步骤/成果 id。但组件完全不读取当前项目选择，切换全局项目后仍显示并允许操作旧项目的执行页，见 O-FE-1。 |
| SettingsView | 健康检查有独立守卫，组件卸载后不写回；没有独立迟到响应测试，但未发现可证明的竞态缺陷。 |

现有 `staleResponse.test.ts` 的 8 项测试覆盖：旧项目迟到成功、旧项目迟到失败、旧选题详情迟到、旧成果列表迟到、旧 `finally` 不关闭新 loading、组件卸载后返回、工作流列表项目切换、保存目标不落到旧选题。它没有覆盖 ReviewsView、AssetsView、WorkflowConsoleView、SettingsView 的各自迟到成功/失败/卸载。未单独测试本身不等于有缺陷；本次对 O-FE-1 和 O-FE-2 的判定来自源码可复现路径，而不是测试缺口本身。

**前端修复结论：不通过。** 列表代际修复有效，但仍存在一个跨项目修改漏洞（P1）和一组同项目实体切换后的过期失败/刷新问题（P2）；`6D-3C_FRONTEND_RACE_FIX_REPORT.md` 第 23 行“选中项变化后不再把失败写进新页面”的描述与实现不完全一致。

## 5. 测试证据与未验证范围

本次实际执行：

- `./node_modules/.bin/vitest run --cache=false --fsModuleCache=false --no-file-parallelism`：**3 个文件、20 passed**（`home.test.ts`、`workflowConsole.test.ts`、`staleResponse.test.ts`）。
- `./node_modules/.bin/vue-tsc --noEmit -p tsconfig.app.json`：通过。
- `./node_modules/.bin/vue-tsc --noEmit -p tsconfig.node.json`：通过。
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -q --tb=short tests/test_health.py tests/test_initial_migration.py tests/test_models.py tests/test_b2_scope.py tests/test_workflow_locks.py tests/test_prompt_files.py`：**59 passed，1 warning**（Starlette/httpx 弃用提示），未启动数据库、未执行迁移。
- `git diff --check` 与 `git diff --cached --check`：无输出。

未执行或未能独立验证：

- **未运行 `npm run build`**：该命令会覆盖 `apps/web/dist/` 并可能写入 `node_modules/.tmp/*.tsbuildinfo`。现有 `dist/assets/index-BGsLjQem.js` 和 `index-DaPjuXAP.css` 文件仍在，但文件名不等于本次重新构建验证。
- **未运行数据库后端测试**：环境中的 Docker 守护进程返回权限拒绝，无法启动 `workflow_pg` 与 `test_workflow_locks_postgres.py` 的一次性容器。因此最终验收报告所记“隔离 pytest 119 passed”仍是历史记录，本次未复现，后端的真实 PostgreSQL 并发、事务回滚和锁超时行为标为未重新验证。
- 未连接工作室数据库，未执行 Alembic 迁移，未执行真实模型/Agent/视频生产流程，未做浏览器点击和移动布局复验。

## 6. 6D-4 事务、幂等、并发和安全设计审查

### 6.1 锁顺序与事务边界

4A、4B 从 `_lock_execution` 进入时，顺序为 `project -> content_idea -> workflow_definition -> workflow_instance -> workflow_step_run`；step run id 按升序加锁，实例锁在插入新 attempt 前持有，插入后不回头锁更早资源。4C 不获取业务行锁，也不进入 `workflow_write`。

**结论：计划没有要求修改 `workflow_locks.py`，方向正确。** 但需要落实到实现：4A/4B 的取消、恢复、重试都必须在同一入口取锁；不能在持有 step run 锁后再锁实例或项目。`workflow_write` 回滚失败会覆盖原异常的 OI-43 是既有 P2，本批不在锁模块中顺手处理。

### 6.2 4A 重试幂等

正确的部分：唯一约束作用域已明确为 `(workspace_id, workflow_instance_id, workflow_step_id, idempotency_key)`；旧 attempt 键与新 attempt 重放被明确区分；并发请求由实例/步骤锁串行化，数据库唯一约束作为后路；插入和实例恢复若在同一事务失败可整体回滚；`succeeded`/`cancelled` 显式重跑继续留给 OI-06。

未解决的关键问题：

1. **键归属规则错误**：计划第 53-57 行规定“找到的行是同一步骤上的另一行就返回它”，会把任意旧 attempt 的键当成成功回放。例：attempt 1 使用 `K1` 失败，attempt 2 使用 `K2` 失败；调用 `POST /retry/{attempt2}` 并传入 `K1`，按该规则将返回 attempt 1 的 200，而正确结果应是旧键 409。若传入后续 attempt 的键，也不应无条件返回 200。
2. **200/201 与回滚后的读取合同未落到接口**：当前路由静态声明 `status_code=201`（`api/v1/workflow_step_runs.py:250`），服务只返回 `WorkflowStepRun`，无法在回放时选择 200。当前 `_write`（`services/workflow_step_runs.py:156-168`）在事务内把三类 `IntegrityError` 直接映射为 `StepRunConflictError`，计划要求的“回滚后开新事务读现有行”需要明确调整调用边界，而不是在已失败事务里继续查询。
3. **锁超时与“同键并发返回 200”存在边界**：`workflow_write` 固定 `lock_timeout='2s'`，第二个同键请求在先到事务超过 2 秒时可能收到 409 `lock_timeout`，不会得到 200。计划应明确这是可重试的暂时结果，或在回滚后做有界的重新读取，不能宣称任何并发情况下都必然 200。
4. **并发恢复的键碰撞顺序未闭合**：恢复事务先终态化旧行再插入新键；若新键与同步骤既有行冲突，必须先决定回滚整个事务还是回放已有行，不能在旧行已改成 `failed`、却没有新活动行时提交。

### 6.3 4B 取消与超时恢复

正确的部分：取消与成功都经 `_lock_execution`，锁串行化可保证一方先提交；取消只改活动 attempt，不新增 attempt，不改已成功/失败行；实例 `draft` 可保持 `started_at` 为空；恢复要求旧行仍为 `running`、先条件终态化再插入新 `running` 行，活动唯一索引不会留下两条活动行；迟到成功/失败按状态条件更新拒绝；插入/汇总失败在同一事务回滚。

阻断问题：

1. **没有可靠的超时判定依据**：现有表没有 `deadline`、租约、心跳或 worker 失效字段；计划也没有定义由谁、依据什么把一条 `running` 行视为超时。仅由调用方请求 recover 就能把任意仍运行的 attempt 强行改成 `failed`，未来接入模型时可能把仍在正常调用模型的 worker 替换掉，造成重复外部调用/费用。当前代码使用进程 `datetime.now(UTC)`，不能作为多实例或跨机器超时裁决的唯一时间依据。
2. **未区分用户取消、执行超时、进程崩溃和人工恢复**：计划把“调用方要求放弃”与超时/中断恢复放在同一 recover 流程中，缺少不同原因码、授权边界和恢复触发规则。仅用 `running` 状态不能区分健康执行和 worker 已死亡。
3. **活动槽位可能长期占用**：没有自动检测或调度器时，worker 崩溃留下的 `running` 行只能靠人工触发 recover 才能释放；在无人调用 recover 的情况下，它不会自行结束，活动唯一索引会一直挡住该步骤的新尝试。
4. **取消边界和恢复幂等合同需补充**：两步骤流程在第 1 步成功后、第 2 步领取前，实例为 `running` 但没有活动 attempt；取消必须允许 0 条 attempt 更新并只要求实例条件更新命中 1 行。计划中“条件更新行数不是 1 就回滚”的文字需明确只约束实例更新，不能被实现成要求至少一条活动行。恢复请求的幂等重放、同键碰撞、HTTP 状态码和原因字段也未定义。

### 6.4 4C 提示词安全根与 HTTP 读取

正确的部分：根路径只来自服务端配置，请求不能传入根；启动期拒绝祖先符号链接和不可用根；读取逐段使用 `dir_fd`、`O_NOFOLLOW`、`O_DIRECTORY`、`O_CLOEXEC`，最终只从文件描述符读取并核对普通文件/设备和 inode；不使用 `realpath()` 后按路径重开；沿用整段键校验和大小限制；测试覆盖祖先符号链接、目录替换、`..`、绝对路径和反斜杠。

实施前条件：

1. **固定锚点尚未命名**：计划只说“从固定锚点逐级打开”。必须明确锚点本身如何获得、配置根是仓库 `prompts/` 还是可配置目录、每级路径如何从锚点打开，避免实现者用 `Path.resolve()` 或直接按绝对路径 `os.open()` 重新引入祖先符号链接窗口。
2. **根 FD 生命周期未定义**：需明确由谁在进程启动时打开并缓存、进程失败时如何关闭已打开的中间 FD、应用关闭时如何关闭、请求读取是否借 FD 而不关闭、测试如何注入临时根；当前 `main.py` 在导入时构造单例应用，不能把全局 FD 的清理留给请求函数。
3. **HTTP 权限与作用域需写成合同**：路由必须依赖 `get_local_workspace`，拒绝客户端 `workspace_id`；当前 `prompts/` 是工作区级共享库而非项目私有目录，应在文档中明确“同一工作区所有项目可读取同一提示词库”。未来多工作区/多租户前不能沿用单一全局根 FD 作为跨工作区授权边界。
4. **错误映射不完整**：计划只明确非法键、404 和符号链接的两三种状态，还需固定超限、编码错误、非普通文件、权限/资源不足、根不可用等 HTTP 状态码，并确保错误体和日志不含路径或文件内容。

### 6.5 编码前应解决的数据库与 API 合同

- 4A 可以使用现有 `uq_workflow_step_runs_idempotency`、`uq_workflow_step_runs_attempt`、`uq_workflow_step_runs_one_active` 完成，不必然需要迁移；但必须先把“直接后继 attempt”的键归属规则、200/201 返回结构、锁超时重试规则写清楚。
- 4B 的并发/回滚可以先使用现有列实现人工恢复，但若要支持自动超时、worker 失联检测或 lease，现有表没有对应字段，**需要在编码前重新做架构决策；如果是自动超时，不应继续声称“不新增迁移”**。
- 4C 的根 FD 和错误合同不需要数据库迁移，但需要明确配置、生命周期和单一工作区/工作区级提示词作用域；不能把 HTTP 路由放在根 FD 装配和关闭保证之前。

## 7. P0/P1/P2/P3 问题清单

本报告独立发现的级别统计：**P0=0，P1=3，P2=5，P3=1**。既有 `6D-3_OPEN_ITEMS.md` 的 0/5/29/10 是另一套未关闭清单，两者不混算。

### P0

无。未发现密钥进入提交、工作室数据库被连接或迁移被执行、或者已提交事务存在已证实的数据破坏。

### P1

#### O-FE-1：工作流执行页不跟随项目切换，仍可修改旧项目实例

- **文件/位置**：`apps/web/src/views/WorkflowConsoleView.vue:24-44`（未读取 `projectId`，只用路由 `instanceId`）、`:140-161`（`runAction` 只校验 `instanceId`）、`:301-358`（按钮未绑定当前项目）；`apps/web/src/api/workflows.ts:71-84`（`ExecutionView` 缺少后端实际返回的 `project_id`）；后端返回字段见 `apps/api/app/api/v1/workflow_step_runs.py:92-104`。
- **触发条件**：在 `/workflows/{实例A}` 打开项目 A 的实例，使用顶栏把当前项目切到 B；页面不重载、不禁用，点击领取/开始/成功/失败/重试/提交/审核，请求仍使用实例 A、步骤/成果 A 的 id。
- **实际风险**：用户已切换到项目 B，却仍能修改项目 A 的实例、成果或审核状态，违反项目上下文隔离，属于可复现的跨项目陈旧实体操作。
- **修复建议**：在 `ExecutionView` 补 `project_id`，在 `WorkflowConsoleView` 监听 `projectId`；发现实例项目与当前项目不一致时清空执行视图、禁用操作或导航回实例列表；所有动作在点击时记录并同时校验 `instanceId + projectId`。
- **是否阻断下一批次**：**是，阻断前端过期响应修复验收**；不直接阻断 6D-4 后端编码。

#### O-4A-1：4A 会把他步旧键/无关键当作 200 回放

- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:53-60`（按 key 查找后“找到同一步骤另一行即返回”）；当前实现参照 `apps/api/app/services/workflow_step_runs.py:494-545`。
- **触发条件**：同一步骤先有 failed attempt 1（键 `K1`），再有 failed attempt 2（键 `K2`）；调用 `/retry/{attempt2}` 并提交 `K1`。按计划会找到 attempt 1 并返回 200；提交后续 attempt 的键也同样绕过了旧键拒绝。
- **实际风险**：幂等合同被破坏，调用方会把旧 attempt 或无关键误认为新重试成功，无法安全实现重放语义；还可能与恢复事务的键碰撞处理互相污染。
- **修复建议**：只允许“直接重试后继”回放：查找行必须同时满足同一步骤、`attempt_number == parent.attempt_number + 1`、`trigger == 'retry'`，且不早于父行；父行自己的键、更早行键和跳跃行键均返回 409；无行且最新仍是父行才插入并返回 201；无行且最新已变化返回 422。无需仅为此增加迁移，但要用真实双 Session 测试锁定。
- **是否阻断下一批次**：**是，阻断 4A 实施。**

#### O-4B-1：超时恢复没有可靠的时间判据或 worker 失效判据

- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:81-100`；现有模型 `apps/api/app/models/workflow_step_run.py` 无 deadline/lease/heartbeat 字段，现有时间使用见 `workflow_step_runs.py:348-349, 412-414, 466-468`。
- **触发条件**：执行 worker 仍在等待模型响应或正常处理中，任意调用方请求 recover，仅凭目标行为 `running` 就被终态化并插入新 `running` 行；或者 worker 崩溃后无人触发 recover，旧 `running` 行永久保留。
- **实际风险**：真实模型接入后可能并发执行两次外部调用、重复计费或重复写入外部副作用；没有超时/失联检测时活动唯一索引可长期阻塞步骤，且系统无法区分“超时”“崩溃”“人工放弃”。
- **修复建议**：在编码前增加架构决策：定义权威时钟（优先数据库时间）和超时/租约/心跳及恢复触发方；至少将 `execution_timeout`、`worker_lost`、`manual_recovery` 与用户取消分开，并记录原因与操作主体。若需要自动超时或租约，评估新迁移；若只做人工恢复，则不能把它称为可靠的自动超时恢复。
- **是否阻断下一批次**：**是，阻断 4B 实施及真实模型接入。**

### P2

#### O-FE-2：同项目切换选中项后，旧操作失败仍写当前通知并触发刷新

- **文件/位置**：`apps/web/src/views/ArtifactsView.vue:188-205`（失败分支只校验项目/选题，不校验 `selected.id`）；`ReviewsView.vue:107-129`（失败分支只校验项目，不校验选中审核项）；`IdeasView.vue:164-182`（归档成功/失败只校验项目，不校验 `detailId`）；`AssetsView.vue:108-126`（归档只校验项目，不校验素材 id）。
- **触发条件**：在项目 A 的成果/审核/选题/素材列表中发起提交、审核或归档；请求未返回时在同一项目内点击另一条记录，然后旧请求失败。旧回调仍写入 `notice` 并调用 `load()`，新选中项被刷新或通知覆盖。
- **实际风险**：用户看到属于旧记录的过期错误，当前列表/选中项被不必要地重新加载；与修复报告第 23 行“选中项改变后不写失败”不一致，影响 OI-41 的部分解决结论。
- **修复建议**：动作点击时保存当前实体 id 和上下文代际；成功和失败分支都同时校验 `mounted + projectId + ideaId + 当前实体 id`，不匹配时只结束 `busy`，不写 `notice`、不调用 `load()`。补充可控 Promise 测试。
- **是否阻断下一批次**：不阻断后端 6D-4；**阻断宣称前端竞态修复完全通过**。

#### O-4A-2：4A 并发/HTTP 合同与当前 `_write` 结构未闭合

- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:53-60, 144-150`；`apps/api/app/services/workflow_step_runs.py:156-172`（`_write` 在事务内映射 `IntegrityError` 并回滚）；`apps/api/app/api/v1/workflow_step_runs.py:250-262`（静态 201）；`apps/api/app/services/workflow_locks.py:54-55`（2 秒锁超时）。
- **触发条件**：两个同键重试并发，前一个事务持有锁超过 2 秒，后一个在唯一约束补偿读取之前先得到 `55P03` 并映射 409；或实现者沿用 `_write` 在已失败事务内继续按键查询。若实现者为回放返回处理不当，还会把 201 固定写死。
- **实际风险**：同键并发不一定得到计划声称的 200；唯一冲突后的补偿读取可能失去约束信息或触发 `InFailedSqlTransaction`；API 客户端无法依赖稳定状态码。
- **修复建议**：把服务返回值改为同时表达 `created/replayed`，路由按结果设置 200/201；明确唯一冲突后的新事务读取责任；明确 `lock_timeout` 是可重试 409，或在不改锁模块的前提下做有界重读；增加同键/不同键/锁超时/唯一冲突四类测试。
- **是否阻断下一批次**：**是，阻断 4A 实施。**

#### O-4B-2：取消零活动行和恢复键碰撞/幂等合同未写清

- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:64-100`（取消步骤 5-7、恢复步骤 4-5）。
- **触发条件**：两步骤实例在第 1 步成功后、第 2 步领取前取消，活动 attempt 数为 0；若实现把“行数不是 1 就回滚”应用于 attempt 更新，会错误拒绝合法取消。恢复时新键撞上同步骤已有 attempt 键，若先改旧行再按键回放，可能提交“旧行已 failed、无新活动行”；同一恢复请求重放也没有状态码/幂等规则。
- **实际风险**：合法取消失败或误判；恢复碰撞造成零活动行或错误 200；客户端无法判断重试恢复是否安全。
- **修复建议**：文档明确实例 `draft/running` 取消允许 0 到多个活动 attempt，实例更新必须命中 1 行；恢复先完成全部键查找/冲突判定与事务回滚边界，再决定终态化与插入；定义恢复幂等状态码、原因码和同键重放行为。
- **是否阻断下一批次**：**是，阻断 4B 实施。**

#### O-4C-1：4C 的根锚点、FD 生命周期、授权和错误映射仍需写死

- **文件/位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:102-114, 168-180`；当前 `apps/api/app/services/prompt_files.py:69-95, 136-143` 按传入 `Path` 打开根，`apps/api/app/main.py:8-20` 采用导入时 `create_app()`，`apps/api/app/api/deps.py:26-39` 提供单本地工作区依赖。
- **触发条件**：实现者按“固定锚点”文字自行选择启动路径；配置路径含祖先符号链接；请求函数复用缓存根 FD 时沿用当前 `finally` 关闭根；或新增路由未绑定 `get_local_workspace`/未明确提示词是工作区级共享库。
- **实际风险**：安全边界可能在根启动阶段被绕过，缓存 FD 被请求关闭或泄漏，多工作区扩展后出现跨工作区读取；错误响应可能把不可用/权限/编码问题错报为 404/符号链接。
- **修复建议**：在编码前把锚点打开算法、配置合法性、FD 所有权/启动失败清理/进程关闭、请求只在最终 FD 上读取、路由 `get_local_workspace` 依赖、拒绝客户端 `workspace_id`、超限/编码/权限/资源耗尽错误码写入计划，并保留临时 FD 注入测试。
- **是否阻断下一批次**：**是，作为 4C 开工条件**；补齐后可独立与 4A 并行，不需要改 `workflow_locks.py`。

#### O-DOC-1：历史审计与前端修复报告的残留过度结论

- **文件/位置**：`docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md:244, 257-262, 280-287`；`docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md:23`；`docs/architecture/6D-3_OPEN_ITEMS.md:49`。
- **触发条件**：读者把历史全仓库审计当作最新结论，或按修复报告第 23 行认为所有选中项切换都已阻断旧动作失败回写。
- **实际风险**：历史文档仍称“同键并发领取已解决”“成果插入失败回滚已解决”和“@types/node 可能多余”，与最新代码/清单冲突；前端报告与 O-FE-2 的实际路径不一致，可能造成后续验收误判。
- **修复建议**：在最新验收文档中明确把 FULL_REPOSITORY_AUDIT 标为历史快照/已被 OPEN_ITEMS 取代；修正前端报告和 OI-41 描述，待 O-FE-1/O-FE-2 修复后再关闭。
- **是否阻断下一批次**：不阻断 6D-4 编码；阻断 6D-3 文档“已全部修订”的结论。

### P3

#### O-DOC-2：当前未跟踪文件总数没有在最终验收文档中明示

- **文件/位置**：`docs/architecture/6D-3_FINAL_ACCEPTANCE_REPORT.md:38`。
- **触发条件**：按最终验收单独核对当前工作区时，只看到“新增的前端文件和两份新文档另计，以工作包 E 的 git status 为准”，仓库内没有工作包 E 的定义，也没有当前总数。
- **实际风险**：当前未跟踪 14 项（8 ZIP + 2 前端 + 4 文档；本次新增报告后为 15 项）需要读者自行推断；历史 92/93 与当前计数容易被混用。
- **修复建议**：在后续文档修订中写明统计时点和精确路径清单；保留历史审计的 92/93、提交日志的 8 ZIP 和当前工作区计数的时间戳区分。
- **是否阻断下一批次**：否。

## 8. 4A、4B、4C 分批准入结论

| 批次 | 准入 | 结论与条件 |
| --- | --- | --- |
| 6D-4A 重试幂等与执行回归 | **不通过** | 先修复 O-4A-1（直接后继键归属，旧键 409）、O-4A-2（200/201 返回结构、唯一冲突后新事务读取、锁超时合同）；补同键并发、不同键并发、旧键、重放和回滚测试。现有唯一约束和锁顺序可保留，不需要为 4A 新增迁移。 |
| 6D-4B 取消与超时恢复 | **不通过；且必须等待 4A 实现与验收** | 4A 的键规则被恢复事务复用，两者还改同一服务/路由文件，不能并行。先解决 O-4B-1 的超时/租约/数据库时钟/worker 失联与原因区分，再解决 O-4B-2 的零活动取消、恢复幂等和键碰撞顺序；若采用自动超时，先决定是否需要迁移。 |
| 6D-4C 提示词根与 HTTP 读取 | **有条件通过** | 核心安全机制（缓存根 FD、逐段 openat、O_NOFOLLOW、FD 读取、请求不可选根、大小限制、不可跟随祖先）正确；编码前必须补齐 O-4C-1 的四项合同。4C 与 4A/4B 无共享业务文件，补齐条件后可与 4A 并行，不需要修改 `workflow_locks.py`。 |

关于独立边界：4A 应单独一个提交/验收回合；4B 在 4A 之后另开提交/验收回合，回滚到 4B 前仍保留 4A；4C 文件独立，可单独提交和回滚。每批都需要自己的隔离 PostgreSQL/Vitest 证据，不能用外部探针替代仓库回归测试。

不阻断 6D-4 的事项：模板版本并发 409（OI-01 P2）、分页和 100/20 条上限（OI-10、OI-11、OI-33 至 OI-36、OI-39）、P3 清理项、移动布局复验、前端页面补充测试。前端未覆盖的 ReviewsView/AssetsView/WorkflowConsoleView/SettingsView 迟到成功、失败和卸载用例应作为独立补充任务；在 O-FE-1/O-FE-2 修复后再验收，不能仅靠接上守卫就关闭 OI-41。

## 9. 真实模型接入的前置门槛

在真实 GPT/DeepSeek 或任何模型供应商接入前，必须满足：

1. 4A 完成并通过独立审查：旧键 reused 409、首次新键 201、直接后继同键重放 200、并发只留一行，事务回滚无孤儿。
2. 4B 完成并通过独立审查：明确的超时/失联判据和权威时钟，区分用户取消、执行超时、worker 崩溃和人工恢复；取消/成功/恢复并发有唯一终态；活动槽位不会无检测地永久占用。
3. 4C 完成并通过安全审查：可信根 FD 有固定锚点、启动失败/关闭生命周期完整，逐段 `openat` 与最终 FD 读取生效，HTTP 路由仅限本地工作区且明确提示词作用域。
4. 模型执行遵守短事务边界：事务内不读提示词、不调用模型、不持有行锁等待模型；使用领取/开始短事务、事务外调用、结果短事务。
5. 外部副作用要有与数据库幂等分离的策略：数据库拒绝迟到结果不等于外部调用没有发生；真实模型接入前需定义执行 token/租约或供应商侧幂等/去重，避免恢复后重复调用和重复计费。
6. 不修改工作室库、不执行新迁移，除非单独批准；Agent 自动执行还需先决定 OI-06（已成功步骤重跑边界）和停止条件。视频生产与 `VideoTask` 状态机继续留在 6D-4 之外。

## 10. 建议下一步执行顺序

1. **先修前端上下文**：处理 O-FE-1（工作流控制台绑定当前项目）和 O-FE-2（四个动作失败分支按实体 id 裁决），补 ReviewsView、AssetsView、WorkflowConsoleView、SettingsView 的迟到成功/失败/卸载测试；保留本轮 20 项通过基线。
2. **再改 6D-4 设计文档，不写业务代码**：补齐 4A 的直接后继键规则和动态 200/201；补齐 4B 的权威时钟/租约/原因码/零活动取消/恢复幂等；补齐 4C 的固定锚点、FD 生命周期、工作区权限和错误映射。把历史 FULL_REPOSITORY_AUDIT 标为历史快照并修正前端报告口径。
3. **重新独立审查 6D-4 设计**：确认没有新的键归属、超时、FD 生命周期或接口合同问题后，才开始 4A。
4. **按顺序实施**：4A → 独立验收；4C 条件满足后可与 4A 并行；4A 验收后再做 4B。每批只运行隔离环境测试，保持 `workflow_locks.py` 不变。
5. **最后处理非阻断项**：模板版本并发、分页、移动端和 P3 清理另行排期；真实模型、Agent 自动执行、视频生产继续禁止提前接入。

## 11. 最终保护性检查

- HEAD 仍为 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`，分支仍为 `main`。
- 暂存区为空；`git diff --cached --stat` 无输出。
- 已跟踪未暂存差异仍只有审查开始时的 10 个前端文件，统计保持 `10 files changed, 284 insertions(+), 122 deletions(-)`；`apps/api`、迁移、`workflow_locks.py`、既有文档均无已跟踪修改。
- `workflow_locks.py` SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。
- 当前未跟踪项为 15 项：审查开始时的 14 项加且仅加本报告 `docs/architecture/6D-3_6D-4_INDEPENDENT_AUDIT.md`。本报告未被暂存、未提交。
- 8 个审查 ZIP 全部存在，且审查前后 SHA-256 全部一致；未删除、移动、覆盖或解压。
- 未执行 Git commit、reset、clean、checkout、restore 或 stash；未启动真实模型、Agent、视频生产或连接工作室数据库。
