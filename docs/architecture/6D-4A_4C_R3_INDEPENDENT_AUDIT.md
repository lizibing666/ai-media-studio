# 6D-4A + 6D-4C + 6D-3C R3 独立验收报告

日期：2026-12-18。审查基线 HEAD：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。

审查对象是当前工作区的真实文件，不以实施报告或 ZIP 描述代替代码与测试证据。本次为只读审计：未修改业务代码、测试、配置、迁移或任何已有报告，未执行 `git commit`、`reset`、`checkout`、`clean`、`stash`，未移动、覆盖或删除既有 ZIP。新增文件只有本报告及审计 ZIP。

本次没有执行 Alembic，也没有连接工作室数据库。真实 PostgreSQL 用例均通过 `apps/api/tests/conftest.py:34-140` 的 `workflow_pg` 夹具启动无数据卷的一次性 `postgres:16.16-alpine3.25` 容器：随机高位端口、`wf6d3b_` 临时库名、仅监听 `127.0.0.1`、与会话配置的数据库 URL 比较但从不连接，测试结束执行 `docker rm -f`。建表使用 `Base.metadata.create_all`，不执行迁移脚本。

## 结论摘要

| 范围 | 结论 | 核心判断 |
| --- | --- | --- |
| A. 6D-4A | **有条件通过** | 重试幂等核心合同已正确落地，44 项重试/执行测试通过，真实数据库自产 `40001` 探针也通过；但存在 1 项新的 P2 提交后残留只读事务问题，且计划第 4 节标给 4A 的若干历史回归项仍未补齐。当前不能记为正式验收通过。 |
| B. 6D-4C | **有条件通过** | 可信根 FD、逐段 `openat`、`O_NOFOLLOW`、请求副本与 1 MiB 实际读取上限均正确，未发现越界读取或客户端选根绕过；但提示词测试在真实竞态下不能稳定通过（既有 OI-46 本轮实际失败），且缺少“根目录打开后被换成符号链接”的强制回归用例。 |
| C. 6D-3C R3 | **通过** | 动作令牌严格单调，A→B→A 不复用；迟到成功、失败、`finally`、项目/实例切换和卸载均受保护；不同目标可并行；43 项 Vitest 与 `vue-tsc` 均通过。 |

本轮新发现问题计数：**P0=0，P1=0，P2=1，P3=1**。既有 `docs/architecture/6D-3_OPEN_ITEMS.md` 未关闭台账仍为 **P0=0，P1=2，P2=27，P3=9**；去重合计为 **P0=0，P1=2，P2=28，P3=10**。

## A. 6D-4A 结论

**结论：有条件通过。** 核心重试幂等、直接后继判定、状态矩阵、旧/新 attempt 隔离、约束名区分、`READ COMMITTED` 校验、B1 锁顺序和事务回滚均由代码与隔离 PostgreSQL 测试支持；未发现能造成重复 attempt、孤儿 attempt、错误成果归属或把其他唯一约束误判成幂等成功的 P0/P1 缺陷。

不能记作无条件通过的原因有两类：

1. 新的 P2：`_commit_write` / `_commit_read` 在显式提交后调用 `session.refresh()`，会立即开启新的事务。实测 `retry_step_run` 返回时 `session.in_transaction()` 为真，与合同 `6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:131` 要求的“`get_db()` 只能遇到一个已经结束的事务”不符，也与 `6D-4A_IMPLEMENTATION_REPORT.md:13` 的报告口径不完全一致。
2. 历史范围的未关闭项：计划第 4 节 `6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:536-549,565` 把若干执行回归明确标成 4A，但当前仓库仍缺同键并发领取（OI-22）、成果插入后汇总失败回滚（OI-25）、领取侧实例更新失败回滚（OI-26）、归档/跨工作区完整矩阵（OI-27）、双实例版本链（OI-28）以及领取锁超时（OI-08）等用例。这些是历史台账项，不计作本轮新缺陷，但按现有书面范围会阻断 4A 的正式验收完成。

