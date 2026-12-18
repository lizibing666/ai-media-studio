# 6D-3B-B1-R1 实施报告

本批次只修复 6D-3B-B1 独立审查中的两个 P1，并补上与之直接相关的测试和异常边界。没有开发 B2，没有新增迁移，没有修改 VideoTask，没有提交 Git。

基线 HEAD 与完成后 HEAD 都是 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。

## 1. P1-1 根因

`workflow_write` 原来在 `with` 块结束时就从 `session.info` 删除锁状态。数据库事务并没有在这个时候结束。`get_db` 要等到请求处理函数返回后才 `commit`，行锁也要保持到这次提交或回滚。

同一 Session、同一事务里再次进入 `workflow_write` 时，状态被当成新事务重新创建，最高锁等级和已锁定资源都被清空。锁顺序检查因此失效。两个真实 PostgreSQL 会话可以按相反顺序再次获取行锁，独立审查已经复现 `40P01`。

只改异常处理不能修好这个问题。状态必须跟着根事务走，而不是跟着一次 `with` 块走。

## 2. P1-1 修复

锁状态放在 `session.info["workflow_lock_state"]`，并记下根 `SessionTransaction` 的 `id`。

- 进入 `workflow_write` 时，若当前没有事务，则 `session.begin()`。若事务已由调用方或自动开始，则加入该根事务。
- 当前状态的事务标识与根事务一致时，重复进入只复用原状态，不重置等级和已锁定 id。
- 退出 `with` 块的成功路径不删除状态，也不提交。
- `SET LOCAL lock_timeout = '2s'` 放在 `try` 内。超时 SQL 由 `LOCK_TIMEOUT` 生成，不再写第二份 `'2s'`。
- 块内任何 `BaseException`（包括 `KeyboardInterrupt`、`SystemExit`、`CancelledError`）都先 `session.rollback()`，再继续抛出。回滚结束根事务。
- 进程内只注册一次 SQLAlchemy `Session.after_transaction_end`。回调只在 `transaction.parent is None` 时删除本 Session 的锁状态。SAVEPOINT 和 flush 子事务的结束不会清状态。
- 注册前用 `event.contains` 判断，避免重复监听。回调只弹出 `workflow_lock_state`，不改其他 Session 的数据。
- `workflow_write` 和锁助手在 `in_nested_transaction()` 为真时直接拒绝。SAVEPOINT 回滚不会释放根事务上已经持有的行锁，若继续在保存点内记锁，状态会和真实锁脱节。根事务上已取得的锁在保存点回滚后仍然有效，保存点结束后可以按原状态重入。
- 根事务提交、回滚或 Session 关闭导致根事务结束时，事件会清掉状态。下一次 `begin` 得到新的根事务对象，状态为空。

`get_db` 的生命周期没有改。成功时由它 `commit`，失败时由它再 `rollback()`。`Session.rollback()` 在已经没有事务时是空操作，所以 `workflow_write` 先回滚不会和 `get_db` 冲突。`with session.begin()` 在事务已被回滚时也不会再次提交。

## 3. P1-2 根因

实施计划写的是先锁模板，再调用 `lock_instance_chain`。`lock_instance_chain` 却总是从项目和选题重新加锁。模板等级已经高于项目，于是后一次加锁被 `WorkflowLockOrderError` 拒绝。

同一条父行也不能重入。等级检查写在“是否已持有同一 id”之前，已经持有项目或选题后再锁同一行，也会被当成降级。

## 4. 锁助手组合契约

合法顺序仍然是：

1. `project`
2. `content_idea`
3. `workflow_definition`
4. `workflow_instance`
5. `workflow_step_run`

可以跳过某一级，不能在持有更高等级之后去锁一条新的低等级资源。

需要模板和实例同时存在时，调用顺序是：

1. `lock_project`
2. `lock_content_idea`
3. `lock_workflow_definition`
4. `lock_instance_chain`

`lock_instance_chain` 先读出实例上的项目和选题，再锁这两行，然后锁实例。若这两行已经在本事务中持有，则幂等重入，包括已经锁过模板之后。它不会在模板之后去锁另一个项目或另一条选题。

只持有模板、还没有持有对应项目和选题时，调用 `lock_instance_chain` 仍然拒绝。那会在更高等级之后锁定新的项目行。

一个事务只保留一个项目、一条选题、一个模板。实例可以有多条，但新实例 id 必须大于本事务已经持有的最大实例 id。节点执行记录同样按 id 升序；空列表不加锁。已经持有的实例 id 或节点执行 id 可以再次请求。

