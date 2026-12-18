# 6D-3B-B1 独立实施审查报告

审查日期：2026-12-18  
审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：6D-3B-B1 公共锁与提示词文件安全基础  
审查方式：只读代码审查、Git/工作区核对、ZIP 校验、隔离 PostgreSQL 16.16 实库测试与双会话探针

本报告由独立审查员完成。审查期间没有修改业务代码、测试、迁移、设计文档或其他既有文件，没有提交 Git，没有连接或修改工作室数据库，也没有修改或重打包原有 ZIP。唯一新增文件是本报告。

## 1. 审查结论

**总体结论：不通过。**

提示词文件加载器的主体设计符合安全打开要求：它使用相对目录描述符、`O_NOFOLLOW`、`O_DIRECTORY`、`fstat`/`fstatat` 等价核对和基于文件描述符的有界读取；在当前产物中未发现可利用的符号链接逃逸或竞态逃逸。Python 路径规则与数据库 `prompt_key` CHECK 在已核对样例上完全一致，6D-3A 原有未提交成果也完整保留。完整测试在隔离 PostgreSQL 环境中为 `196 passed, 1 warning`。

但公共锁基础设施存在两项 P1 缺陷：

1. `workflow_write` 的顺序状态只覆盖词法代码块，数据库事务却持续到请求结束。同一事务中第二次进入 `workflow_write` 会清空并重建锁顺序状态；审查用两个独立 PostgreSQL 会话实际复现了 `40P01` 死锁。
2. 公共辅助函数的组合约定与实现矛盾：文档要求“先锁定义，再调用 `lock_instance_chain`”，但 `lock_instance_chain` 会再次先锁项目和选题，按实现必然抛 `WorkflowLockOrderError`；节点成功事务在已锁项目/选题/实例/节点后也无法再通过公共锁函数重入同一父行，影响后续“成果版本创建”唯一入口的复用。

因此 B1 目前不能作为后续 B2 的安全锁基础验收。

问题分级统计：

- **P0：0 项**
- **P1：2 项**
- **P2：5 项**
- **P3：2 项**

## 2. 审查范围

### 2.1 已读取的架构和实施资料

- `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md`
- `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`
- `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md`
- `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md`

### 2.2 已逐行检查的代码和测试

- `apps/api/app/services/workflow_locks.py`
- `apps/api/app/services/prompt_files.py`
- `apps/api/tests/test_workflow_locks.py`
- `apps/api/tests/test_prompt_files.py`
- `apps/api/app/models/content_checks.py`
- `apps/api/app/models/workflow_step.py`
- `apps/api/app/models/workflow_instance.py`
- `apps/api/app/db/session.py`
- `apps/api/app/services/projects.py`
- `apps/api/app/services/video_tasks.py`
- `apps/api/app/services/executions.py`
- `apps/api/app/services/assets.py`
- 既有数据库测试夹具与 `apps/api/pyproject.toml`

### 2.3 Git 与工作区基线

- `HEAD`：`f5c0b74ce55eafb769ca11c1e7d443caa0072098`，分支 `main`，未新增提交。
- 已跟踪文件状态仍只有 6D-3A 的 3 个文件修改：
  - `apps/api/app/models/__init__.py`
  - `apps/api/app/models/asset.py`
  - `apps/api/tests/test_models.py`
- 其余 6D-3A、6D-3B-B1 代码、测试、文档和两份 ZIP 均为未跟踪文件；本报告新增后工作区为 3 个已修改跟踪文件、25 个未跟踪文件。
- `git diff --check` 无输出。
- 将现有 `ai-media-studio-6D-3A-review.zip` 的 28 个文件与工作区逐字节比对，全部存在且完全一致，未发现 6D-3A 原有未提交成果丢失或被改写。

### 2.4 数据库边界

直接按默认配置运行完整 pytest 会读取 `DATABASE_URL` 并连接配置数据库；其中 `test_asset_status_migration.py` 与 `test_content_workflow_schema.py` 还会读取当前 `alembic_version` 并在同一 PostgreSQL 实例创建临时库。因此本次没有按默认配置直接运行。

所有数据库测试和探针均运行在临时、无数据卷、随机本机端口的 PostgreSQL 16.16 容器中，测试后容器自动删除；没有连接或修改工作室数据库。

## 3. 锁顺序和事务审查

### 3.1 固定锁等级与基本 SQL 行为

`workflow_locks.py:43-53` 定义了明确等级：

`project (0) -> content_idea (1) -> workflow_definition (2) -> workflow_instance (3) -> workflow_step_run (4)`。

各锁函数在同一个 `Session` 上执行 `SELECT ... FOR UPDATE`，使用 `populate_existing=True`，查询均带 `workspace_id`，项目和选题在拿到锁后检查归档状态。模块自身不导入网络客户端、模型客户端或提示词文件读取器。