### A.1 逐项核对

| 检查项 | 结果 | 代码与测试证据 |
| --- | --- | --- |
| 同键并发最多一个 attempt，其他请求回放 | **通过** | `workflow_step_runs.py:767-828` 用 B1 锁串行写入并对 `uq_workflow_step_runs_idempotency` 做回滚后只读回查；`test_workflow_step_runs.py:742-776` 双 Session 并发得到 `created` 一真一假、同一 id、两行（父+一个后继）。 |
| 不同新键并发只一个成功 | **通过** | 第二请求在实例锁后重新读最新行，发现最新已不是父行则抛 `StepRunTransitionError`；`test_workflow_step_runs.py:779-811` 双 Session 结果为一个成功、一个转换失败，只保留胜者一行。 |
| 父键、跳跃键、非直接后继被拒绝 | **通过** | `workflow_step_runs.py:638-647` 同时校验不同 id、同工作区/实例/步骤、`attempt_number == parent + 1`、`trigger == 'retry'` 和键相等；父键与跳跃键用例见 `test_workflow_step_runs.py:900-914,983-999`。实现也拒绝更早 attempt 和非 `retry` 触发行；现有仓库未单列这两类的构造测试，但逻辑条件完整。 |
| `failed` / `succeeded` / `cancelled` / `draft` 状态矩阵 | **通过** | `workflow_step_runs.py:716-764` 与 `:727-735` 区分已关闭实例、draft 和最新父行；`test_workflow_step_runs.py:814-883` 覆盖重开 failed、保持 running、succeeded/cancelled 同键 200 与新键 422、draft 422。 |
| 迟到旧成功/失败不会改新 attempt 或实例 | **通过** | `succeed_step_run` / `fail_step_run` 在 `workflow_step_runs.py:442-538` 先走同一 `_lock_execution`，条件更新同时带原 run id、工作区、`status='running'`；`test_workflow_step_runs.py:1266-1552` 覆盖旧/新成功失败交错及仍运行父行与重试并发。 |
| 成果不会错误归属旧 attempt | **通过** | 成果只在条件更新命中 1 行后、用 `producing_step_run_id=run.id` 插入（`workflow_step_runs.py:479-488`）；`test_workflow_step_runs.py:1266-1465` 断言成果只挂在新 run，旧行状态和错误文案不变。 |
| 实例状态更新失败时无孤儿 attempt | **通过（重试侧）** | `session.flush()` 后 `_reopen_failed_instance` 行数不为 1 即抛错，外层 `workflow_write` 回滚（`workflow_step_runs.py:650-664,751-764`）；`test_workflow_step_runs.py:1223-1265` 注入更新 0 行，断言无新 attempt。领取侧同类场景仍对应历史 OI-26。 |
| `23505` 严格按约束名区分 | **通过（重试路径）** | `_diagnostic_constraint` 只信 psycopg `orig.diag.constraint_name`（`workflow_step_runs.py:541-562`）；无名称映射 500，不再回查。`test_workflow_step_runs.py:917-1085` 对幂等、attempt、one-active、父键冲突和无名称情况均有断言。旧 `_write` 的文本兜底只存在于既有领取/结果路径，不会把其他唯一错误当作幂等 200。 |
| `40001` 限制与不确定提交 | **通过（实现）** | `_commit_write` / `_retry_write_once` 只对 commit 或写入期 `40001` 进入 `_SerializationFailure`，确认回滚后最多重试一次；第二次转 409（`workflow_step_runs.py:574-582,767-828`）。非 `40001`、提交异常和回滚失败不重放。仓库用例见 `test_workflow_step_runs.py:1087-1212`；它们明确是 Session 主动注入 SQLSTATE，不是自然并发产生。审计另用一次性 PostgreSQL 延迟约束触发器让数据库自身产生 `40001`，确认一次重试成功、两次返回 `SerializationConflictError` 且无新行。 |
| `READ COMMITTED` 检查真实生效 | **通过** | `_require_read_committed` 在写入前执行 `SHOW transaction_isolation` 并精确比较 `read committed`（`workflow_step_runs.py:597-606`）；`db/session.py:11-15` 没有改写隔离级别；`test_workflow_step_runs.py:722-726` 直接对隔离 PostgreSQL 校验。 |
| B1 锁顺序、锁超时和事务边界 | **有条件通过** | `_lock_execution` 按项目→选题→模板→实例→按 id 排序 step runs（`workflow_step_runs.py:255-299`），未改 `workflow_locks.py`（SHA-256 与报告一致），`55P03` 映射 `lock_timeout` 且不补偿读取（测试 `:1554-1592`）。但提交后 `refresh()` 开启只读事务，见 D-01。既有 OI-43（回滚失败覆盖原异常）未改。 |
| 是否只验证 mock 而不验证真实数据库 | **未发现该问题** | `workflow_pg` 是真实 PostgreSQL 16.16；并发、唯一约束、锁超时、迟到结果和实体状态均查真实行。唯一明确使用故障注入的是 `40001` / 不确定提交/回滚失败分支，报告第 75 行也如实说明。 |