这次只改了锁模块自己的说明。`6D-3B_IMPLEMENTATION_PLAN.md` 和其他架构文档没有改。计划里“先锁模板再调用 `lock_instance_chain`”那一句，按上面的契约理解：模板之前必须已经锁过同一项目和同一选题。

## 5. 幂等重入

项目、选题、模板在发查询之前先看状态里是否已是同一个 id。是则重新 `SELECT ... FOR UPDATE`，并再次检查归档状态，不降低已记录的最高等级。

同一个等级上的另一个 id 仍然拒绝。没有持有过的低等级新资源，在最高等级已经更高时仍然拒绝。重入某一行不会打开其他低等级资源。

多行锁继续按 id 升序获取。节点执行记录每锁到一条就记入状态，中途失败不会丢掉已经锁到的 id；异常离开 `workflow_write` 后整个事务回滚，这些记录随事务一起消失。

## 6. PostgreSQL 测试方法

`apps/api/tests/test_workflow_locks_postgres.py` 为本次测试单独启动 `postgres:16.16-alpine3.25`。

- 容器名 `wf6d3b-r1-<端口>`，`--rm`，不挂数据卷。
- 只绑定 `127.0.0.1` 上的临时高位端口，连接串写死为 `postgresql+psycopg://wf_lock@127.0.0.1:<端口>/wf_lock`。
- 不读取 `.env`、`get_settings()` 或工作室 `DATABASE_URL`。测试断言端口不是 5432，当前库名是 `wf_lock`，版本字符串包含 `PostgreSQL 16.16`。
- 表结构用 `Base.metadata.create_all` 建在这个空库上，不调用 Alembic，不连接工作室库。
- 认证使用容器内 `trust`，连接串不包含口令。
- 结束后 `docker rm -f` 删除容器。本次完整 pytest 之后，没有残留的 `wf6d3b-r1-*` 容器。

同步方式：

- 反向加锁：两个线程各自锁住不同项目后在 `threading.Barrier` 上会合，再请求对方的项目。修复后在发出第二条 `FOR UPDATE` 之前抛出 `WorkflowLockOrderError`。若退回旧行为，两条会话会互相等待并出现 `40P01` 或锁超时。测试要求两个线程都在 1 秒内得到顺序错误，并且线程能够结束。
- 锁等待：持有者锁住项目后设置 `Event`，再等待释放事件。等待者看到持有事件后才去锁同一行。断言 SQLSTATE `55P03`，耗时在 1.5 秒到 4.5 秒之间。没有用 sleep 猜测窗口。

覆盖的真实行为：事务内状态持续、提交后清空、回滚后清空、下一事务不继承、自动开始和显式开始、SAVEPOINT 拒绝、保存点回滚后根事务状态仍在、合法组合、只持有模板时拒绝实例链、同一父行重入、高等级之后拒绝另一条低等级资源、多实例和多节点执行记录的升序与重入、双会话顺序拒绝、双会话锁等待超时。

`ScriptedSession` 仍保留，用来检查 SQL 形态和异常分支。它不代替上述 PostgreSQL 测试。

## 7. 测试结果

在 `apps/api` 执行：

```text
.venv/bin/pytest -q --tb=line
217 passed, 1 warning in 15.93s
```

唯一警告是 Starlette 对 `httpx` 的既有弃用警告，与本批次无关。

其中 `tests/test_workflow_locks_postgres.py` 为 12 个真实 PostgreSQL 用例，全部通过。提示词加载器测试和 6D-3A 既有测试没有失败。

虚拟环境里没有 ruff 和 mypy。已对本次修改的锁模块、提示词模块和对应测试做 `compileall`。

完整 pytest 仍会运行原来的工作室库用例。那些用例本来就会连接工作室数据库。本批次的新测试没有使用那条连接，也没有执行 `alembic upgrade`。

## 8. 五个 P2

### P2-1 仓库锁测试缺少真实 PostgreSQL 双会话回归

已修复。隔离的 PostgreSQL 16.16 容器覆盖了双会话顺序拒绝和 `55P03` 锁等待，也覆盖提交、回滚和同一事务跨块重入。

### P2-2 提示词加载器没有固定或解析可信根目录

未在本批次修改行为，暂缓。

风险：`O_NOFOLLOW` 只作用于打开的最后一个路径组件。根路径的祖先若是符号链接，内核仍会跟随。审查已在 macOS 上确认这一点。

