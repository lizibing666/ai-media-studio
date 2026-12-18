# 6D-3B-B1-R1 P2-1 独立验收报告

审查日期：2026-12-18  
审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：

- `apps/api/tests/test_workflow_locks_postgres.py`
- `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md`
- `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_AUDIT.md` 中的 P2-1

审查方式：只读源码与报告审查、R1/P2-1 差异核对、隔离 PostgreSQL 16.16 容器实测、目标用例重复运行、独立并发探针。

## 1. 最终结论

**最终结论：通过。**

新增的 `test_two_sessions_reject_cross_block_opposite_locks_without_deadlock` 真实覆盖了第一轮 B1 审查中复现的历史跨块 `40P01` 死锁路径，未发现测试误报或关键覆盖缺口。当前实现下，两个独立 Session 在各自退出第一个 `workflow_write` 块、根事务仍持有项目行锁时通过 Barrier 会合，随后第二个块对对方项目的反向请求均由应用层 `WorkflowLockOrderError` 在 1 毫秒内拒绝，未进入数据库死锁检测或 `lock_timeout` 等待。

**P2-1 已关闭，建议正式关闭 P2-1。** 本报告不替代项目负责人/ChatGPT 对 B1 的最终签收，也不代表批准开始 B2。

## 2. 审查范围与差异核对

本次审查期间未修改 `workflow_locks.py`、`prompt_files.py`、测试代码、模型、迁移、原有实施报告、原有审查报告或既有 ZIP，未执行 Alembic，未执行 Git commit/reset/clean/stash/checkout。

与 R1 审查包逐文件比较：

- `apps/api/app/services/workflow_locks.py` 与 R1 版本逐字节一致，无业务实现变化。
- `apps/api/app/services/prompt_files.py` 与 R1 版本逐字节一致，无本批改动。
- `apps/api/tests/test_workflow_locks_postgres.py` 相对 R1 仅新增 `_sqlstate`、`_database_scalar` 两个辅助函数，以及目标跨块双会话回归用例；原有 12 个 PostgreSQL 用例均保留。
- `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` 含测试与实施报告两个文件，解包后 SHA-256 与当前工作区一致：

