# 6D-4A / 6D-4C 整合整改独立审查报告

日期：2026-12-19。审查角色：独立代码审计员。

审查基线 HEAD：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。

审查对象是本轮工作区的实际代码、测试、实施报告和审查包，不采信 Cursor Agent 的自检结论作为证明。本次为只读审计：没有修改任何业务代码、测试代码、架构合同或既有报告，没有执行 Alembic，没有连接工作室数据库，没有修改 `workflow_locks.py`，没有 commit、reset、clean、checkout、stash，没有移动或覆盖旧 ZIP。

本次新增文件只有本报告及 `ai-media-studio-6D-4A-4C-consolidated-independent-audit.zip`。真实 PostgreSQL 测试均通过 `apps/api/tests/conftest.py:84-140` 的一次性 `postgres:16.16-alpine3.25` 容器执行：无数据卷、随机高位端口、`wf6d3b_` 临时库、仅监听 `127.0.0.1`，结束时由夹具 `docker rm -f`；建表使用 `Base.metadata.create_all`，不执行迁移脚本。

## 1. 结论摘要

| 审查项 | 结论 | 核心判断 |
| --- | --- | --- |
| 6D-4A | **通过** | 直接后继回放、同键并发、不同键并发、旧 attempt 隔离、约束名区分、`READ COMMITTED`、`40001`、回滚和锁超时均由代码、真实 PostgreSQL 测试及独立探针支持；D-01 的提交后残留事务已修复，计划中标给 4A 的历史回归全部补齐。没有剩余 P0/P1/P2 阻断项。 |
| 6D-4C | **通过** | 固定可信锚点、逐段 `openat`、`O_NOFOLLOW`、请求 FD 副本、大小限制、错误映射和根路径替换安全均成立；OI-46 稳定性修复合理，独立重复 100 轮通过；D-02 已有强制回归。没有剩余 P0/P1/P2 阻断项。 |
| D-01 | **已关闭** | 首次成功、幂等回放、锁超时、事务回滚、实例关闭、一次及连续两次 `40001` 后，`Session.in_transaction()` 均为假。提前只读拒绝仍会留下只读事务，由调用方或 `get_db()` 回滚；这是独立的 P3 事务卫生问题，不是原 D-01 的提交后新事务。 |
| OI-08 | **已关闭** | 领取锁超时测试占用真实项目行锁，断言约 2 秒超时、无 attempt、实例仍为 `draft`。 |
| OI-22 | **已关闭** | 双 Session 同键并发领取只留一行且只有一个活动 attempt；原不同键并发测试保留。 |
| OI-25 | **已关闭** | 成果插入并 flush 后注入汇总失败，步骤、成果和实例整体回滚。 |
| OI-26 | **已关闭** | 领取插入后强制实例更新失败，数据库无新 attempt，实例保持 `draft`。 |
| OI-27 | **已关闭** | 项目归档、选题归档和跨工作区矩阵均覆盖 start/succeed/fail/retry，且断言数据库行未改变。 |
| OI-28 | **已关闭** | 同一选题两个实例并发成功得到连续版本 1、2，后一版父指针指向前一版。 |
| OI-49 | **已关闭** | 活动冲突、旧幂等键冲突和成果版本冲突已有可区分的 message 或 code；旧键仍为 409。 |
| OI-46 | **已关闭** | 空文件窗口和 `ENOTDIR` 都是根内安全结果；测试仍拒绝 `SECRET_OUTSIDE`，独立 100 轮零失败。 |
| D-02 | **已关闭** | 根目录打开后被改名并替换为指向根外的符号链接，通过原 FD 仍只读到旧根内容，FD inode 与清理均正确。 |
| 测试顺序问题 | **P3，非生产阻断** | 是既有测试数据隔离缺陷，不是生产代码缺陷，也不是本轮首次引入；影响任意顺序全量回归可信度，不影响当前固定验收命令和 4A/4B 合同判断。 |

