# 6D-3B-B1-R1 第二轮独立技术复审报告

审查日期：2026-12-18  
审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：6D-3B-B1-R1 对公共工作流锁与提示词文件加载器的修复  
审查方式：只读代码与文档审查、Git/范围核对、ZIP 校验、隔离 PostgreSQL 16.16 全量测试、真实并发探针和独立边界探针

本次审查没有修改业务代码、测试、迁移、架构设计、既有实施报告或既有审查报告，没有新增迁移，没有执行 Git commit/reset/clean/stash，没有连接或修改工作室数据库，也没有覆盖或重打包既有 ZIP。唯一新增文件是本报告。

## 1. 最终审查结论

**最终结论：有条件通过。**

第一轮审查发现的 P1-1 和 P1-2 均已关闭。根事务级锁状态、SAVEPOINT 拒绝、`BaseException` 回滚、同一父级幂等重入以及合法组合加锁在当前实现中成立；独立 PostgreSQL 16.16 探针确认第一轮复现的跨块双会话反向锁路径在当前代码中会被顺序检查及时拒绝，3 轮均未出现 `40P01`。

目前没有 P0 或开放 P1。仍存在若干 P2/P3，其中两项直接影响正式签收条件：

1. 仓库新增的真实 PostgreSQL 双会话测试仍在单个 `workflow_write` 块内加锁，没有直接回归第一轮实际复现的“跨两个块、两个 Session、反向资源”死锁路径。当前实现已由本次独立探针验证正确，但仓库回归测试尚未覆盖该完整路径。
2. 提示词加载器仍未固定可信根目录，根路径祖先符号链接会被跟随。由于本批没有提示词接口，且调用方需传入可信根，暂缓本身可接受；但在开放任何提示词读取接口前必须增加强制前置条件。

因此：**B1 可有条件批准；建议先补齐 P2-1 的跨块双会话真实 PostgreSQL 回归测试，再正式放行进入 B2。** 最终是否签收仍等待项目负责人/ChatGPT 验收。

## 2. 开发前基线与保护成果

### 2.1 Git 状态

开发前与审查期间 `HEAD` 均为：

```text
main
f5c0b74ce55eafb769ca11c1e7d443caa0072098
```

审查开始时完整 Git 状态为 3 个已修改跟踪文件、以下未跟踪文件；审查结束只新增本报告。

已修改跟踪文件：

- `apps/api/app/models/__init__.py`
- `apps/api/app/models/asset.py`
- `apps/api/tests/test_models.py`

`git diff` 仅包含上述 6D-3A 成果：模型导出、7 张新表预期、`assets` 的 `uq_assets_id_project_workspace` 及对应模型测试。R1 没有改这些跟踪文件，也没有修改历史迁移。

未跟踪文件：

- 三份 ZIP：`ai-media-studio-6D-3A-review.zip`、`ai-media-studio-6D-3B-B1-review.zip`、`ai-media-studio-6D-3B-B1-R1-review.zip`
- 6D-3A 迁移：`apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py`
- 6D-3A 模型：`artifact_version.py`、`content_checks.py`、`content_idea.py`、`review_record.py`、`workflow_definition.py`、`workflow_instance.py`、`workflow_step.py`、`workflow_step_run.py`
- B1 服务：`apps/api/app/services/workflow_locks.py`、`prompt_files.py`
- 测试：`test_content_workflow_schema.py`、`test_workflow_locks.py`、`test_workflow_locks_postgres.py`、`test_prompt_files.py`
- `docs/architecture/` 下既有设计、实施报告和审查报告；本报告新增后，该报告是本次审查唯一新增文件

`git diff --check` 无输出。

### 2.2 ZIP 保留与完整性

三份 ZIP 都在工作区：

| ZIP | 大小 | SHA-256 |
| --- | ---: | --- |
| `ai-media-studio-6D-3A-review.zip` | 98K | `a3164201d88d5d63b378db4d2258093856dafa2d0a4872343d8e0113cbd04895` |
| `ai-media-studio-6D-3B-B1-review.zip` | 57K | `608a67cadd862e75a6e854f29d120855e68a652ab710174731e115ef22d026c8` |
| `ai-media-studio-6D-3B-B1-R1-review.zip` | 83K | `a2964489f891dd4fad32a20b871531f974e4698f5d25587a9094491661760df8` |

`unzip -t ai-media-studio-6D-3B-B1-R1-review.zip` 全部条目 OK。`unzip -l` 显示 11 个文件、解压总大小 253,224 字节：