| 文件 | SHA-256 |
| --- | --- |
| `apps/api/tests/test_workflow_locks_postgres.py` | `df55bb55e95a5990a7f4b523f168f4eadb8f7aa90e47ccdbccfde09e64fb4d81` |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md` | `177ac7133928793a652cf25e1380fc9fae8b49990c12f769a739be26358b669f` |

目标用例位于 `apps/api/tests/test_workflow_locks_postgres.py:530-642`；辅助函数位于 `:252-268`；测试夹具位于 `:209-241`。

## 3. P2-1 核心目标逐项核查

| 核查项 | 结论 | 独立证据与分析 |
| --- | --- | --- |
| 1. 两个 Session 是否使用独立 PostgreSQL 连接 | 通过 | 模块夹具使用 `NullPool`（`:233`），两个线程各自创建独立 `Session`（`:568`），并在各自事务内查询 `pg_backend_pid()`（`:575`）；断言两个 PID 均为整数且不相等（`:634-636`）。独立探针实测两会话 PID 为 66、67，并同时存在于同一临时库的 `pg_stat_activity` 中。 |
| 2. 第一个块是否分别取得项目 A/B 的锁 | 通过 | 两个 outcome 的 `first` 分别为 `PROJECT_A`、`PROJECT_B`，第一块内调用 `lock_project`（`:571-572`），其 SQL 带 `FOR UPDATE`。独立探针在两会话都停在块间时，用第三条连接分别对项目 A、B 执行 `SELECT ... FOR UPDATE NOWAIT`，两行均返回 `55P03`；同时 `pg_locks` 显示两个 backend 均对 `projects` 持有 `RowShareLock`。 |
| 3. 第一个块退出后根事务是否仍存在 | 通过 | 两线程在进入第一块前显式 `session.begin()`（`:570`），`workflow_write` 成功退出不提交（`workflow_locks.py:121-144`）。退出第一块后检查 `session.get_transaction()` 非空、`session.in_transaction()` 为真、`state.transaction_id == id(root)`（`:573-583`）。独立探针中两 backend 在该时点均为 `idle in transaction` 且 `xact_start` 非空。 |
| 4. 是否通过 Barrier 确定性会合 | 通过 | `threading.Barrier(2, timeout=5)`（`:539`）仅由两个工作线程使用；每个线程先退出第一块、完成根事务和状态检查并读取 PID，再调用 `barrier.wait()`（`:584`）。若任一侧在会合前失败，外层异常路径调用 `barrier.abort()`（`:596-602`），另一侧不会静默卡住。主线程等待两个线程 `join(8)` 后断言均非存活（`:613-617,632`）。 |
| 5. 第二个块是否分别请求对方项目 | 通过 | 第一侧先 A 后 B，第二侧先 B 后 A（`:540-560`）；Barrier 返回后才进入第二个独立 `workflow_write` 块并调用 `lock_project(..., outcome.second)`（`:586-588`）。两个块之间没有提交、回滚或新事务。 |
| 6. 是否由应用层 `WorkflowLockOrderError` 拒绝 | 通过 | 测试要求两侧结果均为精确的 `WorkflowLockOrderError`（`:637`）、异常链无 SQLSTATE（`:638`）、第二个块从进入到拒绝耗时小于 1 秒（`:639`）。当前实现中第二个块只先执行 `SET LOCAL lock_timeout = '2s'`，随后 `_prepare_single` 在发出反向 `FOR UPDATE` 前比较已持项目 ID 并拒绝（`workflow_locks.py:121-144,158-169,328-334`）。独立探针实测两侧分别在 0.693 ms、0.753 ms 被拒绝，SQLSTATE 均为 `null`；PostgreSQL 的 `deadlock_timeout` 为 1000 ms，应用 `lock_timeout` 为 2 秒，与毫秒级拒绝有明确量级差异。 |
| 7. 是否能够证明未发生 `40P01` | 通过 | 首先，两侧错误类型是应用异常而非 SQLAlchemy/DBAPI `OperationalError`，且无 SQLSTATE；其次，测试在前后查询本临时库 `pg_stat_database.deadlocks` 并要求相等（`:562-565,619-622,641`）；再次，所有 session 处理完毕后要求本库其他连接无打开事务（`:623-631,642`）。独立探针在结束时额外等待 1.2 秒再读统计，当前实现死锁增量为 0；同结构的历史状态丢失对照则使死锁计数增加 1，说明该观察有效。 |
| 8. 是否存在误报可能 | 未发现 | 异常捕获范围虽为 `BaseException`（`:589,596`），但最终断言收窄为精确异常类型、SQLSTATE 为 `None`、耗时小于 1 秒，并同时核对 PID、跨块状态、清理状态、死锁计数和后台连接，不会把数据库超时、锁等待、未知异常或线程未结束当作通过。`state_kept` 先记录、后在主线程断言（`:576-583,633`），不是 Barrier 前的硬断言，因此若锁状态真的在退出第一块时丢失，线程仍会进入第二块并实际发出反向 `FOR UPDATE`，而不会被提前挡住。 |
| 9. 是否检查回滚、Session 关闭与资源清理 | 通过 | `WorkflowLockOrderError` 经 `workflow_write` 的 `BaseException` 路径回滚根事务并清除状态（`workflow_locks.py:142-155`）；测试 `finally` 在仍处于事务时兜底回滚，关闭前检查 `in_transaction() is False` 且锁状态为空（`:603-611`），随后关闭 Session。两线程结束后以新连接查询 `pg_stat_activity`，要求其他会话打开事务数为 0（`:623-631,642`）。模块夹具最终 `engine.dispose()` 并删除容器（`:239-241`），独立核对无残留 `wf6d3b-*` 容器。 |
| 10. 是否与既有锁顺序和事务生命周期规则一致 | 通过 | 历史路径是“同根事务退出第一个块后再次写入、反向请求同等级另一项目”。锁模块规定根事务内只能持有一个项目 ID，不同项目在 `_prepare_single` 中查询前拒绝（`workflow_locks.py:17-24,328-334`）；成功退出 `workflow_write` 保留根事务状态，仅在根事务结束或异常回滚时清理（`workflow_locks.py:106-155`）。新测试的断言与这两条规则完全一致，且未要求也不触发提交。 |

## 4. 独立 PostgreSQL 16.16 实测

### 4.1 环境与隔离

- Docker Client/Server：`29.10.2`。
- 镜像：`postgres:16.16-alpine3.25`，镜像 ID `sha256:32d89e53fae4fdd5b1dfc4d5b3bab30ddc63bc11828467ac89f80e4fcb9ae585`。
- 实库版本：`PostgreSQL 16.16 on aarch64-unknown-linux-musl`。
- Python 依赖：SQLAlchemy `2.1.10`、psycopg `3.3.10`、pytest `9.2.0`。
- 测试容器使用 `--rm`、不挂数据卷、只映射 `127.0.0.1` 的随机高位端口；连接串硬编码用户/库名 `wf_lock`，断言 URL 不含 `:5432/` 且当前数据库为 `wf_lock`（`:209-241,271-277`）。
- 表结构由 `Base.metadata.create_all(engine)` 建在空临时库中；**未执行 Alembic**。
- 为确认不连接工作室数据库，所有 pytest 与独立探针均显式设置不可达哨兵环境：`DATABASE_URL=postgresql+psycopg://forbidden@127.0.0.1:9/forbidden`、`PGHOST=forbidden.invalid`、`PGPORT=9`、`PGDATABASE=forbidden`、`PGUSER=forbidden`、`PGPASSWORD=forbidden`。目标测试全部通过，且源码不导入 `get_settings()`、不读取 `.env` 或该环境。
- 本次未运行会连接工作室数据库的完整仓库 pytest；只运行 PostgreSQL 锁模块和独立临时库探针。