### A.2 `40001` 测试性质判定

`test_workflow_step_runs.py:660-669` 的 `_serialization_error` 和 `_uncertain_error` 是构造的 SQLAlchemy `OperationalError`，`:1087-1212` 替换 `Session.commit()` / `rollback()` 主动注入异常。它们**不是自然并发序列化冲突测试**，也不能证明 PostgreSQL 在真实提交失败后的驱动映射；实施报告已明确这一点，没有虚假表述。这些测试足以证明服务层控制流：SQLSTATE 识别、提交边界、回滚确认、最多一次重试和第二次 409。

为了核实真实驱动和数据库行为，本次审计在临时 PostgreSQL 16.16 中用 `DEFERRABLE INITIALLY DEFERRED` 约束触发器在 commit 阶段产生真实 SQLSTATE `40001`（不使用 mock）：第一次 commit 被数据库拒绝，服务确认回滚后以同一键重试，第二次提交成功，最后该实例为父行 + 一个 attempt 2；连续两次由数据库产生 `40001` 时抛出 `SerializationConflictError`，实例仍只有父行。该探针支持“当前服务层异常处理正确”的判断，但探针不属于仓库回归测试；后续可考虑把数据库生成的 `40001` 纳入 CI。

## B. 6D-4C 结论

**结论：有条件通过。** 安全边界实现正确，未发现路径穿越、符号链接逃逸、祖先符号链接跟随、客户端指定根目录、请求间关闭共享根 FD 或超过 1 MiB 仍被完整读取的问题。不能记为无条件通过的原因在测试证据质量：既有 OI-46 的两个真实替换竞态测试本轮出现失败，且合同 `6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:528` 要求的“根目录打开后被换成目录符号链接”没有仓库回归用例。

### B.1 逐项核对