在单个 `workflow_write` 块内，`_prepare()` 会在发出下一条 `FOR UPDATE` 前拒绝向更低等级回退，并拒绝同一等级锁第二个不同资源。实库探针确认，一个块内先锁项目 A 再锁项目 B 会在第二条查询前抛 `WorkflowLockOrderError`。

多条节点执行记录由 `lock_step_runs()` 先转成集合、按 UUID 升序排序，再逐条加锁。Python 的 UUID 排序与 PostgreSQL UUID 字节序一致，因此重叠批次不会因相反顺序产生环。空列表不查询；同事务第二次非空调用一律拒绝，连相同 ID 的重复调用也会拒绝。

### 3.2 P1-1：锁顺序状态的生命周期短于数据库事务

`workflow_write()` 在 `workflow_locks.py:111-121` 把 `_LockState` 放入 `session.info`，并在离开 `with` 块时由 `finally` 删除；它不提交也不回滚成功事务。真实事务由 `get_db()` 在服务返回后提交（`app/db/session.py:25-34`）。

结果是：离开第一个 `workflow_write` 块时 PostgreSQL 行锁仍然存在，但会话中的顺序约束已经清空。同一 `Session` 再进入第二个 `workflow_write` 块时，会从空状态重新开始，允许同一真实事务再次锁第二个项目、选题、定义、实例，或重新按低等级到高等级组合资源。这直接违反实施报告“同一事务只能锁一个项目、一个选题、一个定义和一个实例”的声明。

审查用两个独立 PostgreSQL 会话复现了实际死锁：事务 1 在第一个块锁项目 A、退出后在第二个块锁项目 B；事务 2 在第一个块锁项目 B、退出后在第二个块锁项目 A。两侧第一个块都绕过了单块内的“第二个项目”检查，第二个块互相等待，PostgreSQL 返回 `40P01` deadlock detected。

该缺陷在当前 B1 中虽然没有业务 Service 调用，但公共锁模块的明确用途就是被后续 Service 组合复用；只要同一请求或同一 Session 中存在两个 `workflow_write` 块，就会恢复死锁窗口。属于实质锁机制缺陷，阻断 B1。

### 3.3 P1-2：文档要求的辅助函数组合无法执行，已持有父行也无法幂等重入

`workflow_locks.py:17-19` 明确写着：“Instance writes that also need the definition must lock the definition before `lock_instance_chain`.” 但 `lock_instance_chain()`（`workflow_locks.py:285-292`）总是依次调用 `lock_project()` 和 `lock_content_idea()`。先锁 `workflow_definition` 后状态最高等级为 2，再调用 `lock_instance_chain` 时，其第一步 `lock_project` 等级为 0，`_prepare()` 会立即抛 `WorkflowLockOrderError`。

审查探针实际结果：

- `definition_before_instance_chain_rejected=True`
- `reacquire_same_lower_row_rejected=True`

第二个结果来自 `_prepare()`（`workflow_locks.py:305-313`）先判断 `rank < state.highest`，再检查是否就是已锁的同一资源。因此即使资源 ID 完全相同、数据库重取同一行锁不会改变锁顺序，只要它处于较低等级也会被拒绝。

这影响两个明确场景：

1. 模板定义 + 已有实例的写入无法按文档组合 `lock_workflow_definition` 与 `lock_instance_chain`。
2. 6D-3B 实施计划要求“成果创建只有 `create_artifact_version` 一个入口”，人工接口和节点成功接口都调用它。节点成功已按 `project -> content_idea -> instance -> step_run` 持锁，若该唯一入口内部再调用公开的 `lock_project`/`lock_content_idea` 确认父级，就会因重复获取更低等级的同父行而失败。

当前实现虽然以抛错方式避免了顺序破坏，但公共接口无法完成自身文档和后续必需的业务组合；后续开发者只能绕过辅助函数、自己拼锁或读取私有状态，违背“不能自己决定顺序”的设计目标。属于关键基础功能错误，阻断 B1。

### 3.4 跳过等级、重复获取和父级一致性

- 跳过中间等级：允许，例如直接锁项目后锁实例、只锁定义后直接锁实例，均保持升序；不允许先锁实例再补项目或选题。
- 同等级重复锁同一行：在尚未进入更高等级前，项目、选题、定义和实例允许重复获取同一行；进入更高等级后，同一低等级行重取也会被拒绝。
- 节点执行记录重复锁：`lock_step_runs()` 任何第二次非空调用都会拒绝，包括相同 ID 集合；这能避免交错，但降低了组合灵活性。
- 父级一致性：`lock_instance_chain()` 在最后核对实例的 `project_id`/`content_idea_id`；直接分别调用 `lock_project`、`lock_content_idea`、`lock_workflow_instance` 时，公共状态不校验各父 ID 是否属于同一链。后续调用方应使用链式助手，不能混用不同父 ID。