### 4.2 pytest 结果

执行时均设置 `PYTHONDONTWRITEBYTECODE=1` 与 `PYTEST_ADDOPTS='-p no:cacheprovider'`，避免测试过程写入字节码或 pytest 缓存。

| 运行 | 结果 | 耗时 |
| --- | --- | ---: |
| 目标用例单独运行 | `1 passed` | 1.43s |
| PostgreSQL 锁测试模块完整运行（13 项） | `13 passed` | 3.53s |
| 目标用例重复运行第 1 次 | `1 passed` | 1.41s |
| 目标用例重复运行第 2 次 | `1 passed` | 1.37s |
| 目标用例重复运行第 3 次 | `1 passed` | 1.35s |
| 目标用例重复运行第 4 次 | `1 passed` | 1.36s |
| 目标用例重复运行第 5 次 | `1 passed` | 1.36s |

每次运行都启动并销毁独立 PostgreSQL 16.16 容器；5 次重复均无失败、无超时、无残留容器。

### 4.3 独立 backend PID、行锁与死锁计数探针

独立探针未修改仓库文件，自行启动一次性 PostgreSQL 16.16 容器，使用当前工作区的锁实现创建两个线程和两个 `Session`。两个线程各在第一个 `workflow_write` 中锁项目 A/B，退出第一块后等待主线程观察，再同时进入第二个块反向请求。

| 观察项 | 当前实现 | 仅清除 Session 锁状态的历史故障对照 |
| --- | --- | --- |
| 两个 Session 的 backend PID | 66、67（不同连接） | 74、75（不同连接） |
| 会话在块间状态 | 两者均为 `idle in transaction`，`xact_start` 非空 | 两者均为 `idle in transaction`，`xact_start` 非空 |
| 第三条连接对项目 A `FOR UPDATE NOWAIT` | `55P03`（A 已被持有） | `55P03`（A 已被持有） |
| 第三条连接对项目 B `FOR UPDATE NOWAIT` | `55P03`（B 已被持有） | `55P03`（B 已被持有） |
| 第二个块结果 | 两侧均 `WorkflowLockOrderError`，SQLSTATE 为 `null` | 一侧反向锁被接受（1006.600 ms）；另一侧 SQLSTATE `40P01`（1007.409 ms） |
| 应用层拒绝耗时 | 0.693 ms、0.753 ms | 不适用（进入数据库等待后触发死锁检测） |
| `pg_stat_database.deadlocks` 前→后 | `0 → 0`（增量 0） | `0 → 1`（增量 1） |
| 结束后本库其他打开事务数 | 0 | 0 |
| 线程是否全部结束 | 是 | 是 |