既有 `docs/architecture/6D-3_OPEN_ITEMS.md` 台账未关闭计数为 **P0=0，P1=2，P2=21，P3=7**。本次独立审计新增 **P0=0，P1=0，P2=0，P3=3**。去重后的当前总数为 **P0=0，P1=2，P2=21，P3=10**。

本轮新增 P3：

1. AUD-01：共享测试库和全库计数断言造成测试顺序依赖。
2. AUD-02：`retry_step_run` 的提前只读拒绝路径在服务边界保留只读事务。
3. AUD-03：整改审查 ZIP 未包含 6D-4C 实现与入口文件，包本身不足以复核 4C。

## 2. 独立核验方法与执行结果

本次先核对 Git、ZIP 和各文件摘要，再逐行审读实际实现与测试断言，最后执行独立测试和探针。没有仅凭测试名称或实施报告作出结论。

### 2.1 测试环境

- Python 3.12.16，pytest 9.2.0，FastAPI 0.168.1，SQLAlchemy 2.1.10，psycopg 3.3.10。
- 真实数据库夹具断言 PostgreSQL 为 16.16，隔离库名匹配 `wf6d3b_[0-9a-f]{16}`，端口拒绝 5432；没有连接工作室 URL。
- 所有 pytest 均使用 `PYTHONDONTWRITEBYTECODE=1`、临时 pycache 目录和 `-p no:cacheprovider`，没有向工作区写入测试缓存。

### 2.2 实际执行结果

| 命令或探针 | 结果 |
| --- | --- |
| `pytest tests/test_workflow_step_runs.py tests/test_b2_scope.py tests/test_prompt_files.py tests/test_prompt_http.py tests/test_health.py -q` | **98 passed**，1 条既有 Starlette/httpx 弃用警告 |
| `pytest tests/test_workflow_instances.py tests/test_workflow_definitions.py tests/test_content_ideas.py tests/test_artifact_reviews.py tests/test_workflow_locks.py -q` | **60 passed**，1 条同弃用警告 |
| `pytest tests/test_workflow_instances.py tests/test_workflow_step_runs.py -q` | **61 passed**，说明反向顺序可通过 |
| `pytest tests/test_workflow_step_runs.py tests/test_workflow_instances.py::test_create_failure_rolls_the_transaction_back -q` | **1 failed, 53 passed**；全库 `workflow_step_runs` 为 76，详见第 8 节 |
| 从 `git archive HEAD` 创建临时基线副本，执行同样两步测试 | **1 failed, 12 passed**；全库计数为 14，证明顺序依赖在本轮之前已存在 |
| `pytest tests/test_prompt_files.py -q` | **27 passed** |
| 两个替换竞态测试连续 100 次独立进程运行 | **100/100 通过，0 失败**；共 16,000 次并发读取 |
| 临时 D-01 全路径探针（真实 PostgreSQL 16.16） | **通过**；含真实延迟约束触发器产生的 commit 阶段 `40001` |
| `npm test`（`apps/web`） | **3 个测试文件，43 passed** |
| `npx vue-tsc --noEmit`（`apps/web`） | **退出码 0** |
| `git diff --check` | **退出码 0** |

## 3. 6D-4A 独立审查

### 3.1 重试幂等与并发合同