- `apps/api/app/services/workflow_locks.py`
- `apps/api/app/services/prompt_files.py`
- `apps/api/tests/test_workflow_locks.py`
- `apps/api/tests/test_workflow_locks_postgres.py`
- `apps/api/tests/test_prompt_files.py`
- `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_REPORT.md`
- `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md`
- `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`
- `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md`
- `docs/architecture/6D-3B-B1_IMPLEMENTATION_AUDIT.md`
- `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md`

逐文件核对结果：11/11 文件与当前工作区逐字节一致；无缺失、无路径穿越、无绝对路径、无反斜杠路径、无符号链接条目、无 `.env`/证书/私钥文件；常见私钥块、AWS Key、Google API Key、带口令数据库 URL、常见 Secret 赋值模式均无命中。

原始 `ai-media-studio-6D-3B-B1-review.zip` 完整且仍含原 8 个文件。其中 4 个实现/测试文件与当前 R1 版本不同，4 个未改文档与当前一致，符合旧包被保留而非覆盖的表现。原始 6D-3A 包 28/28 文件与当前工作区一致。没有发现覆盖、删除或重打包既有 ZIP 的迹象。

## 3. 第一轮两个 P1 的关闭情况

| 第一轮问题 | 当前结论 | 关闭证据 |
| --- | --- | --- |
| P1-1：锁状态在数据库事务结束前被清除，跨块可复现 `40P01` | **已关闭** | 状态绑定根 `SessionTransaction` 的 `id`；成功退出 `with` 不再删除；`after_transaction_end` 仅在 `parent is None` 时清除；提交、回滚、关闭和 `invalidate()` 后均清空；真实 PostgreSQL 单 Session 跨块测试通过；本次独立跨块双 Session 反向锁探针 3/3 均在约 4ms 内被 `WorkflowLockOrderError` 拦截，无 `40P01`。 |
| P1-2：公共锁助手组合契约不成立，父级不能幂等重入 | **已关闭** | `lock_instance_chain` 在已有同一项目和选题时可按顺序重入；定义锁后可再次调用；相同项目、选题、定义可重入而不降低最高等级；仅持定义时链式调用仍拒绝；不同低等级新资源仍拒绝；多实例和多节点仍按 ID 升序。真实 PostgreSQL 和本次独立锁矩阵均已验证。 |

两个 P1 的功能修复均可关闭。P2-1 指出的是完整死锁路径的仓库回归覆盖不足，不推翻上述当前实现结论。

## 4. 根事务生命周期审查

检查文件：`apps/api/app/services/workflow_locks.py`、`apps/api/app/db/session.py`。

### 4.1 根事务识别与状态绑定

- `_root_transaction()`（`:300-309`）从 `session.get_transaction()` 取当前事务并沿 `parent` 上溯到根，能覆盖 SQLAlchemy 2.1 中的子事务层级。
- `workflow_write()`（`:121-144`）在无事务时调用 `session.begin()`，在已有显式/autobegin 事务时加入现有事务。
- `_LockState.transaction_id` 记录 `id(root)`；`_state()`（`:312-321`）每次把当前根事务与状态 ID 比对，旧事务状态不会被新事务静默复用。
- `Session` 长期复用不会产生可观察的状态污染：提交、回滚、`close()`、`invalidate()` 之后状态键都被清除；下一事务重新从空状态开始。

### 4.2 `after_transaction_end` 行为

- 监听器（`:106-109`）只在 `transaction.parent is None` 时删除本 Session 的 `workflow_lock_state`。
- 在 SQLAlchemy `2.1.10` + PostgreSQL `16.16` 实库验证：根事务提交、回滚、Session 关闭、连接失效均清理；SAVEPOINT 结束不清理根事务状态。
- 监听器只弹出本模块状态键，不调用业务代码，不产生提交、回滚或外部 I/O。
- 重复注册存在一个非阻断边界：模块热重载后，新函数对象不会被 `event.contains` 识别为旧监听器，会再注册一个回调。由于回调仅做幂等 `pop`，不破坏状态正确性；列为 P3-1。

### 4.3 `get_db` 与事务边界

`apps/api/app/db/session.py:25-34` 保持原有生命周期：请求成功时 `commit()`，普通异常时 `rollback()`，最后 `close()`。`workflow_write` 成功不提交；异常时先回滚再抛出。正常回滚后 `get_db` 再次 `rollback()` 和 `close()` 是安全空操作。

没有发现正常路径上“状态已清理但数据库事务仍在继续”的窗口：成功退出块时状态保留；清理只发生在回滚返回后或根事务结束事件中。

## 5. SAVEPOINT 审查

检查文件：`workflow_locks.py:121-132, 293-297, 312-315` 和真实 PostgreSQL 测试 `test_workflow_locks_postgres.py:346-383`。

验证结果：