### 3.5 既有 Service 的锁模式是否冲突

- `projects.py:66-78` 使用项目行 `FOR UPDATE`。
- `video_tasks.py:152-175` 的归档先锁项目再锁任务。
- `assets.py:128-136`、`255-283`、`335-353` 遵循项目 -> 任务 -> 素材。
- `executions.py:212-246` 先锁任务，再对项目做不加锁读取；`249-290` 先锁任务再锁执行记录。

现有 Service 在独立事务中没有从子行回头锁父项目的模式，因此与“项目优先”的新顺序没有直接死锁冲突。但现有 `projects.lock_project`、`video_tasks.lock_task`、`assets.lock_asset` 不感知 `workflow_write` 状态。若未来在同一事务中先拿工作流高等级锁，再调用会锁项目的现有写 Service，仍可绕过顺序跟踪。后续工作流服务必须统一使用 `workflow_locks` 的项目锁，并避免在同一持锁事务中反向调用现有项目写服务。

### 3.6 四类后续操作复用判断

| 操作 | 当前接口判断 |
| --- | --- |
| 节点领取 | `lock_instance_chain` 后按需 `lock_step_runs`，单个块内可行；依赖 P1-1 修复后才能获得事务级保证。 |
| 取消传播 | 锁住实例后读取活动节点 ID，再一次性排序调用 `lock_step_runs`，单个块内可行；不能分两次补锁节点。 |
| 超时恢复 | 先用无锁读取找到实例，再 `lock_instance_chain`，随后锁旧节点；单个块内可行。 |
| 成果版本创建 | 人工直接创建时 `project -> idea` 可行；节点成功事务内复用唯一入口会受 P1-2 阻断。 |

### 3.7 事务边界、异常和外部工作

- `SET LOCAL lock_timeout = '2s'` 通过 `Session.execute` 应用在调用方当前 PostgreSQL 事务中；成功路径不提交，`get_db` 负责提交。
- 块内抛出 `Exception` 时，先调用 `_rollback` 再抛出，不吞异常；回滚后的 SQLAlchemy 会话可继续使用。
- 锁模块自身不调用模型、网络或文件读取。是否在持锁块内调用外部系统完全依赖调用方自律，代码没有运行时阻止机制。
- P2-5：状态写入后的 `session.execute(SET LOCAL...)` 位于 `try` 之外，见 `workflow_locks.py:113-115`；若该语句失败，既不回滚也不清理 `session.info`。此外 `except Exception` 不覆盖 `KeyboardInterrupt`、`SystemExit`、`asyncio.CancelledError` 等 `BaseException`，这些路径不会按文档执行显式回滚。

## 4. PostgreSQL 并发验证情况

### 4.1 仓库测试的验证层级

`apps/api/tests/test_workflow_locks.py` 全部使用 `ScriptedSession`（`:32-49`），仅模拟 `Session.info`、SQLAlchemy 语句对象和返回值，没有创建数据库连接。测试证明的是：

- SQLAlchemy 语句包含 `FOR UPDATE`；
- 单元状态机在单个块内的分支判断；
- 失败时调用了模拟的 `rollback`。

它没有验证 PostgreSQL 的真实行锁等待、连接关闭、事务提交/回滚后的锁释放、双会话顺序或死锁行为。实施报告第 14 节已如实承认尚无独立 PostgreSQL 双会话验证。

### 4.2 本次独立实库探针

审查在临时 PostgreSQL 16.16 容器中执行了不改代码的双会话探针，结果如下：

```text
one_block_second_project_rejected=True
real_lock_wait_rejected=True sqlstate=55P03 elapsed=2.02s
still_in_transaction_after_block=True
second_workflow_write_in_same_transaction_allowed=True
two_block_cross_lock_results={'A_then_B': 'OperationalError:40P01', 'B_then_A': 'committed'}
```

这说明：

1. 基本的真实 `FOR UPDATE` 等待和 2 秒 `lock_timeout` 生效，返回 SQLSTATE `55P03`。
2. `workflow_write` 退出后数据库事务仍然存活。
3. 同一事务可再次进入 `workflow_write`，从而重置顺序状态。
4. 两个会话按相反顺序跨两个块锁 A/B 时，确实发生 PostgreSQL `40P01` 死锁。

### 4.3 是否构成 B1 阻断

按本任务分级，**缺少真实 PostgreSQL 双会话测试本身属于 P2（重要测试缺失）**，单独不构成 P0/P1 运行时漏洞；但它使 B1 的核心事务/锁边界没有得到回归保护，也确实未能发现当前 P1-1。修复 P1-1 和 P1-2 时，必须同时补入两个独立 Session/连接的 PostgreSQL 测试，覆盖正常锁等待、超时、顺序拒绝、异常回滚、提交释放、跨块重入拒绝和反向资源死锁反例；在此之前不能宣称已完成真实并发验证。

