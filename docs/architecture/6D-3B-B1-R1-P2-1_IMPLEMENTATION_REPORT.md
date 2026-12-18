# 6D-3B-B1-R1 P2-1 实施报告

本批次只补第一轮 `40P01` 死锁路径的仓库回归测试。没有修改 `workflow_locks.py`、`prompt_files.py`、模型、迁移或 Alembic。没有连接工作室数据库来建测试库，没有提交 Git，没有开始 B2，也不把 B1 标成正式通过。

HEAD 仍是 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。

## 1. 历史故障路径

第一轮缺陷是：`workflow_write` 在离开 `with` 块时清掉 `session.info` 里的锁状态，但数据库事务还在。同一事务再次进入 `workflow_write` 时等级被重置。

两个独立 PostgreSQL 会话可以因此打出相反的行锁：

1. 会话 A 在第一个块锁项目 A，离开块。
2. 会话 B 在第一个块锁项目 B，离开块。
3. 两边都还持有自己的第一把行锁。
4. 会话 A 进入第二个块去锁项目 B。
5. 会话 B 进入第二个块去锁项目 A。

旧实现会真的发出第二条 `FOR UPDATE`，PostgreSQL 报 `40P01`。R1 把锁状态留在根事务上，第二个块仍记得已经锁过的项目，所以在发第二条 `FOR UPDATE` 之前抛出 `WorkflowLockOrderError`。

第二轮审查确认当前实现已挡住这条路径，但仓库里的双会话测试把两次加锁写在同一个 `workflow_write` 块里。那个测试看不出“离开块时清状态”。单会话跨块测试也不是两个连接上的死锁复现。

## 2. 新测试对应的锁顺序

新增 `test_two_sessions_reject_cross_block_opposite_locks_without_deadlock`。

两个线程各持有一个 SQLAlchemy `Session`。`NullPool` 下每个 Session 使用自己的 PostgreSQL 连接。测试读取两个 `pg_backend_pid()`，并断言它们是不同的整数。

| 会话 | 第一个 `workflow_write` | 离开块之后 | 第二个 `workflow_write` |
| --- | --- | --- | --- |
| A | `lock_project(PROJECT_A)` | 根事务仍在，状态仍指向该根事务和项目 A | `lock_project(PROJECT_B)` |
| B | `lock_project(PROJECT_B)` | 根事务仍在，状态仍指向该根事务和项目 B | `lock_project(PROJECT_A)` |

`PROJECT_A` 是 `10000000-0000-0000-0000-000000000001`，`PROJECT_B` 是 `10000000-0000-0000-0000-000000000002`。

会合点在第一个块结束之后、第二个块开始之前。两边都已经离开第一块，并且事务还没提交。这和第一轮死锁的时间点一致，不是在同一个块里连续加两把锁。

## 3. 跨块状态怎么验证

离开第一块后、进入 Barrier 前，每个会话检查：

- `in_transaction()` 为真。
- `session.info["workflow_lock_state"]` 还在。
- 状态上的 `transaction_id` 等于当前根事务对象的 `id`。
- 已记录的项目 id 是本会话第一块锁住的那个项目。
- 最高等级仍是项目级 `0`。

然后两边在 `threading.Barrier(2)` 上会合。Barrier 超时 5 秒，用来确认两个第一块都已经结束，不用 sleep 猜测。任一边在会合前失败会 `barrier.abort()`，另一边不会一直停在会合点。

会合之后才进入第二个 `workflow_write`，只请求对方的项目。第二个块里不再先做断言，这样如果状态在离块时被清掉，第二条 `FOR UPDATE` 仍会发出，测试会看到数据库死锁或锁超时，而不是被提前的断言挡住。

## 4. SQLSTATE 结果

R1 实现上，两边第二个块都抛出 `WorkflowLockOrderError`。这是应用层异常，异常链上没有 SQLSTATE。测试断言：