不在这里用 `realpath()` 再 `open`。解析和打开不是同一次操作，中间仍有替换窗口。从 `/` 逐级 `O_NOFOLLOW` 在 macOS 上也会失败，因为 `/var` 和 `/tmp` 本身是符号链接，测试和本机临时目录都依赖它们。

当前加载器不接受调用方选择根以外的路径，`prompt_key` 也不能带出根目录。生产路由尚未存在。后续应在进程启动时打开并缓存可信 `prompts/` 目录描述符，路由只接收 `prompt_key`。安排在开放提示词读取接口时做，不放到 B2 业务功能里顺带处理。

### P2-3 并发竞态测试没有确定性命中关键窗口

与本次安全回归直接相关的部分已补上。`test_stat_window_rejects_a_replaced_directory_entry` 在 `open` 之后、`stat` 核对之前替换目录项，断言得到 `PromptSymlinkError`，并且异常和返回值都不含根外内容。

原有两个线程测试仍然会吞掉预期错误，也不统计命中次数。它们继续作为压力烟雾测试，不作为窗口证明。证明窗口的是上面的确定性替换。没有为了让线程测试“更好看”而放宽加载器。

### P2-4 少量底层 OSError 未封装，fstat 可能泄漏描述符

已修复。`fstat` 失败时关闭刚打开的描述符，再抛出不含路径的 `PromptAccessError`。`read` 的 `OSError` 同样封装。`EACCES`、`EPERM`、`EMFILE`、`ENFILE`、`EIO` 不再报成文件类型错误。

成功路径和失败路径都会关闭文件描述符和当前目录描述符。关闭其中一个失败时，仍会尝试关闭另一个。中间目录描述符关闭失败时抛出 `PromptAccessError`，`finally` 仍关闭当前目录。已有测试覆盖 `fstat` 失败后的关闭，以及文件关闭失败后目录仍然关闭。

### P2-5 SET LOCAL 在 try 外，BaseException 不回滚

已随 P1-1 修复。`SET LOCAL` 在 `try` 内。任何 `BaseException` 都回滚根事务并清掉锁状态。没有用吞掉异常的方式绕过锁顺序。

## 9. 剩余风险

- P2-2 仍在。可信根目录的祖先符号链接要等启动时的目录描述符缓存，不能靠本次加载器单独消除。
- 线程版提示词竞态测试仍然没有命中计数。确定性替换测试覆盖了 inode 核对分支。
- 审查里的 P3-1 还在：加载器只检查提示词正则是 CHECK 表达式的子串，没有核对长度上限和 NULL 语义。这不是本次五个 P2，没有顺手改检查强度。
- P3-2 已顺带消除：超时 SQL 由 `LOCK_TIMEOUT` 生成。
- 一个事务只能有一个项目、一条选题、一个模板。实例和节点执行记录必须按 id 升序追加。调用方需要按这个契约编排，锁模块不会为了方便把顺序检查关掉。
- 工作流锁不能在 SAVEPOINT 内获取。保存点可以用于其他语句，不能用于绕过根事务上的锁记录。
- 监听器挂在 `Session` 类上，只删除本模块的状态键。测试进程不会重复导入该模块；若将来热重载模块，需要避免再注册一个回调。当前代码用模块标志和 `event.contains` 防重复。
- 完整 pytest 的旧用例仍连接工作室数据库。本批次没有新增迁移，也没有升级工作室库。

## 10. 文件变更

本次新增或修改：

- `apps/api/app/services/workflow_locks.py`：锁状态绑定根事务，幂等重入，组合契约。
- `apps/api/tests/test_workflow_locks.py`：脚本会话改为带事务对象；补充跨块、重入、组合和监听器测试。
- `apps/api/tests/test_workflow_locks_postgres.py`：隔离 PostgreSQL 16.16 测试。
- `apps/api/app/services/prompt_files.py`：描述符关闭和 `PromptAccessError`。
- `apps/api/tests/test_prompt_files.py`：确定性 inode 窗口、`fstat` 关闭、关闭失败仍释放目录。
- `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_REPORT.md`：本报告。

没有修改已有 Alembic 版本、VideoTask、6D-3A 模型、6D-3B 实施计划和其他架构文档。原来的 `ai-media-studio-6D-3B-B1-review.zip` 和 `6D-3B-B1_IMPLEMENTATION_REPORT.md`、审查报告都保留。

没有执行 `git commit`、`git reset`、`git clean` 或 `git stash`。