## 5. 提示词文件安全审查

### 5.1 数据库与 Python 路径规则一致性

`apps/api/app/models/content_checks.py:7-13` 与 `prompt_files.py:27-31` 使用同一表达式：

```text
^prompts(/[a-z0-9][a-z0-9_-]*)+.(md|txt)$
```

数据库还要求 `char_length(prompt_key) <= 512` 或 `prompt_key IS NULL`；Python 要求 `str`、长度不超过 512，并使用 `fullmatch()` 整串匹配，不先 URL 解码。数据库允许 `NULL` 表示“没有提示词”，加载器拒绝 `None` 并视为非法路径，这是正确的调用边界：没有提示词时不应调用文件加载器。

审查在临时 PostgreSQL 16.16（`en_US.utf8`、`standard_conforming_strings=on`）中使用实际 `PROMPT_KEY_CHECK` 建临时表，对比 30 个边界值，包括精确 512/513 长度、大小写、Unicode、尾部换行/CRLF、中间换行、URL 编码穿越、`..`、`.`、空段、反斜杠、空白、非法首字符、多余点号、非法扩展名、绝对路径和其他根目录。结果为：

```text
checked_cases=30 mismatches=[]
```

未发现数据库允许而加载器拒绝（非 NULL 情况下）或数据库拒绝而加载器接受的路径。

### 5.2 文件描述符打开路径

逐行核对结论如下：

1. 根目录通过 `os.open(root, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)` 打开（`prompt_files.py:128-134`）。
2. 每一层子目录通过 `os.open(name, flags, dir_fd=parent)` 打开，等价于 `openat`，目录标志包含 `O_DIRECTORY`、`O_NOFOLLOW`、`O_CLOEXEC`（`:110-116`、`:137-141`）。
3. 最终文件通过 `dir_fd` 和 `O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK` 打开（`:119-125`、`:144-148`）。
4. `O_NONBLOCK` 防止命名管道在打开阶段阻塞；随后 `os.fstat` 确认是普通文件（`:149-152`）。
5. 使用 `os.stat(name, dir_fd=parent, follow_symlinks=False)` 等价于 `fstatat(..., AT_SYMLINK_NOFOLLOW)`，核对目录项仍是普通文件且 `st_dev`/`st_ino` 与已打开描述符一致（`:153-165`）。
6. 文本只从已打开的最终文件描述符读取，没有“先检查路径、再按路径打开”的模式（`:169-179`）。
7. 正常路径和预期符号链接/类型/缺失异常路径均会关闭文件与当前目录描述符；但存在下文 P2-4 的罕见异常分支缺口。

### 5.3 大小、空文件、编码与读取

- 明确上限为 `MAX_PROMPT_BYTES = 1 MiB`。
- `_read_limited()` 每次最多读取剩余额度，并在累计达到 `MAX_PROMPT_BYTES + 1` 时停止；即使文件在读取期间增长，也不会无界读入内存或读完整个文件。
- 恰好 1 MiB 成功，超过 1 字节抛出 `PromptTooLargeError`。
- 空文件返回空字符串。
- 短读通过循环处理直到 EOF 或上限。
- 非 UTF-8 抛出 `PromptEncodingError`，并使用 `from None` 隐藏底层解码细节。

### 5.4 异常与信息泄露

- 自定义异常均为空消息类型，不携带根目录、绝对路径、文件名或文件内容。
- 模块不导入 `logging`，不会记录提示词正文或路径。
- `_raise_root`、`_raise_entry` 使用 `raise ... from None`，不把底层文件系统对象附加到公开异常链。
- P2-4：`os.fstat()`、`os.read()`、`os.close()` 的罕见底层 `OSError` 仍可能原样外泄；通常这些错误本身不含完整路径，但会绕过自定义异常契约，可能被后续路由映射为 500。`_raise_entry()` 还把 `EACCES`、`EMFILE`、`ENFILE`、`EIO` 等非路径错误统一映射为 `PromptFileTypeError`，会把权限或资源耗尽错报成 422 文件类型错误。

### 5.5 安全测试覆盖核查