| 检查项 | 结论 | 代码与测试证据 |
| --- | --- | --- |
| 直接后继同键回放 200，首次新键 201 | **通过** | `apps/api/app/services/workflow_step_runs.py:652-661,824-850` 校验不同 id、同工作区/实例/步骤、`attempt_number == parent + 1`、`trigger == 'retry'` 和键相等；`apps/api/tests/test_workflow_step_runs.py:729-739,1602-1626` 查询真实行并断言 id 不变、总行数不变。 |
| 父键、更早键、跳跃键拒绝 | **通过** | `_matches_successor` 对 attempt 差值、run id 和 trigger 全部校验；`test_workflow_step_runs.py:297-330,900-914` 直接构造跳跃键。父行键和跨 workspace 也均断言 409/404 且不插入。 |
| 同键双 Session 并发只产生一个 attempt | **通过** | `test_workflow_step_runs.py:742-776` 用两个线程、独立 Session 和 Barrier 同时重试；结果为一个 `created=True`、一个 `created=False`，两者 id 相同，数据库只有父行加一行 attempt 2。 |
| 不同键并发正确处理 | **通过** | `test_workflow_step_runs.py:779-811` 两把不同新键并发，结果为一个成功、一个 `StepRunTransitionError`，数据库仅一行新 attempt、活动数 1，不回放胜者正文。 |
| 已关闭实例和归档项目优先级 | **通过** | `workflow_step_runs.py:838-850` 在加锁写入前先做只读四元组查找，直接后继重放不受实例关闭或项目归档影响；`test_workflow_step_runs.py:834-897` 覆盖 succeeded、cancelled 和 archived project；新键仍由写入路径返回 422。 |
| 旧 attempt 不能污染新 attempt | **通过** | `succeed_step_run`/`fail_step_run` 在 `workflow_step_runs.py:442-538` 使用同组 `_lock_execution`，条件更新同时限定原 run id、workspace 和 `status='running'`；`test_workflow_step_runs.py:1266-1552` 覆盖迟到成功、迟到失败与新成功/新失败交错，旧行保持原终态，成果只挂新 run。 |
| `READ COMMITTED` 检查 | **通过** | `workflow_step_runs.py:611-620` 在写入前执行 `SHOW transaction_isolation` 并精确比较 `read committed`；`apps/api/app/db/session.py:11-15` 未改写隔离级别；`test_workflow_step_runs.py:722-726` 对隔离库校验。 |
| B1 锁顺序、锁超时和事务回滚 | **通过** | `_lock_execution`（`workflow_step_runs.py:255-299`）按项目→选题→模板→实例→排序 step runs 加锁；`workflow_locks.py` 未改，SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`；锁超时 55P03 映射为 `lock_timeout` 且不做补偿读取。 |

### 3.2 `23505` 约束名区分与 `40001` 边界

`apps/api/app/services/workflow_step_runs.py:541-562` 只读取 psycopg 驱动诊断中的 `constraint_name`，没有文本兜底：

- `uq_workflow_step_runs_idempotency`：确认回滚后在新只读事务查回，只有直接后继才 200。
- `uq_workflow_step_runs_attempt`：409 `workflow_step_run_attempt_conflict`，不回查成 200。
- `uq_workflow_step_runs_one_active`：409 `workflow_step_run_active_conflict`，不回查成 200。
- 其他约束名或读不到约束名：500 `database_constraint`，不回查成 200。

`test_workflow_step_runs.py:917-1085` 分别构造幂等、父键、attempt、one-active 和无约束名五种路径并查询真实行；其中幂等冲突用例隐藏前两次查找，强制数据库触发 `uq_workflow_step_runs_idempotency`，然后断言第三次回查发生在回滚后的新事务中。

`40001` 处理限定在提交边界：`workflow_step_runs.py:565-582,781-862` 只对 SQLSTATE 恰好为 `40001` 且 `_rollback_confirmed()` 成功的失败自动重试一次；非 `40001`、提交结果不确定、回滚失败或第二次 `40001` 均不再次写入。独立探针在隔离 PostgreSQL 中创建 `DEFERRABLE INITIALLY DEFERRED` 约束触发器，让真实 commit 产生 SQLSTATE `40001`：

- 第一次真实 commit 失败后自动以同键重试，第二次提交成功，数据库为父行加 attempt 2，返回后无事务。
- 连续两次真实 commit 均被数据库以 `40001` 拒绝时抛出 `SerializationConflictError`，数据库仍只有父行，返回后无事务。

### 3.3 D-01 全路径事务核验

修复位置是 `workflow_step_runs.py:585-608,805-821`：提交业务写事务后，以新只读查询加载持久化结果，先 `session.expunge(row)` 保住字段，再提交结束只读事务；幂等回放同样经过 `_commit_read`。

独立探针使用默认 `Session(engine)`（`expire_on_commit=True`），在函数返回或抛出后、任何调用方清理之前直接记录 `session.in_transaction()`：

| 路径 | 结果 | 返回/抛出后是否残留事务 |
| --- | --- | --- |
| 首次新键重试成功 | `created=True`，attempt 2，2 行 | **否** |
| 同键幂等回放 | `created=False`，同一 id | **否** |
| 项目锁超时 | `StepRunLockTimeoutError`，无新行 | **否** |
| 插入后实例重开失败 | `StepRunTransitionError`，整笔回滚 | **否** |
| 实例已关闭的新键 | `WorkflowInstanceClosedError`，无新行 | **否** |
| 注入一次 `40001` 后重试成功 | 第 1 次提交失败，第 2 次提交成功，最终关闭只读事务 | **否** |
| 注入两次 `40001` | `SerializationConflictError`，仍只有父行 | **否** |
| 真实 PostgreSQL commit 阶段一次 `40001` | 自动重试成功，attempt 2 | **否** |
| 真实 PostgreSQL commit 阶段两次 `40001` | `SerializationConflictError`，无新行 | **否** |
| 旧幂等键冲突 | `StepRunConflictError` | **是（只读事务）** |
| run 不存在/跨工作区 | `StepRunNotFoundError` | **是（只读事务）** |
| 隔离级别不支持 | `IsolationLevelUnsupportedError` | **是（只读事务）** |

前九项覆盖首次成功、回放、锁超时、回滚、关闭和 `40001`，均证明 D-01 不是只在单一测试场景下通过。后三项发生在进入写入前的只读检查，没有业务写入或行锁；HTTP 请求中 `get_db()`（`apps/api/app/db/session.py:25-34`）会在异常路径回滚该只读事务后再访问结束。该残余作为 AUD-02 P3 记录，不重新打开原 D-01。

## 4. OI-08、OI-22、OI-25、OI-26、OI-27、OI-28 历史回归

以下结论来自实际测试体和真实数据库断言，不是按测试名称判定：

| 编号 | 测试位置及真正断言 | 独立运行 | 结论 |
| --- | --- | --- | --- |
| OI-08 | `test_workflow_step_runs.py:1802-1839`：另一 Session 持有项目行锁；领取在 1.5–5 秒内抛 `StepRunLockTimeoutError`；`_runs(instance)==[]`，实例仍 `draft`，持锁线程无异常。 | 已运行并通过 | **已关闭** |
| OI-22 | `test_workflow_step_runs.py:1842-1875`：双 Session 用同一键并发领取；数据库仅一行、活动数 1，所有成功返回值都指向同一 id。不同键测试 `:265-294` 保留并断言一方冲突、一方成功。 | 已运行并通过 | **已关闭** |
| OI-25 | `test_workflow_step_runs.py:1878-1893`：在 `create_artifact_version` 已 flush 成果后把 `_aggregate` 替换为抛错；断言步骤仍 `running`、`finished_at is None`、成果数 0、实例仍 `running`。 | 已运行并通过 | **已关闭** |
| OI-26 | `test_workflow_step_runs.py:1896-1936`：在 `before_flush` 中抢先修改实例状态，使领取的 `_mark_instance_running` 更新 0 行；断言无 attempt、实例仍 `draft` 且 `started_at is None`。 | 已运行并通过 | **已关闭** |
| OI-27 | `test_workflow_step_runs.py:1939-2017`：分别归档项目和选题，再执行 start、succeed、fail、retry，逐项断言异常和数据库行不变；另建其他 workspace，逐项验证 start/succeed/fail/retry 拒绝，活动状态不变。 | 已运行并通过 | **已关闭** |
| OI-28 | `test_workflow_step_runs.py:2020-2089`：同一选题创建两个实例并并发成功；查询真实成果表，断言版本 `[1,2]`、首版无父、次版父指针指向首版、两实例均成功。 | 已运行并通过 | **已关闭** |

定向测试文件当前含 53 项步骤执行测试；原有 44 项全部保留，新增 9 项覆盖 D-01 与上述历史回归。全组 98 项独立通过。

## 5. OI-49 结论

`apps/api/app/api/v1/workflow_step_runs.py:174-205` 已将三类冲突分开：

- 活动冲突：409 `workflow_step_run_conflict`，message 为 `This step already has an active attempt.`。
- 旧/非直接后继键：409 `workflow_step_run_conflict`，message 改为 `This idempotency key does not identify a direct retry.`。
- 成果版本冲突：409 `artifact_version_conflict`，message 为 `Artifact version conflict.`。

`test_workflow_step_runs.py:2092-2153` 既直接检查 `_map_write`，也通过 HTTP 对照活动冲突和旧键冲突的 message，并用注入的 `ArtifactVersionConflictError` 检查成果冲突 route、回滚后的步骤状态及成果数。旧键仍是 409，没有改成成功。**OI-49 已关闭。**

## 6. 6D-4C 独立审查

### 6.1 可信根、打开方式与路径安全

| 检查项 | 结论 | 代码与见证 |
| --- | --- | --- |
| 固定可信锚点 | **通过** | `apps/api/app/core/config.py:9-24` 用应用包路径拼接绝对 `prompts/`，不调用 `resolve()`；`open_prompt_root`（`prompt_files.py:122-145`）从文件系统根 `/` 开始逐段打开。 |
| 逐段安全目录打开 | **通过** | `prompt_files.py:130-145` 对 `/` 和每个路径段使用 `O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`，打开下一级后关闭上一级；失败时关闭已打开的全部 FD。 |
| 路径穿越和编码绕过 | **通过** | `_segments`（`prompt_files.py:213-223`）使用 `fullmatch` 和 ASCII 小写规则，拒绝空段、`.`、`..`、反斜杠、大写、非法扩展名和超长键；`test_prompt_files.py:76-98` 与 `test_prompt_http.py:118-164` 覆盖原始、URL 编码和超长路径。 |
| 最终文件不跟随符号链接 | **通过** | `prompt_files.py:267-293` 以 `O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK` 打开最终文件，`fstat` 必须为常规文件；随后 `os.stat(..., follow_symlinks=False)` 复核路径项不是符号链接且 dev/ino 与已打开 FD 一致。 |
| 实际读取上限 1 MiB | **通过** | `_read_limited`（`:296-309`）最多读取 `MAX_PROMPT_BYTES + 1`，`_decode_limited` 超限抛 `PromptTooLargeError`；HTTP 413 和正常路径测试覆盖边界且不泄漏正文。 |
| 请求只使用根 FD 副本 | **通过** | `read_prompt_from_root`（`:161-176`）先校验 key，再 `F_DUPFD_CLOEXEC` 复制根 FD；`finally` 只关闭副本。`test_prompt_files.py:437-477` 与 `test_prompt_http.py:229-251` 证明请求不会关闭共享根。 |
| 启动、失败、关闭 FD 生命周期 | **通过** | `main.py:12-22` 只在 lifespan 打开和关闭根 FD；导入应用不打开。`open_prompt_root` 在祖先符号链接或中途失败时清理中间 FD；请求异常时 `load_prompt_text_at` 的 `finally` 关闭文件及子目录 FD，关闭失败不覆盖原异常。 |
| 客户端不能选择根/project/workspace | **通过** | `api/v1/prompt_files.py:28,41-46,69-109` 拒绝 query/body 中的 `root`、`path`、`prompt_root`、`project_id`，`workspace_id` 由既有依赖拒绝；测试 `:182-212` 验证拒绝发生在 workspace 查询之前。 |
| HTTP 错误映射 | **通过** | `_raise_entry` 将 `ENOENT`→404、`ENAMETOOLONG`/`EINVAL`/`ENOTDIR`→422、`ELOOP`/确认符号链接→422、权限和 FD 资源错误→503；响应不含绝对路径或根外内容。 |

### 6.2 D-02 根目录被符号链接替换

`apps/api/tests/test_prompt_files.py:482-510` 的 `test_replaced_root_path_keeps_the_opened_directory` 先 `open_prompt_root(root)`，把 `root` 重命名为 `held`，再在原路径创建指向 `outside` 的目录符号链接，随后断言：

1. 原 FD 的 inode 与 `held` 相同且保持不变；
2. 通过原 FD 读取得到原根的 `SAFE`，响应中不出现 `SECRET_OUTSIDE`；
3. 缺失文件路径失败后根 FD 仍可用；
4. 关闭后描述符集合恢复到打开前。

实现只使用打开时得到的目录 FD，不重新按路径打开，因此路径替换不能把后续读取带到根外。**D-02 已关闭。**

### 6.3 OI-46 竞态测试稳定性

整改只改了两个测试的安全结果集合：

- `test_replacement_cannot_return_an_outside_target`（`test_prompt_files.py:159-199`）允许根内短暂空文件，但仍禁止 `SECRET_OUTSIDE`，只接受 `""` 或 `"SAFE_CONTENT"`。
- `test_directory_component_swap_cannot_escape`（`:202-256`）允许目录切换时因 `ENOTDIR` 得到的 `PromptPathInvalidError`，仍禁止 `SECRET_OUTSIDE`，成功读取只能是 `SAFE_CONTENT`。

这两个放宽都对应真实、安全的根内状态或拒绝路径，没有把外部内容或路径逃逸算作成功。实现的安全边界另有确定性测试 `test_stat_window_rejects_a_replaced_directory_entry`（`:312-334`）以及符号链接/路径穿越/FD 测试保护。独立连续 100 次运行两个竞态测试均通过，共 16,000 次读取，没有复现失败或内容泄漏。

**OI-46 已关闭。** 残余说明：这两个用例仍是概率型烟雾测试，`reads + rejected == 80` 不能证明每轮都同时命中成功与拒绝分支；若后续要求确定性目录替换窗口覆盖，可另加受控注入测试，但这不否定当前安全实现和稳定性修复。

## 7. 测试执行顺序问题

复现条件：同一 pytest 进程中先运行 `tests/test_workflow_step_runs.py`，再运行 `tests/test_workflow_instances.py::test_create_failure_rolls_the_transaction_back`。失败点固定为：

- `apps/api/tests/test_workflow_instances.py:380-382` 对整张 `workflow_step_runs` 计数并要求为 0；
- `apps/api/tests/conftest.py:84-140` 的 `workflow_pg` 是 session 级夹具，步骤测试提交的数据在后续测试中仍然存在；
- 当前工作区先步骤后实例时看到 76 行而失败；反向顺序 `workflow_instances -> workflow_step_runs` 为 61 项通过。

独立基线验证：把 `git archive HEAD apps/api` 解到 `/private/tmp` 的临时目录，运行 Git 基线的步骤测试再运行同一个实例测试，仍然失败并看到 14 行（1 failed, 12 passed）。这证明既有测试依赖并非本轮新增。

对五个问题的结论：

1. **性质**：是测试数据隔离缺陷，不是生产代码缺陷。失败测试只检查全表计数；生产逻辑中的实例事务已正确回滚，`instance_count` 断言也通过。
2. **是否已有**：是。HEAD 基线的 `conftest.py` 和 `test_workflow_instances.py` 未改，临时基线副本仍复现失败。
3. **本轮是否引入新污染**：没有引入新的污染机制，但本轮新增 10 个测试（9 个步骤测试加 1 个根替换测试），其中步骤测试在同一 session 库中留下更多行（基线复现 14 行，当前复现 76 行）。新增用例自身都按 instance/idea 查询，不新增对全表的依赖。
4. **是否影响回归可信度**：会影响“任意顺序全量回归”的可信度，任何重排或定向组合都可能暴露失败；当前报告中的分组命令和默认按文件名的顺序不受该失败影响。
5. **是否必须在 4A 正式验收前修复**：不是 4A 生产阻断项，但建议作为验收清理项尽快修复：将 `test_create_failure_rolls_the_transaction_back` 的全表断言限定为该 idea/instance 的行，或引入每测试事务/清表隔离。若验收要求“任意顺序全量 pytest 都可重复通过”，则必须修复后才能用该证据宣称全量回归通过；不能以单次单独通过掩盖该顺序依赖。

该问题定为 **AUD-01（P3）**，不改变 6D-4A 生产实现结论，也不作为阻止 6D-4B 的依据。

## 8. 缺陷明细

### AUD-01（P3）共享测试数据库导致测试顺序依赖

- **文件与位置**：`apps/api/tests/test_workflow_instances.py:347-382`（尤其 380-382）；`apps/api/tests/conftest.py:84-140`。
- **复现条件**：同一 pytest 会话先跑 `tests/test_workflow_step_runs.py`，再跑 `tests/test_workflow_instances.py::test_create_failure_rolls_the_transaction_back`。
- **影响**：只影响测试可信度，不影响生产事务；全表断言因其他测试留下的数据失败，使回归结果依赖执行顺序。
- **证据**：当前命令得到 1 failed、53 passed、全表计数 76；Git 基线临时副本得到 1 failed、12 passed、计数 14；反向顺序 61 passed。
- **建议**：把全表断言改成按本次创建的 idea/instance 过滤，或为每个测试提供独立事务/清库隔离；保留对“失败创建不留下该实例的 attempt”的断言。

### AUD-02（P3）`retry_step_run` 提前只读拒绝保留只读事务

- **文件与位置**：`apps/api/app/services/workflow_step_runs.py:838-850`（初始查找后直接抛错）、`:623-632`（`_load_run` 抛 not found）、`:616-620`（隔离级别不支持时抛错）。
- **复现条件**：对存在父行但使用父键/错误键调用 `retry_step_run`；或传不存在的 run id；或在进入写入前令 `_read_isolation()` 返回非 `read committed`。
- **影响**：服务函数抛错时 Session 上仍有未结束的只读事务。HTTP 请求的 `get_db()` 会在异常清理中回滚，且没有业务写入或行锁；直接调用服务层的代码若吞掉异常而不回滚，会占用连接/保持快照。
- **证据**：本次独立真实 PostgreSQL 探针记录到 `old-key-conflict StepRunConflictError open_tx True`、`missing-run StepRunNotFoundError open_tx True`、`unsupported-isolation IsolationLevelUnsupportedError open_tx True`；成功、回放、锁超时、回滚、关闭和 `40001` 路径均为 `False`。
- **建议**：在提前抛错的只读分支统一调用 `_rollback_confirmed` 并确认事务已结束，或把初始查找放进保证回滚的上下文；补充上述三条服务层断言。

### AUD-03（P3）整改审查 ZIP 缺少 6D-4C 实现文件

- **文件与位置**：`ai-media-studio-6D-4A-4C-consolidated-remediation-review.zip` 的成员清单（11 个成员）。
- **复现条件**：`unzip -l` 查看包内容，包内没有 `apps/api/app/services/prompt_files.py`、`apps/api/app/api/v1/prompt_files.py`、`apps/api/app/main.py`、`apps/api/app/core/config.py` 和对应路由/入口文件。
- **影响**：仅凭该整改包无法独立复核 D-02 和 6D-4C 的可信根、FD 生命周期与路径安全；需要结合工作区或更早的 R3 审查包。不影响实际工作区代码的正确性。
- **证据**：ZIP 实际成员只有实施报告、开放式台账、R3 审计/计划、步骤执行服务/路由/测试、提示词测试和 `conftest.py`，没有上述 4C 实现文件；工作区及 `ai-media-studio-6D-4A-4C-R3-audit.zip` 中存在这些文件，且 SHA-256 与我方核对一致。
- **建议**：后续审查包把被审范围的完整实现、入口和配置一起打包，或明确标注需与上一审查包联合使用。

## 9. 未解决事项清单准确性

独立解析 `docs/architecture/6D-3_OPEN_ITEMS.md`：

- “未关闭”表共 30 行：P1 2 项（OI-04、OI-05），P2 21 项，P3 7 项，P0 0 项，与文末计数一致。
- 与本轮整改前 R3 快照相比，OI-08、OI-22、OI-25、OI-26、OI-27、OI-28、OI-46、OI-49 已从“未关闭”移入“已解决或已排除的误报”；D-01、D-02 也按本次证据关闭。
- OI-04、OI-05 仍是 4B 的 P1，不能在 4A 报告里误写成已解决；OI-41 仍部分解决，OI-43 仍因锁模块未改而开放，OI-19 仍因 ZIP 未跟踪而开放。这些状态与当前代码和文件状态一致。
- **不完全之处**：清单没有包含本次新发现的三项 P3（AUD-01/02/03），因为没有修改既有 `6D-3_OPEN_ITEMS.md`；另外 OI-50 的表述“仓库内没有 B2-3 和 6D-3C 的独立审查 Markdown”需要限定为原始 B2-3/完整 6D-3C 交付，因为仓库现在已有 R3 准入审计和 6D-4A/4C R3 独立审计，但未重新审查整个原始 6D-3C 交付。

当前去重计数：

| 级别 | 既有未关闭台账 | 本轮独立新增 | 当前合计 |
| --- | ---: | ---: | ---: |
| P0 | 0 | 0 | **0** |
| P1 | 2 | 0 | **2** |
| P2 | 21 | 0 | **21** |
| P3 | 7 | 3 | **10** |

## 10. 审查包、Git 和只读保护核验

- 输入整改 ZIP SHA-256：`7dc07ab5276156a8e300b953c9b35a9d2b21d58eb933251889510bf8126a9b98`，与任务给出值一致；`zipfile.testzip()` 返回 `None`。
- 输入 ZIP 的 11 个成员逐一与工作区对应文件计算 SHA-256，全部一致。
- `workflow_locks.py` SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，本轮未修改。
- 当前工作区 4C 实现文件与 R3 审查 ZIP 中对应文件 SHA-256 一致，说明本次整改确实只改了步骤执行、路由映射、相关测试和台账，没有暗中放宽 4C 实现。
- Git HEAD 仍为 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`；暂存区为空；审计开始时 21 个已跟踪文件修改保持不变。
- 审计开始时仓库根有 14 个未跟踪 ZIP；新增本独立审查 ZIP 后为 15 个。没有删除、移动或覆盖任何旧 ZIP，也没有修改任何既有业务代码、测试或历史报告。

## 11. 最终验收意见

1. **6D-4A 可以正式验收。** D-01、计划第 4 节标给 4A 的 OI-08/22/25/26/27/28、OI-49 均已由实际代码、真实 PostgreSQL 测试或独立探针验证。剩余 P3 不构成业务正确性、事务一致性或安全阻断。
2. **6D-4C 可以正式验收。** 可信根、逐段安全打开、请求副本、路径防穿越、FD 清理、错误映射、OI-46 稳定性及 D-02 根替换均已独立核验。
3. **允许进入 6D-4B。** 4A 已具备其前置条件；OI-04、OI-05 是 4B 自身要实现并验收的 P1，而不是阻止 4B 开工的 4A 缺陷。进入 4B 后仍不得改 `workflow_locks.py`，不得在未通过独立架构决策前实现自动超时/租约/心跳。
4. 正式验收记录应保留三项 P3 建议：修复测试顺序隔离，清理提前拒绝只读事务，并在下一审查包中补齐 4C 实现文件。