1. `workflow_write()` 在 `in_nested_transaction()` 为真时、执行 `SET LOCAL` 和任何加锁前直接抛 `WorkflowTransactionError`。
2. 所有锁助手经由 `_state()` 再次拒绝 SAVEPOINT 内调用，不能绕过入口。
3. 根事务已有项目锁时，SAVEPOINT 回滚不会删除根状态；`after_transaction_end` 因 `parent` 非空不清状态。
4. 独立探针确认 SAVEPOINT 正常释放和回滚后，根事务状态均保留，并可继续重入同一项目/选题/定义及完成 `lock_instance_chain`。
5. 在 SAVEPOINT 内尝试 `workflow_write` 会失败，但不会清掉根事务已有状态。

未发现 SAVEPOINT 造成状态与真实行锁脱节或误清理的路径。

## 6. 提交、回滚与 `BaseException` 审查

### 6.1 正常回滚与重用

- `workflow_write()` 使用 `except BaseException`（`:142-144`），覆盖普通异常、`KeyboardInterrupt`、`SystemExit`、`asyncio.CancelledError` 等。
- 正常回滚成功时，回滚结束事务，监听器与 `_rollback()` 清除状态，原异常继续抛出，没有被吞掉。
- 独立探针用自定义 `BaseException` 验证：异常原样传播、`in_transaction()` 为假、状态键为空。
- PostgreSQL 测试 `test_exception_rolls_back_the_transaction_and_clears_state` 确认之后可开启新事务继续使用 Session。

### 6.2 回滚失败边界（P2-3）

`_rollback()`（`:147-155`）在 `session.rollback()` 抛出时不捕获该异常，也不会执行后面的 `session.info.pop()`。独立探针确认：

- 原 `ValueError("original")` 被 `RuntimeError("rollback failed")` 取代；原异常只作为 Python 隐式 `__context__` 存在。
- 状态键仍留在 `session.info`。

该路径只在数据库/连接池回滚本身失败的罕见故障中出现，属于非阻断异常边界缺陷，列为 P2-3。正常回滚成功时不复现。

## 7. 组合加锁与幂等重入审查

检查文件：`workflow_locks.py:158-283, 324-354`，以及两份锁测试。

### 7.1 逐项结果

| 要求 | 实现与验证结果 |
| --- | --- |
| 先锁项目、选题、定义，再调用 `lock_instance_chain` | 通过。真实 PostgreSQL `test_legal_composition_and_parent_reentry` 通过；本次独立探针通过。 |
| 已持有相同项目锁时再次获取 | 通过。先判断已持有同 ID，再重取同一行 `FOR UPDATE`，不降低 `highest`。 |
| 已持有相同选题锁时再次获取 | 通过。逻辑与项目相同；定义锁之后仍可重入同一选题。 |
| 已持有相同定义锁时再次获取 | 通过。实库探针在锁定义后再次锁同一定义成功；仓库测试未单列此断言。 |
| 高等级之后请求新低等级资源 | 拒绝。定义后新项目/新选题、实例后新定义、节点后新项目均在查询前抛 `WorkflowLockOrderError`。 |
| 只持定义锁时调用 `lock_instance_chain` | 拒绝。测试和独立探针均确认，未先取得对应项目/选题时不会绕过顺序检查。 |
| 同事务多实例按 ID 升序 | 通过。已持低 ID 后只能追加更大 ID；重复同一已持 ID 允许。 |
| 多节点执行记录按 ID 升序 | 通过。输入先去重排序；后续新 ID 必须大于已持最大 ID；已持 ID 可重入；空列表不发查询。 |
| 多次进入 `workflow_write` 状态连续 | 通过。状态与根事务一致，跨块不重建；`test_second_block_keeps_rank_and_rejects_the_other_project` 覆盖单 Session 跨块。 |

### 7.2 是否绕过了顺序检查

未发现为了支持重入而绕过低等级检查的漏洞：

- 同一资源重入走单独的 `_already_held()` 分支，不会修改 `highest` 或开放其他资源。
- 新资源仍走 `_prepare_single()` / `_prepare_ordered_id()`，低等级新资源和同等级不同 ID 继续被拒绝。
- `lock_instance_chain` 先无锁读取实例父 ID，再按 project → idea → instance 获取锁，最后核对实例仍属于同一父链；父链不一致会拒绝。
- `_remember_single()` 初次获取时先记录 ID 再检查归档；归档异常正常向上传播时整笔回滚。

补充边界：直接调用 `lock_project`、`lock_content_idea`、`lock_workflow_instance` 时，状态机只校验锁等级和每个等级的资源唯一性，不校验实例父链一致性；需要实例链的业务应使用 `lock_instance_chain`。这不构成当前锁顺序绕过，但应作为 B2 使用约束保留。