| 场景 | 测试覆盖 | 判断 |
| --- | --- | --- |
| 正常 Markdown / TXT / 嵌套 | `test_reads_markdown_and_text` | 真实调用 `os.open`，覆盖有效 |
| 缺失文件、缺失根目录 | `test_missing_file_and_missing_root` | 覆盖有效 |
| 空文件 | `test_reads_markdown_and_text` | 覆盖有效 |
| 绝对路径、`..`、编码穿越、非法字符、非法扩展名、大小写、空白 | `test_invalid_keys_do_not_need_a_root` | 主要在根打开前拒绝，覆盖有效 |
| 根目录符号链接、根外/内部符号链接 | `test_rejects_symlink_root_and_links_inside_or_outside` | 真实文件系统符号链接，覆盖有效 |
| 目录冒充文件、FIFO、非 UTF-8 | `test_rejects_directory_fifo_and_non_utf8` | 覆盖普通非文件与编码错误 |
| 1 MiB 边界 | `test_enforces_the_size_limit` | 精确 `MAX` 与 `MAX+1`，覆盖有效 |
| 最终文件并发替换 | `test_replacement_cannot_return_an_outside_target` | 确实使用线程制造替换，但断言非确定性 |
| 目录组件并发替换 | `test_directory_component_swap_cannot_escape` | 确实使用线程制造替换，但断言非确定性 |
| 根外文件直接访问 | 通过路径规则和符号链接反例间接覆盖 | 合法 key 语法无法给出根外路径 |
| 非普通套接字/设备节点 | 未覆盖 | 不影响当前主要威胁判断，属低优先级补充 |

两项竞态测试不是“静态符号链接冒充竞态”：它们真的启动了并发线程执行 `unlink/symlink` 或 `rename/symlink`。但循环内捕获了所有预期错误且不统计命中次数，也没有断言至少出现一次成功读取或替换发生在 `open` 与 `stat` 之间；一个在这些路径上始终报错的实现也可能让测试通过。详见 P2-3。

## 6. TOCTOU 风险分析

### 6.1 目录与父目录替换

每层目录在打开时都带 `O_DIRECTORY | O_NOFOLLOW`，并立即成为后续 `openat` 的 `dir_fd`。即使攻击者在打开后把原目录重命名到别处并把原名替换成指向外部的符号链接，已持有的目录描述符仍指向原 inode，后续相对打开不会跳到新的符号链接目标。

若替换发生在 `openat` 之前，符号链接会被 `O_NOFOLLOW` 拒绝；若发生在打开之后，已获取的目录描述符已经把操作锚定在原目录。未发现通过父目录替换把已解析路径重定向到根外的路径。

### 6.2 最终文件替换

最终打开先以 `O_NOFOLLOW` 获取描述符，再 `fstat` 确认普通文件，随后用 no-follow `stat` 比对当前目录项与描述符的设备和 inode。

- 打开前替换为符号链接：打开失败。
- 打开后、核对前替换为符号链接或其他 inode：核对不一致，关闭并拒绝。
- 核对后再替换：读取仍使用已打开的文件描述符，不会按名字重新打开外部目标。

因此路径逃逸主要被文件描述符锚定阻断；核对步骤使替换可被及早发现，但安全性的根本原因是后续从不按路径再次打开。

### 6.3 macOS 失败后 `lstat` 的竞态含义

macOS 上对目录符号链接使用 `O_DIRECTORY | O_NOFOLLOW` 返回 `ENOTDIR`，代码随后用 no-follow `stat` 只判断“这个失败对象是不是符号链接”，以选择 `PromptSymlinkError` 还是 `PromptFileTypeError`。

这个 `stat` 与先前的 `open` 之间确实存在理论竞态，但竞态结果只影响异常分类：代码不会根据 `stat` 结果再次按路径打开对象，也不会使用 `stat` 返回的对象读取内容。即使攻击者在两个调用间替换对象，最坏结果仍是失败返回或错误分类，不会导致越界读取。

### 6.4 剩余边界

- `O_NOFOLLOW` 只作用于根路径的最后一个组件。根路径自身的祖先目录若是符号链接，会被内核跟随。设计计划要求根目录是固定仓库路径并先 `realpath`；B1 加载器没有强制或提供该解析步骤，见 P2-2。
- 加载器不检测硬链接，也不防止本就有写权限的主体在核对之后原地修改文件内容。它解决的是路径穿越和符号链接逃逸，不是恶意本地写者对文件内容的完整性防护。
- 当前实现不能描述为“彻底防护一切文件系统攻击”；在“根目录已由可信配置解析并固定、攻击面为请求提供的 `prompt_key` 与目录项替换”这一设计边界内，路径逃逸得到可靠防护。

## 7. macOS / Linux 兼容性

- 模块要求 `O_DIRECTORY`、`O_NOFOLLOW`、`O_CLOEXEC`、`O_NONBLOCK` 全部存在；缺失或平台不是 POSIX 时抛 `PromptRootError`，没有普通路径回退。
- 子目录和文件均通过 `os.open(..., dir_fd=parent)` 打开，在支持 `dir_fd` 的 POSIX 平台上调用 `openat`。
- 本机 macOS 实测：
  - 目录符号链接配合 `O_DIRECTORY | O_NOFOLLOW` 返回 `ENOTDIR`（20）。
  - 对目录符号链接按普通文件标志打开返回 `ELOOP`（62）。