- 异常类型是 `WorkflowLockOrderError`。
- 提取到的 SQLSTATE 是 `None`，因此不是 `40P01`，也不是 `55P03`。
- 第二个块从进入到抛错的耗时小于 1 秒。10 次运行都满足这一点，没有落到死锁检测或 2 秒锁超时。
- `pg_stat_database.deadlocks` 在两个线程前后不变，数据库没有记下一笔新死锁。

现有的同块双会话测试和 `55P03` 等待测试没有删除。同块测试仍然不能单独代表这条历史路径。

## 5. 会话清理

`WorkflowLockOrderError` 离开 `workflow_write` 时，锁模块会回滚该根事务。测试在 `finally` 里如果发现事务还在，会再回滚一次，然后关闭 Session。关闭前断言事务已经结束，并且锁状态已经没有了。

两个线程 `join` 之后，用另一条短连接查询 `pg_stat_activity`：除探针自己的后端外，没有 `xact_start` 非空的会话。测试结束时没有遗留事务。容器由原有夹具 `docker rm -f` 删除。连续运行和全量 pytest 之后，没有名为 `wf6d3b-r1-*` 的容器。

## 6. 数据库隔离

沿用 `test_workflow_locks_postgres.py` 的模块夹具：

- 镜像 `postgres:16.16-alpine3.25`。
- `--rm`，不挂数据卷。
- 只绑定 `127.0.0.1` 的临时高位端口。
- 库名和用户都是 `wf_lock`，连接串不包含工作室 URL，也不读 `.env` 或 `get_settings()`。
- 表由 `Base.metadata.create_all` 建在这个空库上。
- 端口被断言不是 5432。

这次没有新增迁移，也没有执行 `alembic upgrade`。

完整 pytest 仍会运行仓库里原有的工作室库用例。那些用例本来就会连接工作室数据库。本次新增测试不使用那条连接。

## 7. 测试结果

新增测试单独运行：1 通过，1.60 秒。

同一测试连续 10 次，每次单独启动并删除容器：

| 次序 | 结果 | 耗时 |
| --- | --- | --- |
| 1 | 通过 | 1.49s |
| 2 | 通过 | 1.42s |
| 3 | 通过 | 1.41s |
| 4 | 通过 | 1.42s |
| 5 | 通过 | 1.40s |
| 6 | 通过 | 1.42s |
| 7 | 通过 | 1.39s |
| 8 | 通过 | 1.41s |
| 9 | 通过 | 1.36s |
| 10 | 通过 | 1.40s |

耗时包含容器启动。锁拒绝本身被断言限制在 1 秒以内。

PostgreSQL 文件全量：`13 passed in 3.59s`。原来 12 个用例加上这一条。

完整 pytest：

```text
218 passed, 1 warning in 15.76s
```

警告仍是 Starlette 对 `httpx` 的既有弃用提示。

## 8. Git 修改范围

本次写入的文件：

- `apps/api/tests/test_workflow_locks_postgres.py`：新增跨块双会话测试，以及读取 SQLSTATE 和数据库计数的两个测试辅助函数。
- `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md`：本报告。
- `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip`：审查包。

没有修改业务锁逻辑。已跟踪的三份 6D-3A 差异、已有迁移和其他未跟踪文件都保持原样。三份旧 ZIP 的内容和时间戳没有被覆盖：

- `ai-media-studio-6D-3A-review.zip`：100632 字节，SHA-256 `a3164201d88d5d63b378db4d2258093856dafa2d0a4872343d8e0113cbd04895`
- `ai-media-studio-6D-3B-B1-review.zip`：58695 字节，SHA-256 `608a67cadd862e75a6e854f29d120855e68a652ab710174731e115ef22d026c8`
- `ai-media-studio-6D-3B-B1-R1-review.zip`：85323 字节，SHA-256 `a2964489f891dd4fad32a20b871531f974e4698f5d25587a9094491661760df8`

## 9. 新增问题

没有改业务实现，所以没有引入新的锁行为。测试辅助只在失败时中止 Barrier，避免一个线程先失败后另一个线程空等。

完整 pytest 里的旧用例仍会连接工作室数据库。这不是本测试新增的连接。