## 8. PostgreSQL 真实并发测试审查

检查文件：`apps/api/tests/test_workflow_locks_postgres.py`。

### 8.1 隔离与真实性

- 使用真实镜像 `postgres:16.16-alpine3.25`，并断言运行时版本包含 `PostgreSQL 16.16`。
- `docker run --rm -d` 不挂数据卷、不读取 `.env`、不导入 `get_settings()`、不使用工作室 `DATABASE_URL`。
- 只映射 `127.0.0.1` 随机高位端口，连接串硬编码为 `postgresql+psycopg://wf_lock@127.0.0.1:<port>/wf_lock`；断言当前数据库名是 `wf_lock`。
- Engine 使用 `NullPool`，每次 `Session` 独立连接，双线程分别创建独立 SQLAlchemy `Session`。
- 表结构用 `Base.metadata.create_all()` 建在空临时库，不运行 Alembic，不连接工作室库。
- 模块测试结束后 `engine.dispose()` 并执行 `docker rm -f`；本次全部复查结束后没有残留 `wf6d3b-r1-*` 容器。

### 8.2 同步与清理

- 反向锁测试用 `threading.Barrier(2)` 确定两线程已各自拿到首行锁。
- 锁等待测试用 `threading.Event`：持有者先拿锁并置位，等待者看到事件后才请求同一行；另一 `Event` 在 `finally` 中释放持有者。
- 等待测试断言 SQLSTATE `55P03`，耗时在 `1.5s <= elapsed < 4.5s`，未用固定 `sleep` 猜测窗口。
- 线程在 `finally` 中关闭 Session，失败时等待者释放持有者。
- 次要边界：`docker rm -f` 返回值未检查；`assert "5432" not in url` 对高位随机端口过于宽泛，极小概率端口含 `5432` 子串会误报。列为 P3-4。

### 8.3 测试覆盖

12 个真实 PostgreSQL 用例覆盖了同一事务跨块状态、提交/回滚清理、新事务隔离、异常回滚、自动/显式事务开始、SAVEPOINT 拒绝与根状态保留、合法组合、父级重入、仅定义时拒绝实例链、高等级后拒绝新低等级、多实例/节点升序、双 Session 顺序拒绝以及 `55P03` 锁超时。

## 9. 第一轮 `40P01` 原始死锁路径复测

### 9.1 独立复测结果

本次在两个独立 PostgreSQL Session 中复现第一轮路径：每个 Session 先进入第一个 `workflow_write` 块锁项目 A/B，退出块后经 `Barrier` 汇合，再进入第二个 `workflow_write` 块反向请求项目 B/A。连续 3 轮结果均为：

```text
thread A: WorkflowLockOrderError in ~0.004s
thread B: WorkflowLockOrderError in ~0.004s
```

没有会话进入互相等待，没有 `40P01`，也没有 `55P03`。这证明当前实现已真正阻断第一轮死锁路径。

### 9.2 仓库回归覆盖缺口（P2-1）

`test_workflow_locks_postgres.py:471-508` 的双会话测试虽然使用两个 Session 和 Barrier，但两个项目的加锁都位于**同一个** `workflow_write` 块内（`:482-485`）。第一轮缺陷发生在退出块时清状态；因此该双会话测试没有触发跨块重置路径，单看该用例无法证明第一轮问题已回归修复。

`:326-343` 的单 Session 用例覆盖了“第二个块保留状态”，所以组合起来能发现多数回归；但它不是第一轮实际复现的双会话跨块死锁端到端测试。按本次任务“不能只测试锁顺序异常”的要求，这仍是重要测试缺失，列为 P2-1，建议在正式签收 B1 前补入真实双 Session 跨块反例。

## 10. 提示词可信根目录风险审查

检查文件：`apps/api/app/services/prompt_files.py:128-134`。

当前 `_open_root(root)` 直接对调用方传入的 `Path` 执行 `os.open(..., O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)`。`O_NOFOLLOW` 只作用于根路径的最后一个组件；若祖先目录是符号链接（例如 macOS 的 `/tmp`、`/var` 或调用方传入 `link/prompts`），内核仍会跟随祖先链接。

判断：