- `_raise_entry()` 对 `ELOOP` 直接识别为符号链接；对 `ENOTDIR` 通过同目录描述符的 no-follow `stat` 区分符号链接和普通类型错误，不重新打开路径。
- Linux 通常以 `ELOOP` 拒绝目录/文件符号链接，同一分支可直接处理。Linux 语义本次未在 Linux 主机上实际运行，但实现没有平台回退或路径打开分支，按代码路径与两平台标志语义均采用失败关闭。
- 结论：macOS 与 Linux 使用同一套描述符锚定和拒绝策略，安全等级一致；差异主要在错误码，已被代码覆盖。

## 8. 测试结果

### 8.1 完整 pytest

审查在无数据卷、随机本机端口的临时 PostgreSQL 16.16 容器中迁移到 `e6b14c9f2a73` 并写入测试所需本地工作区，然后执行完整测试。为遵守“只新增审计报告”的约束，关闭了字节码和 pytest 缓存写出：

```text
cd apps/api
DATABASE_URL=<隔离容器地址> PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
  .venv/bin/pytest -q --tb=line
```

实际结果：

```text
196 passed, 1 warning in 11.81s
```

唯一警告是既有的 FastAPI/Starlette 测试客户端 `StarletteDeprecationWarning`（建议安装 `httpx2`），与本批次代码无关。

### 8.2 新增测试组成与稳定性

- 新增测试函数共 30 个：`test_workflow_locks.py` 19 个，`test_prompt_files.py` 11 个，均通过。
- 对两个新增测试文件连续重复执行 20 次，每次均为 `30 passed`（20/20 次通过），未观察到不稳定失败。
- 既有测试全部通过，未发现回归。
- 竞态测试的稳定性不代表其证明力充分；见 P2-3。

### 8.3 静态检查工具

- 虚拟环境未安装 `ruff` 或 `mypy`，`pyproject.toml` 的开发依赖也只有 `pytest`/`httpx`，因此未执行这两项工具，本报告不声称通过。
- `git diff --check` 通过，无空白错误。
- 新增模块已被 pytest 实际导入和执行。

## 9. ZIP 检查结果

对象：`ai-media-studio-6D-3B-B1-review.zip`

### 9.1 完整性与内容

- `unzip -t ai-media-studio-6D-3B-B1-review.zip`：全部条目 OK，无压缩数据损坏。
- `unzip -l`：8 个文件，解压总大小 173,263 字节。
- 包含：
  - `apps/api/app/services/workflow_locks.py`
  - `apps/api/app/services/prompt_files.py`
  - `apps/api/tests/test_workflow_locks.py`
  - `apps/api/tests/test_prompt_files.py`
  - `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md`
  - `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md`
  - `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`
  - `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md`

### 9.2 一致性与安全

- 无绝对路径、`..` 路径、反斜杠路径或符号链接条目。
- 不含 `.env`、`.env.*`、私钥、证书或其他认证文件。
- 对 ZIP 内文件执行私钥块、AWS Key、Google API Key、常见 Token、`DATABASE_URL`/`POSTGRES_PASSWORD`/`N8N_ENCRYPTION_KEY` 赋值模式扫描，未发现命中。
- ZIP 中 8 个文件全部存在于当前工作区，且逐文件字节内容与工作区完全一致。
- ZIP 中不包含本审查报告，符合“不修改原有实施 ZIP、不重新打包”的限制。

## 10. P0 / P1 / P2 / P3 问题列表

### P0（0 项）

无。

### P1（2 项）

#### P1-1：锁顺序状态在数据库事务结束前被清除，产生真实死锁窗口

- **文件与行号**：`apps/api/app/services/workflow_locks.py:100-121`、`305-313`；`apps/api/app/db/session.py:25-34`。
- **触发条件**：同一个 `Session` 在 `get_db` 提交前顺序进入两个 `workflow_write` 块，例如服务组合中第二个块再次锁另一项目，或先锁高等级资源再在第二个块锁低等级资源。
- **技术原因**：PostgreSQL 行锁持续到数据库事务提交/回滚，但 `_LockState` 在词法 `with` 退出时被 `session.info.pop()` 删除；下一块重新创建空状态。
- **可能后果**：破坏“同一事务只锁一个项目/选题/定义/实例”和全事务升序约束；审查已在两个独立 PostgreSQL 会话上复现 `40P01` 死锁。
- **是否阻断 B1**：**是。**
- **修复方向**：将状态绑定到 `SessionTransaction` 而不是单个块，事务结束前不得清除或允许重新初始化；可监听 `after_transaction_end` 清理状态，或在检测到同一事务已使用工作流锁时直接拒绝第二次 `workflow_write`。补真实 PostgreSQL 双会话测试，覆盖跨块反向加锁必须被阻止。