| 检查项 | 结果 | 代码与测试证据 |
| --- | --- | --- |
| 可信根从固定可信锚点逐级打开 | **通过** | `config.py:9-12` 以应用包路径构造绝对 `prompts/`，不 `resolve()`；`prompt_files.py:122-145` 从文件系统根 `/` 开始逐段 `openat`，每条路径段都要求目录并拒绝符号链接。 |
| 符号链接、路径穿越、TOCTOU | **通过（实现）** | `_segments`（`prompt_files.py:213-223`）在任何打开前拒绝空段、`.`、`..`、反斜杠和非白名单字符；中间目录和最终文件均用 `O_NOFOLLOW`，最终只读已打开的 FD 并核对普通文件与 dev/ino（`:267-293`）。替换竞态不会读到根外内容；测试稳定性另见 OI-46。 |
| 根 FD 生命周期与请求副本 | **通过** | `main.py:12-22` 在 lifespan 启动时打开、关闭时关闭并在启动失败时由 `open_prompt_root` 清理已开中间 FD；`read_prompt_from_root`（`prompt_files.py:161-176`）每次 `F_DUPFD_CLOEXEC` 复制，只关闭副本和自身子 FD；测试 `test_prompt_files.py:421-463` 与 `test_prompt_http.py:229-251` 覆盖并发和共享 FD。 |
| 请求只能读允许的提示词文件 | **通过** | 路由只接收 `prompt_key`，客户端不能传根或项目；键必须匹配 `PROMPT_KEY_REGEX`（`prompt_files.py:29-33`），且经 `PROMPT_KEY_CHECK` 一致性断言。 |
| 编码、分隔符、大小写、特殊路径绕过 | **通过** | 正则使用 ASCII 小写与 `fullmatch`；`%2e%2e`、编码斜杠、反斜杠、大小写、尾随换行、空段和超长键均被拒绝；`test_prompt_files.py:76-98`、`test_prompt_http.py:118-164` 覆盖。 |
| 文件大小限制在实际读取中生效 | **通过** | `_read_limited` 最多读取 `MAX_PROMPT_BYTES + 1`（`prompt_files.py:296-309`），随后 `_decode_limited` 对超限抛 `PromptTooLargeError`（`:179-185`）；测试 `/fit` 与 `/big`、HTTP 413 均存在。 |
| 启动失败拒绝服务，无普通路径回退 | **通过** | `lifespan` 在 `create_app` 导入期不打开；打开失败直接抛出并终止 lifespan，不存在回退到 `load_prompt_text(root)` 的分支（`main.py:12-22`）。`test_prompt_http.py:254-276`、`test_prompt_files.py:371-418` 覆盖。 |
| 404 / 413 / 422 / 503 映射 | **通过** | `_raise_entry` 将 `ENOENT`→404、`ENAMETOOLONG`/`EINVAL`/`ENOTDIR`→422、`ELOOP`/确认符号链接→422、权限/资源/FD→503（`prompt_files.py:322-342`）；路由映射见 `api/v1/prompt_files.py:49-66`。注意并发切换中 `ENOTDIR` 与符号链接不可同时确认时会返回 422 `prompt_path_invalid`，不会泄露内容。 |
| lifespan 启动、关闭、异常资源管理 | **通过** | `open_prompt_root` 每开下一级即关闭上一级，失败时关闭已开 FD（`prompt_files.py:130-145`）；请求 finally 关闭副本；`test_startup_failure_does_not_leak_a_descriptor` 与 `/dev/fd` 断言通过。 |
| 不信任客户端 workspace/project/root | **通过** | `_FORBIDDEN` 拒绝 query/JSON body 中的 `root`、`path`、`prompt_root`、`project_id`（`api/v1/prompt_files.py:28,41-46`）；query `workspace_id` 由依赖拒绝；实际只使用 `app.state.prompt_root_fd`。测试 `test_prompt_http.py:182-212` 通过。 |
| 测试是否能证明安全边界 | **有条件通过** | 确定性测试覆盖正常路径、符号链接、路径穿越、编码、大小限制、权限、FD 关闭与并发；但 `test_prompt_files.py:159-193,195-240` 的竞态烟雾测试不稳定，且缺少根目录打开后被替换的强制用例。 |

### B.2 本轮测试异常说明

`test_replacement_cannot_return_an_outside_target` 在文件被 `unlink` 到重新写入之间合法地打开了一个空普通文件，测试却只接受 `SAFE_CONTENT`；`test_directory_component_swap_cannot_escape` 在目录/符号链接高速切换时得到 `PromptPathInvalidError`（`ENOTDIR`），该异常不在测试白名单内，于是测试失败。两者都没有返回 `SECRET_OUTSIDE`，也没有逃逸到根外；问题属于既有 OI-46 的烟雾测试设计，但本次实际复跑证明它会导致测试套件不稳定，不能以“曾经 44 项通过”代替当前可重复结果。

## C. 6D-3C R3 结论

**结论：通过。**