- 当前 B1 没有提示词路由；`load_prompt_text()` 是内部服务接口，调用方负责传入仓库固定的可信 `prompts/` 根。只要调用方确实传入受信任、已规范化的根，`prompt_key` 无法主动越界。
- 根目录本身可能来自错误配置、相对路径或未来接口参数时，祖先符号链接会突破“根下读取”的安全边界。当前没有强制校验根为绝对路径、仓库下固定路径或非符号链接祖先。
- **暂缓本项修复在 B1 阶段可以接受，但列为 P2-2。** 后续开放提示词读取接口前，必须把“根目录已由服务器固定”设为强制前置条件：
  1. 路由不得接受客户端提供的根路径；
  2. 进程启动时从可信锚点解析并打开根目录，缓存其目录描述符供进程生命周期使用，而不是每次请求按路径重新打开；
  3. 不得使用“`realpath()` 后再按路径 `open`”作为最终方案，因为两步之间仍有替换窗口；
  4. 启动时若根不可用、是符号链接、祖先不符合信任策略或不在仓库允许路径下，应失败关闭；
  5. 增加祖先符号链接和启动后根替换的实机测试。

这是一个接口开放前置条件，不阻断当前尚无提示词路由的 B1；在未完成前不得暴露对应 HTTP 接口。

## 11. 数据库 CHECK 与 Python 路径校验一致性

### 11.1 当前规则比对

数据库完整谓词位于 `apps/api/app/models/content_checks.py:7-13`：

```sql
prompt_key IS NULL
OR (
  char_length(prompt_key) <= 512
  AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$'
)
```

Python 在 `prompt_files.py:27-31, 98-108` 使用相同正则、`isinstance(str)`、`len <= 512` 和 `fullmatch()`。

本次在临时 PostgreSQL 16.16 中创建同一 CHECK，对 43 个边界值逐例与 Python `_segments()` 对比，结果：

- 非 NULL 值不一致数：`0`。
- 合法对照：`prompts/writer.md`、嵌套 `.md`/`.txt`、数字/下划线/连字符、恰好 512 字符。
- 非法对照：513 字符、空串、末尾/中间换行、CRLF、Unicode、大写、`.json`、额外点号、双点、空段、反斜杠、绝对路径、盘符、编码穿越、首尾空白、非法首字符。
- `NULL`：数据库 CHECK 接受，Python 加载器拒绝。该差异符合业务边界：NULL 表示“没有提示词”，调用方不应调用文件加载器。
- `pg_get_constraintdef` 保留的是单反斜杠字面点版本，不是错误双反斜杠。

### 11.2 防护强度问题（P2-4）

`prompt_files.py:31-32` 的导入检查仍然只是：

```python
if PROMPT_KEY_REGEX not in PROMPT_KEY_CHECK:
    raise RuntimeError(...)
```

它没有核对 `char_length(prompt_key) <= 512`、`NULL` 分支或整个规范化谓词。若以后只改数据库长度上限而保留正则子串，模块仍可导入，Python 与数据库规则会悄然漂移。

判定：当前规则实际一致，未发现可利用差异，**不应升级为 P1**；该问题属于维护性防护缺口，按本轮口径列 **P2-4**。建议比较完整规范化 CHECK，或在 PostgreSQL 集成测试中用 `pg_get_constraintdef()` 核对完整谓词与边界矩阵。

## 12. TOCTOU、文件描述符与读取安全审查

逐项核对 `apps/api/app/services/prompt_files.py`：

- **`openat`/`dir_fd`**：每层目录和最终文件都以父目录描述符 + 相对段名打开，没有“检查路径后再按完整路径打开”。
- **`O_NOFOLLOW`**：目录和最终文件均使用，拒绝根内、根外符号链接；根祖先限制是 P2-2。
- **`O_DIRECTORY`**：目录打开强制为目录；缺失该标志的 POSIX 平台失败关闭，无普通路径回退。
- **`O_NONBLOCK`**：最终文件打开使用，避免 FIFO 阻塞；随后 `fstat` 要求普通文件。
- **`fstat`/`fstatat` 等价核对**：`os.fstat(fd)` 确认描述符是普通文件；`os.stat(name, dir_fd=parent, follow_symlinks=False)` 核对目录项的 `st_dev` 和 `st_ino` 与已打开描述符一致。
- **inode 核对与竞态**：打开前替换为符号链接会被拒绝；打开后、核对前替换为符号链接或其他 inode 会被设备/inode 核对拒绝；核对后替换不会再按路径重新打开，读取始终来自已打开描述符。
- **目录组件竞态**：每层目录一旦打开即成为后续 `dir_fd`，父名被重命名并替换为外部符号链接也不会改变当前已打开的目录 inode。
- **读取期间增长**：`_read_limited()` 每次最多读取 `limit - total`，`limit = 1 MiB + 1`，累计到上限即停；文件增长不会导致无界内存读取或完整读完超大文件。
- **1 MiB 上限**：恰好 1 MiB 成功，超过 1 字节抛 `PromptTooLargeError`，发生在解码前。
- **FD 关闭**：成功、缺失、符号链接、文件类型错误、读取错误、超大、解码错误都会走 `finally`；`fstat` 失败会关闭刚打开的文件描述符；关闭一个失败仍会尝试关闭另一个。
- **底层 `OSError` 与信息泄露**：`fstat`、`read`、打开失败均转为自定义异常并使用 `raise ... from None`；异常消息为空，不携带根路径、文件名或内容。模块不写日志。
- **R1 未破坏主体安全路径**：R1 仅补强关闭和异常封装；原有目录描述符锚定、no-follow、inode 核对和描述符读取路径保持不变。