#### P1-2：公共锁助手组合契约与实现矛盾，必需后续组合不可用

- **文件与行号**：`apps/api/app/services/workflow_locks.py:17-19`、`219-236`、`262-295`、`305-313`；`docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md:182`、`318`。
- **触发条件**：按代码文档先调用 `lock_workflow_definition`，再调用 `lock_instance_chain`；或在已锁项目、选题、实例、节点后，由唯一入口 `create_artifact_version` 再获取同一项目/选题父锁；或同事务重复调用 `lock_step_runs` 补充节点。
- **技术原因**：`lock_instance_chain` 固定从等级 0 的项目开始，不能跳过已经持有的更高等级定义；`_prepare` 在检查“是否同一已锁资源”之前先拒绝任何更低等级，导致同一父行也不能幂等重入；节点锁第二次非空调用一律拒绝。
- **可能后果**：文档明确的定义 + 实例顺序直接报错，节点成功向成果版本创建的单一入口复用需要通过私有状态或绕开公共助手实现，增加后续锁顺序失守风险。
- **是否阻断 B1**：**是。** 公共锁基础未提供计划要求的可组合安全接口。
- **修复方向**：提供按完整顺序执行的组合接口（如接受可选 `definition_id` 的实例链助手，依次锁项目、选题、定义、实例）；允许对已确认属于同一资源的父行做幂等重入，同时继续拒绝新资源降级；明确并测试成果创建在人工与节点成功两条路径中的统一调用方式。

### P2（5 项）

#### P2-1：锁测试全部为脚本模拟，缺少真实 PostgreSQL 双会话回归

- **文件与行号**：`apps/api/tests/test_workflow_locks.py:32-49`、`284-291`；`docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md:153`。
- **触发条件**：SQL 方言、事务提交、锁超时或会话状态出现回归时。
- **技术原因**：测试只使用 `ScriptedSession` 检查 SQLAlchemy 语句对象，未使用真实数据库连接。
- **可能后果**：真实锁等待、锁释放、回滚和死锁行为无法在仓库回归中被发现；本次审查正是因此才发现 P1-1。
- **是否阻断 B1**：按分级**单独属于 P2，不单独构成 P0/P1**；但它是锁基础的关键验证缺口，必须随 P1 修复一起补齐后才能批准 B1。
- **修复方向**：按实施计划在隔离 PostgreSQL 中增加两个独立 Session/连接的测试，覆盖锁等待、`55P03` 超时、异常回滚、提交释放、反向顺序拒绝和 P1-1 的跨块重入反例。

#### P2-2：加载器不固定或解析可信根目录，祖先目录符号链接会被跟随

- **文件与行号**：`apps/api/app/services/prompt_files.py:128-134`；`docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md:77`；`docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md:370`。
- **触发条件**：未来调用方传入相对路径、未 `realpath` 的路径或位于符号链接祖先目录下的根路径。
- **技术原因**：`O_NOFOLLOW` 只检查 `os.open(root)` 的最后一个路径组件，根路径的祖先组件仍会由内核解析。B1 只提供接收调用方 `Path` 的底层函数，没有提供或校验固定仓库 `prompts/` 根。审查在 macOS 上验证：`link/prompts` 中 `link` 为目录符号链接时加载器会接受并可读取目标目录文件。
- **可能后果**：只要请求路径或错误配置影响根目录，或根路径本身未经规范化，即使根叶节点不是符号链接，也可能读取仓库 `prompts/` 之外的内容。
- **是否阻断 B1**：非阻断集成缺陷（P2）；当前没有生产路由，传入可信规范化根时未发现路径逃逸，但在开放 B2 提示词接口前必须收敛。
- **修复方向**：提供服务器固定根目录构造器并在启动时校验为绝对、已解析的仓库 `prompts/`；路由不允许客户端提供根路径；测试覆盖祖先目录符号链接和配置根校验。

#### P2-3：并发竞态测试缺少命中保证和确定性同步

- **文件与行号**：`apps/api/tests/test_prompt_files.py:153-186`、`189-228`。
- **触发条件**：线程调度未命中 `open`/`stat` 之间的替换窗口，或某次回归让所有竞态尝试固定报错。
- **技术原因**：测试确实使用线程执行真实 `unlink/symlink/rename` 替换，不是静态符号链接；但所有预期错误都被吞掉，没有成功次数或替换命中计数，也没有在 `open` 与 `stat` 之间设置确定性屏障/故障注入。
- **可能后果**：测试可能在没有真正覆盖 inode 核对分支的情况下通过，无法稳定证明该安全分支未被回归破坏。
- **是否阻断 B1**：否（P2 测试质量问题）。
- **修复方向**：保留真实线程竞态的同时增加确定性用例，例如受控封装在 `open` 后交换目录项、成功/拒绝计数断言、至少一次安全读取命中；继续验证永不返回根外内容。