| 检查项 | 结果 | 代码与测试证据 |
| --- | --- | --- |
| 操作 token 严格单调、无 A→B→A 复用 | **通过** | `WorkflowConsoleView.vue:104-162` 的 `actionSerial` 只递增，`leaveProject` 只清空 token Map，不归零；`actionKey` 包含项目、实例和目标。 |
| 旧请求成功、失败、finally 不影响新请求 | **通过** | `runAction`（`:208-235`）在成功/失败/提交前检查 `actionCurrent`，`endAction` 只在 mounted 且 token 相等时删除；`saveNext`/`decide` 仅清空仍等于已提交捕获值的新输入。 |
| 旧请求不清理新输入、通知或 loading | **通过** | 通知与输入清理均在当前 token 判断之后；loading 由 `pageGuard.active(token)` 控制（`:164-206`），新加载递增代际使旧 finally 不生效。 |
| 项目/实例切换、卸载后的迟到响应 | **通过** | `samePlace` 检查 `pageGuard.mounted`、当前 project/instance；`createRequestGuard` 在 scope dispose 时失效（`state/requestGuard.ts:10-32`）；测试 `:659-766,874-915` 覆盖卸载、项目和实例切换。 |
| 不同目标并行互不干扰 | **通过** | 目标键区分 `step:`、`run:`、`artifact:`；`beginAction` 只拒绝同一目标重复点击，测试 `:917-955` 覆盖两个步骤和 run/成果并行。 |
| 测试真实控制 Promise 完成顺序 | **通过** | `staleResponse.test.ts:9-29` 的 `defer` 与显式 `resolve`/`reject` 控制顺序；A→B→A、旧 finally、旧失败、旧成功、卸载和并行均可控，不是只断言实现字段。 |
| 尚未覆盖的异步竞态 | **未发现阻断项** | 项目/实例 watcher 与卸载保护覆盖主要路径；SettingsView 的独立迟到用例仍属于历史 OI-41，不在本次 R3 控制台验收范围内。 |

## D. 新发现问题

### D-01（P2）6D-4A：提交后的 `session.refresh()` 打开新事务，违反 4A 事务边界

- **文件/位置**：`apps/api/app/services/workflow_step_runs.py:574-594`（`_commit_write` / `_commit_read`）、`:785-787`（`_retry_write_once` 提交后 refresh）、`:813-815`（重放路径）。
- **对照合同**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:131` 要求业务提交后 `get_db()` “只能遇到一个已经结束的事务”；实施报告 `docs/architecture/6D-4A_IMPLEMENTATION_REPORT.md:13` 称 `get_db()` 只可能提交无业务写入的事务。
- **触发条件**：任何成功的新重试（201）或幂等回放（200）请求。
- **影响**：显式 `session.commit()` 成功后，`session.refresh()` 又启动一个只读事务；当前 FastAPI 0.168.1 的请求路由先发送响应再退出 yield 依赖栈（安装包 `fastapi/routing.py:161-168`），因此 `get_db()` 的 `session.commit()` 会在响应后处理这个新事务。若 `refresh` 阶段连接失败，业务 attempt 已提交但客户端会收到 500；若响应后的读取提交失败，会在成功响应后产生清理异常。重复 attempt 仍因幂等键回放而被阻止，未观察到数据破坏。
- **证据**：审计使用真实 PostgreSQL 和真实 `retry_step_run` 探针，新重试以及数据库 `40001` 后重试均返回业务成功，但 `session.in_transaction()` 在函数返回时为 `true`。
- **修复建议**：提交后不要在 `get_db()` 仍持有 Session 时用 `refresh()` 开始新事务；可在 commit 前构造响应 DTO、使用不自动过期的结果映射并显式关闭，或提交后读取并 `expunge`/`rollback` 只读事务，最后断言 `not session.in_transaction()`。
- **是否阻断 4B**：是；4B 复用同一事务边界，修复并复跑 4A 后再开始。

### D-02（P3）6D-4C：缺少根目录打开后被替换成目录符号链接的仓库回归测试

- **文件/位置**：`apps/api/tests/test_prompt_files.py:159-240,421-463`、`apps/api/tests/test_prompt_http.py:229-276`；合同要求见 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:528`。
- **触发条件**：应用 lifespan 已持有根 FD 后，配置的根路径被改名为旧目录并被替换成指向根外目录的符号链接。
- **影响**：实现当前正确（FD 不可被路径替换改变），但缺少合同点名的回归证据；未来重构若误用路径重开，现有测试不能发现。
- **证据**：现有测试覆盖祖先符号链接、子目录/文件替换和并发请求，但没有 `open_prompt_root` 后替换根路径的用例。审计独立探针在 `open_prompt_root` 后把根目录改名为 `held` 并建立指向根外 `outside` 的符号链接，`read_prompt_from_root` 仍返回原目录的 `SAFE`，且原 FD inode 未变。
- **修复建议**：增加临时目录用例：打开根 FD 后 rename 根并建立指向外部的目录符号链接，断言通过原 FD 仍只读旧根内容、外部 `SECRET_OUTSIDE` 不可见，并清理 FD。
- **是否阻断 4B**：否；但阻断 4C 的无条件通过。