该对照仅在一次性的临时数据库探针中、于第一个 `workflow_write` 退出后删除 `session.info["workflow_lock_state"]`，用于模拟第一轮缺陷“退出块时清掉根事务锁状态”的旧行为；未修改业务代码或测试代码。它直接证明：

1. 两个 Session 确实分别持有 A/B 的项目行锁；
2. 历史清状态行为会让第二个块真实形成 PostgreSQL `40P01` 死锁；
3. 新测试采用的跨块 Barrier 结构能够区分当前修复与历史缺陷，而不是依赖数据库超时或偶然调度。

探针结束后容器已删除；全部 pytest 与探针结束后执行 `docker ps -a --filter 'name=wf6d3b'`，无任何残留容器。

## 5. 误报与覆盖边界判断

未发现会令 P2-1 测试假通过的关键缺口：

- 异常捕获后没有接受“任意异常”；最终只接受两侧均为 `WorkflowLockOrderError`、无 SQLSTATE、耗时小于 1 秒。
- Barrier 仅由两个工作线程参与；超时或任一侧提前失败会破坏屏障并使测试失败。
- 两侧 PID 不同且同时在线，排除了复用同一连接造成的假并发。
- 实际反向锁路径若回归，会因第一把行锁而进入等待，产生 `40P01`、`55P03`、超时或某侧反向锁被接受；这些结果全部不满足现有断言。
- 测试不仅检查应用异常，还检查锁状态跨块保留、Session 清理和数据库死锁计数。

两点非阻断说明：

1. `pg_stat_database.deadlocks` 的统计值属于补充证据，不能替代异常类型与 SQLSTATE 判断；即使统计有刷新延迟，精确异常类型与 `sqlstate is None` 仍能阻止历史死锁路径被误判为通过。
2. 模块夹具对 `_docker("rm", "-f", name)` 的返回码未断言（`:241`）。这是 R1 第二轮审查已记录的 P3-4，并非本批新增；本次独立实测未发现容器残留，不影响 P2-1 关闭。

## 6. Git 工作区与范围确认

- `HEAD` 仍为 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`，分支仍为 `main`。
- 本次审查唯一新增文件为 `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_AUDIT.md`。
- 审查前已有的 3 个已修改跟踪文件及全部未跟踪成果保持不变。
- 关键受保护文件在审查前后 SHA-256 未变化：

| 文件 | SHA-256 |
| --- | --- |
| `apps/api/app/services/workflow_locks.py` | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` |
| `apps/api/app/services/prompt_files.py` | `c617cfe182514ade1ad07700cb2a3a500ffc95942ed750ef49639113f62643da` |
| `apps/api/tests/test_workflow_locks_postgres.py` | `df55bb55e95a5990a7f4b523f168f4eadb8f7aa90e47ccdbccfde09e64fb4d81` |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md` | `177ac7133928793a652cf25e1380fc9fae8b49990c12f769a739be26358b669f` |
| `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_AUDIT.md` | `96fad45a707267d0019cb6284a9994a3f98c78c6bfbf1d72170384e43ea82840` |

- 四份既有 ZIP 均未被覆盖或重打包：
  - `ai-media-studio-6D-3A-review.zip`：`a3164201d88d5d63b378db4d2258093856dafa2d0a4872343d8e0113cbd04895`
  - `ai-media-studio-6D-3B-B1-review.zip`：`608a67cadd862e75a6e854f29d120855e68a652ab710174731e115ef22d026c8`
  - `ai-media-studio-6D-3B-B1-R1-review.zip`：`a2964489f891dd4fad32a20b871531f974e4698f5d25587a9094491661760df8`
  - `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip`：`0dac5cc0fcb79ec8cac5b54522d3080990ee4367c49610259a00415d438d7c01`
- `git diff --check` 无输出。

## 7. 最终验收意见

**最终结论：通过。**

P2-1 的跨块双 Session 真实 PostgreSQL 回归测试有效覆盖第一轮 `40P01` 历史路径，当前实现由应用层 `WorkflowLockOrderError` 及时拒绝，无数据库死锁、无锁等待、无资源或事务残留。建议正式关闭 P2-1。审查在此停止，不开始 B2，不修改业务实现，等待 GPT 最终验收。