#### P2-4：少量底层 `OSError` 未封装，`fstat` 异常分支可能泄漏文件描述符

- **文件与行号**：`apps/api/app/services/prompt_files.py:75-81`、`149`、`174`、`192-203`。
- **触发条件**：`os.fstat()`、`os.read()` 或 `os.close()` 发生罕见 I/O/EINTR/资源错误；或打开遇到 `EACCES`、`EMFILE`、`ENFILE`、`EIO`。
- **技术原因**：`os.fstat(descriptor)` 在 `os.open` 成功后位于任何 `try` 之外，若失败则描述符尚未交给上层 `finally`；`os.read()` 和关闭操作没有转换为安全的自定义异常；`_raise_entry` 将所有未识别错误归为 `PromptFileTypeError`。
- **可能后果**：极端情况下泄漏一个文件描述符，底层 `OSError` 绕过 API 异常契约，或将权限/资源耗尽错报为 422 文件类型错误。
- **是否阻断 B1**：否（P2 健壮性问题）。
- **修复方向**：在取得描述符后立即用 `try/finally` 管理关闭；封装 `fstat`、`read` 和关闭阶段的异常为不含路径的领域错误；区分缺失、符号链接、非普通文件与根/读取不可用错误。

#### P2-5：`workflow_write` 初始化失败与 `BaseException` 缺少清理和回滚

- **文件与行号**：`apps/api/app/services/workflow_locks.py:111-121`。
- **触发条件**：`session.execute(SET LOCAL lock_timeout = '2s')` 本身抛错；或块内发生 `KeyboardInterrupt`、`SystemExit`、异步 `CancelledError` 等 `BaseException`。
- **技术原因**：状态赋值与 `SET LOCAL` 位于 `try` 外；`except Exception` 不捕获 `BaseException`。
- **可能后果**：初始化失败后 `session.info` 残留状态且未显式回滚，复用该 Session 的下一次 `workflow_write` 会误报 `WorkflowTransactionError`；`BaseException` 路径虽然最终清除了状态，但没有按文档先回滚。审查已用最小探针确认 `state_after_setup_failure=True, rolled_back=False`。
- **是否阻断 B1**：否（P2 异常边界）。
- **修复方向**：把状态设置和 `SET LOCAL` 一同纳入受控 `try/except/finally`，对所有退出路径回滚或重置；至少确保 `BaseException` 路径与事务层正确协作。

### P3（2 项）

#### P3-1：数据库规则一致性保护只检查子串，未核对完整谓词

- **文件与行号**：`apps/api/app/services/prompt_files.py:28-31`。
- **触发条件**：未来修改 `PROMPT_KEY_CHECK` 的长度上限或其他分支，但保留原正则子串。
- **技术原因**：模块只断言 `PROMPT_KEY_REGEX in PROMPT_KEY_CHECK`，没有核对 `char_length <= 512`、NULL 语义和正则的完整规范化表达式。
- **可能后果**：数据库与加载器规则可能悄然漂移，现有导入检查不会发现。
- **是否阻断 B1**：否。
- **修复方向**：共享完整谓词或在测试中规范化比较整个 CHECK；保留当前 30 个边界用例作为数据库回归。

#### P3-2：锁超时值存在两份硬编码副本

- **文件与行号**：`apps/api/app/services/workflow_locks.py:50-51`。
- **触发条件**：以后只修改 `LOCK_TIMEOUT` 常量。
- **技术原因**：`LOCK_TIMEOUT = "2s"` 与 `_LOCK_TIMEOUT_SQL` 中的 `'2s'` 分别硬编码。
- **可能后果**：声明的常量和实际 SQL 数值漂移。
- **是否阻断 B1**：否。
- **修复方向**：由单一超时常量生成 SQL，或在唯一位置保存成对配置并加测试。

## 11. 是否建议批准 B1

**不建议批准 B1。**

理由：

- 公共锁层存在已实库复现的 P1 死锁窗口，核心事务级锁顺序约束不成立。
- 公共锁助手的文档组合路径不可执行，且无法自然支撑节点成功事务复用唯一成果版本创建入口。
- 提示词文件路径与描述符安全主体设计合格，但根目录固定、竞态测试证明力和异常/FD 边界仍需补强。

修复 P1-1、P1-2，并补真实 PostgreSQL 双会话测试后，再进行 B1 复审。

## 12. 是否建议进入 B2

**不建议进入 B2。**

B1 是后续所有工作流写操作的锁顺序基础。在其事务状态生命周期、组合调用契约和真实 PostgreSQL 并发验证完成前进入 B2，会把不可靠的锁接口扩散到选题、模板、成果、审核和节点服务。应先完成 B1 修复和独立复审，再决定是否进入 B2。