次要异常分类问题：`_open_regular_file()` 的 no-follow `stat` 捕获所有 `OSError` 并统一转成 `PromptSymlinkError`（`:158-160`）；若发生 `EACCES`/`EIO`/`EMFILE` 会误分类。异常闭合分支的关闭失败还可能覆盖原异常。两者不造成路径/内容泄露，列为 P3-3。

### 12.1 确定性竞态测试

`test_prompt_files.py:292-315` 在最终 `os.stat()` 调用点之前通过注入替换目录项为根外符号链接，确定命中“open 之后、stat 核对之前”的窗口，并断言得到 `PromptSymlinkError`，没有返回根外内容。该用例是有效的确定性窗口证明。

原有两个线程测试 `test_replacement_cannot_return_an_outside_target` 和 `test_directory_component_swap_cannot_escape`（`:155-236`）继续吞掉预期错误、没有成功次数或命中计数，只能算烟雾测试，不能作为确定性安全证明。R1 报告已如实降格描述它们，但测试源码本身没有 smoke 标记或注释；列为 P3-2。

## 13. 测试、静态检查与范围结果

### 13.1 完整测试

为避免旧测试夹具读取配置中的工作室数据库，本次先启动无数据卷、随机本机端口的临时 PostgreSQL 16.16，迁移到基线 `e6b14c9f2a73` 并写入测试所需本地工作区，再把 `DATABASE_URL` 显式指向该临时库，禁用字节码和 pytest 缓存写出：

```text
cd apps/api
DATABASE_URL=postgresql+psycopg://wf_audit@127.0.0.1:<temporary_port>/wf_audit \
PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
.venv/bin/pytest -q --tb=line
```

实际结果：

```text
217 passed, 1 warning in 14.81s
```

唯一警告为既有的 `StarletteDeprecationWarning`（`httpx` 建议迁移到 `httpx2`），与本批代码无关。没有跳过用例，没有失败。

### 13.2 PostgreSQL 专项与稳定性

首次独立运行：

```text
tests/test_workflow_locks_postgres.py: 12 passed in 3.70s
```

随后连续运行 3 次：

```text
12 passed in 3.67s
12 passed in 3.55s
12 passed in 3.53s
```

`test_workflow_locks.py` 与 `test_prompt_files.py` 连续运行 10 次，每次均为 39 passed；未观察到不稳定。所有临时 PostgreSQL 容器已清理。

### 13.3 静态检查

- `ruff`：虚拟环境未安装，未执行，不声称通过。
- `mypy`：虚拟环境未安装，未执行，不声称通过。
- `pyproject.toml` 的 dev 依赖只有 `pytest` 和 `httpx`。
- 所有新增模块已被 pytest 实际导入执行；`git diff --check` 通过。

### 13.4 测试夹具与数据库边界

- 新增的 `test_workflow_locks_postgres.py` 完全隔离，不读取配置数据库，不连接工作室库，不运行 Alembic。
- 完整套件中的既有 `test_content_workflow_schema.py:109-149` 和 `test_asset_status_migration.py:89-90, 290-295` 仍读取 `get_settings().database_url`，并在同一服务器创建临时库。默认直接执行全量 pytest 仍可能连接配置中的数据库。该风险继承自 6D-3A（见 P2-5），不是 R1 引入；本次已通过显式覆盖 `DATABASE_URL` 规避。

### 13.5 范围检查

- 无新增迁移；`9c4e7b2a1d60` 是既有 6D-3A 迁移且未修改。
- 未修改历史迁移 `a2b4954af564`、`e6b14c9f2a73`。
- 未修改 6D-3A 模型或 `VideoTask` 状态机。
- 未实现 B2 的选题、模板、实例、节点、成果、审核业务服务或路由。
- 无新增模型 API 调用、消息队列、前端改动或范围外重构。
- R1 相对原始 B1 ZIP 的代码变动仅集中在 `workflow_locks.py`、`prompt_files.py`、对应测试和 R1 报告。

## 14. 问题清单与分级统计

### P0

无。

### P1

本轮无开放 P1。第一轮 2 个 P1 均已关闭。

### P2（5 项）

#### P2-1：真实 PostgreSQL 双会话测试未覆盖第一轮跨块 `40P01` 完整路径