## E. 历史问题状态变化

既有 `docs/architecture/6D-3_OPEN_ITEMS.md` 的未关闭台账共有 P1=2、P2=27、P3=9。本次不修改该文件，以下为本轮独立核实的相关状态。

| 编号 | 既往状态/级别 | 本轮核实 | 结论 |
| --- | --- | --- | --- |
| OI-02 / OI-23 / OI-24 | 已解决；4A 验收证据 | 同键重放、双 Session 唯一 attempt、父行/跳跃键拒绝、迟到旧/新结果均有代码和真实 PostgreSQL 用例 | **保持已解决** |
| OI-03 / OI-21 / OI-44 | 已解决；4C 安全与 errno 证据 | 固定锚点、段级 `openat`、请求 FD 副本、HTTP 接口及 errno 映射均已核对 | **保持已解决**（测试不稳定归 OI-46） |
| OI-04 / OI-05 | 未解决 P1 | 服务与路由没有 cancel/recover；4B 未实现 | **保持未解决** |
| OI-08 | 部分解决 P2 | 重试锁超时用例存在；领取锁超时仍无仓库用例 | **保持部分解决** |
| OI-22 | 未解决 P2 | 双 Session 领取测试仍用不同键，缺同键并发领取 | **保持未解决**；计划第 4 节将其标给 4A |
| OI-25 | 未解决 P2 | 现有校验和失败发生在成果插入前；无成果插入后汇总失败回滚用例 | **保持未解决**；计划第 4 节标给 4A |
| OI-26 | 未解决 P2 | 重试侧实例更新失败回滚已测；领取侧 `draft -> running` 失败仍缺 | **保持未解决**；计划第 4 节标给 4A |
| OI-27 | 部分解决 P2 | 归档与跨工作区仅覆盖部分路径，缺少 start/succeed/fail/retry 全组合 | **保持部分解决**；计划第 4 节标给 4A |
| OI-28 | 未解决 P2 | 无同一选题双实例并发成功版本链用例 | **保持未解决**；计划第 4 节标给 4A |
| OI-41 | 部分解决 P2 | R3 控制台 A→B→A、卸载、项目和并行已补测；SettingsView 的独立迟到成功/失败/卸载用例仍无 | **保持部分解决** |
| OI-43 | 未解决 P2 | `workflow_locks.py` 未修改，SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` | **保持未解决** |
| OI-46 | 未解决 P3 | 两个替换竞态烟雾测试本轮实际失败（空文件与未捕获 `PromptPathInvalidError`）；不构成越界读取，但测试不稳定 | **保持未解决，并增加失败复现证据** |
| OI-49 | 未解决 P3 | 重试的新冲突码已分离；领取/成果路径仍共用旧 409 文案 | **保持未解决** |
| OI-19 | 未解决 P3 | 审计开始时仓库根有 12 个未跟踪 ZIP；本次新增审计 ZIP 后为 13 个，未移动旧包 | **保持未解决，数量更新为 13** |

除此之外的开放项未被本次范围修改；4B 的 OI-04/OI-05 与自动超时/租约/心跳仍不因本次审计改变。

## F. 测试执行结果

### F.1 环境与隔离验证

- Python `3.12.16`，pytest `9.2.0`，FastAPI `0.168.1`，Starlette `1.10.0`，SQLAlchemy `2.1.10`，psycopg `3.3.10`。
- `workflow_pg` 使用 `postgres:16.16-alpine3.25`，启动时断言 `select version()` 包含 `PostgreSQL 16.16`，数据库为随机 `wf6d3b_<16 hex>`，端口随机高位且明确拒绝 5432，容器无数据卷并在 finally `docker rm -f`。
- 没有执行 Alembic；测试表由 `Base.metadata.create_all` 建立；没有连接工作室数据库。

### F.2 代码库测试

| 命令 | 结果 |
| --- | --- |
| `apps/api/.venv/bin/pytest tests/test_workflow_step_runs.py -q` | **44 passed**，1 条 Starlette/httpx 弃用警告（10.55s） |
| `apps/api/.venv/bin/pytest tests/test_workflow_step_runs.py tests/test_b2_scope.py tests/test_prompt_files.py tests/test_prompt_http.py tests/test_health.py` | **86 passed，2 failed**（共 88 项）：失败均为 `test_prompt_files.py` 的替换竞态测试 |
| `apps/api/.venv/bin/pytest tests/test_prompt_files.py -q`（复跑） | **25 passed，1 failed**：`test_directory_component_swap_cannot_escape` 收到未捕获的 `PromptPathInvalidError` |
| `npm test`（`apps/web`） | **3 个文件，43 passed** |
| `npx vue-tsc --noEmit`（`apps/web`） | **通过（退出码 0）** |

全量目标测试中的两项失败不表示根外内容泄露：实现仍把外部符号链接解析为错误、没有返回 `SECRET_OUTSIDE`。失败来自竞态测试允许的临时状态和异常集合不完整，详见 B.2 与 OI-46。

### F.3 独立只读探针

1. **真实 PostgreSQL 自产 `40001` 探针**：在一次性 PostgreSQL 16.16 中创建延迟约束触发器，让真实 commit 返回 SQLSTATE `40001`。结果：普通重试 `created=true`、`in_transaction_after_return=true`；数据库生成一次 `40001` 后自动重试成功，实例 2 行、序列值 2；数据库连续两次生成 `40001` 时抛出 `SerializationConflictError`，实例仍只有父行 1 行。
2. **根路径替换探针**：先 `open_prompt_root`，再把根目录改名为 `held` 并在原路径建立指向根外 `outside` 的目录符号链接；通过原 FD 读取仍得到 `SAFE`，`root_now_symlink=true` 且 FD inode 与 `held` 相同。

## G. 最终是否允许进入 6D-4B

**否，当前不允许立即进入 6D-4B。**

理由：书面合同 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:589,615` 要求 4A 完成正式验收后才能开始 4B，而本次 6D-4A 结论为**有条件通过**：D-01 的 P2 事务边界问题尚未修复，且计划第 4 节明确标给 4A 的若干历史回归项仍未落地。

进入 6D-4B 前至少需要：

1. 修复 D-01，使 `retry_step_run` 返回后 `session.in_transaction()` 为假，并复跑 4A 隔离 PostgreSQL 测试。
2. 完成或在架构合同中正式缩小计划第 4 节标给 4A 的历史回归范围（OI-08/22/25/26/27/28 等），不能把“仍开着”的历史 P2 直接带进 4B。
3. 单独收口 4C 的 OI-46 竞态测试和根替换回归测试；它们不改变 4B 的代码依赖，但 4C 目前不能标成无条件通过。

6D-3C R3 本身为通过，不阻断 4B；6D-4C 的安全实现未发现 P0/P1，其测试条件可并行收口。