- **文件与行号**：`apps/api/tests/test_workflow_locks_postgres.py:471-508`，对照单 Session 跨块测试 `:326-343`。
- **触发条件**：回归测试只运行现有套件，或修复退回为“退出块时清状态”。
- **技术原因**：双 Session 测试把两次加锁放在同一个 `workflow_write` 块内；第一轮缺陷只在跨块退出/重入时发生。
- **可能后果**：当前正确实现已由本次独立探针确认，但仓库套件不能对第一轮死锁路径形成直接的端到端回归保护。
- **是否阻断 B1**：功能修复不阻断；作为正式签收条件建议先补齐。
- **建议修复**：两个线程各自在第一个块锁不同项目，退出块后经 Barrier 汇合，再进入第二个块反向请求另一项目；断言两侧均在 1 秒内得到 `WorkflowLockOrderError`、无线程残留、无 `40P01`/`55P03`。

#### P2-2：提示词加载器不固定可信根目录，祖先符号链接会被跟随

- **文件与行号**：`apps/api/app/services/prompt_files.py:128-134`。
- **触发条件**：未来调用方传入相对路径、未规范化路径、错误配置路径或位于符号链接祖先下的根目录。
- **技术原因**：`O_NOFOLLOW` 只约束根路径最后一个组件，祖先目录仍由内核解析。
- **可能后果**：若根目录受不可信输入影响，读取边界可能超出仓库固定 `prompts/`；目前没有生产路由，未形成可利用入口。
- **是否阻断 B1**：不阻断当前无路由的 B1；硬性阻断提示词 HTTP 接口开放。
- **建议修复**：在进程启动阶段从可信锚点打开并缓存根目录描述符，禁止客户端提供根路径，校验根及祖先信任策略；不要在请求期使用 `realpath()` 后按路径重开。

#### P2-3：回滚失败会覆盖原异常并遗留锁状态

- **文件与行号**：`apps/api/app/services/workflow_locks.py:142-155`。
- **触发条件**：`workflow_write` 内已有异常，随后 `session.rollback()` 本身因连接/驱动故障再次抛错。
- **技术原因**：`_rollback()` 没有捕获回滚失败，且状态清除位于 `rollback()` 之后。
- **可能后果**：调用方收到回滚错误而非原始异常，原异常仅作为隐式上下文；`workflow_lock_state` 仍留在 Session，需后续失效或清理。
- **是否阻断 B1**：否；正常回滚和 `BaseException` 路径均正确。
- **建议修复**：保证状态清理采用受控 `finally`/失效策略，并保留原异常或将回滚错误明确串联为可诊断异常；回滚失败时防止 Session 被继续当作正常事务复用。

#### P2-4：加载器对数据库 CHECK 的一致性防护只检查正则子串

- **文件与行号**：`apps/api/app/services/prompt_files.py:27-32`、`apps/api/tests/test_prompt_files.py:38-40`。
- **触发条件**：后续修改数据库长度上限、NULL 分支或正则周围谓词，但保留当前正则子串。
- **技术原因**：导入期只断言 `PROMPT_KEY_REGEX in PROMPT_KEY_CHECK`，没有核对完整谓词。
- **可能后果**：数据库与加载器规则可能悄然漂移，现有依赖子串的测试不会报警。当前实际行为经 43 例独立对比一致，不构成当前安全漏洞。
- **是否阻断 B1**：否；不升级为 P1。
- **建议修复**：比较规范化后的完整 CHECK 谓词，或在集成测试中读取 `pg_get_constraintdef()` 并执行完整合法/非法矩阵。

#### P2-5：既有全量测试夹具默认仍会读取配置数据库（继承自 6D-3A）

- **文件与行号**：`apps/api/tests/test_content_workflow_schema.py:109-149`、`apps/api/tests/test_asset_status_migration.py:89-90, 290-295`。
- **触发条件**：在未覆盖 `DATABASE_URL` 的环境中直接运行全量 pytest。
- **技术原因**：旧夹具用 `get_settings().database_url` 查询版本并在同实例创建临时库。
- **可能后果**：若本地配置误指向共享库，完整测试可能连接该库；R1 新增锁测试不在此列。
- **是否阻断 B1**：否；属于既有测试隔离风险，不是 R1 回归，但必须在运行全量测试时显式隔离。
- **建议修复**：后续把测试管理连接与业务配置解耦，并让测试默认拒绝非临时库。

### P3（4 项）

#### P3-1：模块热重载可重复注册事务结束监听器

- **文件与行号**：`apps/api/app/services/workflow_locks.py:57, 112-118`。
- **触发条件**：同一进程重载 `workflow_locks` 模块后再次调用 `_install_listener()`。
- **技术原因**：重载产生新的函数对象，`event.contains()` 无法识别旧函数；`_LISTENER_INSTALLED` 也随模块重置。
- **可能后果**：同一事件挂多个幂等回调；本次确认不会破坏状态，因为每个回调只 `pop` 同一键。
- **是否阻断 B1**：否。
- **建议修复**：使用稳定监听器对象/模块外注册标记，或加锁并基于已注册回调列表去重。

#### P3-2：原有线程竞态测试源码未明确标注为烟雾测试

- **文件与行号**：`apps/api/tests/test_prompt_files.py:155-236`。
- **触发条件**：维护者只阅读测试名，误将两项线程测试当作确定性窗口证明。
- **技术原因**：两项测试会吞掉预期错误且无命中计数，源码中没有 smoke 命名或注释；确定性证明由 `:292-315` 提供。
- **可能后果**：测试意图理解偏差，不影响当前实现安全。
- **是否阻断 B1**：否。
- **建议修复**：重命名或加注释标明 smoke，并保留 `test_stat_window_*` 作为确定性回归；可增加成功/拒绝命中计数但不作为唯一证明。

#### P3-3：最终文件 `stat` 的所有 `OSError` 被归为符号链接，清理失败可能覆盖原异常

- **文件与行号**：`apps/api/app/services/prompt_files.py:151-167`。
- **触发条件**：`os.stat()` 遇到 `EACCES`、`EIO`、`EMFILE` 等非符号链接错误，或异常路径中 `os.close()` 失败。
- **技术原因**：`except OSError` 无条件抛 `PromptSymlinkError`；外层 `except Exception` 调用 `_close_descriptor()`，其失败会替代原异常。
- **可能后果**：错误分类不准确，但不泄露路径/内容，也不导致越界读取。
- **是否阻断 B1**：否。
- **建议修复**：按 errno 区分 symlink/access/missing/unavailable；清理失败时保留原异常并记录/附加上下文。

#### P3-4：PostgreSQL 测试端口断言过宽且未检查容器清理结果

- **文件与行号**：`apps/api/tests/test_workflow_locks_postgres.py:213-214, 239-241`。
- **触发条件**：随机高位端口含字符串 `5432`，或 `docker rm -f` 偶发失败。
- **技术原因**：`assert "5432" not in url` 检查字符串而非端口；finally 中 `_docker("rm", "-f", name)` 忽略返回码。
- **可能后果**：极小概率误报端口冲突；清理失败时测试不会显式报警，但 `--rm` 仍提供容器退出后的清除保障。
- **是否阻断 B1**：否。
- **建议修复**：解析实际端口并断言 `port != 5432`；清理时断言返回码或保留诊断信息。

### 分级统计

| 级别 | 数量 | 说明 |
| --- | ---: | --- |
| P0 | 0 | 无 |
| P1 | 0 | 本轮无开放 P1；第一轮 2 项均关闭 |
| P2 | 5 | 含 1 项继承自 6D-3A 的既有测试隔离风险 |
| P3 | 4 | 均为非阻断维护/测试质量问题 |

## 15. 是否批准 B1

**有条件批准 B1。**

理由：

- 两个第一轮 P1 的根因均已在实现层面消除，并有真实 PostgreSQL 及独立探针证据。
- 根事务、SAVEPOINT、提交/回滚、`BaseException`、幂等重入、组合加锁和真实锁超时均验证通过。
- 全量隔离测试 `217 passed`，PostgreSQL 专项连续 3 次、单元/提示词连续 10 次稳定通过。
- 剩余 P2 不表明当前功能错误，但 P2-1 直接对应第一轮 `40P01` 回归要求。

签收条件：

1. 在 `test_workflow_locks_postgres.py` 增加双 Session、两次 `workflow_write`、块间 Barrier 的完整 `40P01` 回归测试。
2. 在开放提示词读取接口前完成可信根目录描述符初始化与祖先符号链接拒绝；这项不阻止继续开发无提示词接口的 B2，但必须作为接口开放硬门槛。

## 16. 是否允许进入 B2

**当前不建议正式放行进入 B2；补齐 P2-1 后允许进入。**

原因是 B1 是全部工作流写服务的锁顺序基础，任务明确要求第一轮真实 `40P01` 路径由仓库 PostgreSQL 测试覆盖。当前实现虽经本次独立实库探针确认正确，但在正式验收链中仍应把这条端到端并发回归固化到仓库测试后再放行。

P2-2 不阻断 B2 的选题/模板等业务开发，因为当前 B2 计划不开放提示词 HTTP 接口；但在实现该接口的任何提交前，必须完成服务器固定根目录描述符和祖先符号链接防护。

本次审查至此停止，不进入 B2，等待最终验收。
