# 6D-3C R3 最终修复与 6D-4C 实施报告

日期：2026-12-18。没有提交 Git，没有执行 reset、clean、stash 或 checkout。没有修改数据库迁移，也没有修改 `workflow_locks.py`。

开始时 HEAD 为 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。工作区在这个提交之上已有未提交的前端竞态修改、审查文档和旧 ZIP。本轮在这些文件上继续，没有覆盖旧报告和旧 ZIP。

## 1. R3 操作令牌

`WorkflowConsoleView.vue` 里每个目标仍用自己的键，步骤、run 和成果互不占用。令牌值不再固定为 `1`。`actionSerial` 在组件实例里只增不减。`leaveProject()` 仍会 `clear()` 进行中的目标，使旧请求不能再匹配当前页面，但这个 `clear()` 不把序号归零。

因此切回同一项目和同一实例后，新操作拿到新序号。旧请求的成功、失败和 `finally` 都对不上新序号：不清新表单，不写新通知，不结束新的加载，也不删除新令牌。组件卸载后，`pageGuard.mounted` 为假，不写通知、表单或 `loading`。已经发到服务端的写入没有被撤销。

`npm test`：3 个文件，43 项通过。原先 34 项都还在。新增 9 项可控 Promise：

- A→B→A 后，旧的标记成功不清空新表单。
- A→B→A 后，旧失败不覆盖新通知；新失败仍能写下自己的通知。
- 旧 `finally` 之后，新请求仍会触发自己的刷新。
- 保存新版本和审核意见在切回后仍保留同一文本。
- 项目切走再切回后，旧成功不清空新表单。
- 卸载后，迟到的标记成功不改设置页，也不再发执行详情请求。
- 两个步骤的领取可以同时发出；同一按钮重复点击不会发出第三次。
- 标记成功和保存新版本同时进行，完成其中一个不会取消另一个。

`npx vue-tsc --noEmit` 通过。没有跑生产构建，避免覆盖 `apps/web/dist/`。这次没有用浏览器点选复现竞态；证据是上述可控 Promise。

## 2. 4A 与 4B 合同

只改了 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`，没有写 4A 或 4B 的服务代码。

4A 现在写明：

- `40001` 的捕获必须包住提交，并且发生在响应构造之前。不能依赖 `get_db()` 在响应发出之后的那次提交。
- 只有提交未成功、并且失败事务的回滚已经返回时，才可以用同一把幂等键自动再做一次。
- 连接中断、没有 `40001`、提交应答丢失或回滚本身失败，都视为提交结果不确定。同一次请求不重放，返回 500。客户端可以另起请求，先走只读查找。
- 第二次仍是已确认的 `40001` 时，返回 409 `serialization_failure`。
- `23505` 必须读取约束名。只有 `uq_workflow_step_runs_idempotency` 能在新事务里只读回查。尝试号冲突和活动槽冲突分别是 409，不能伪装成幂等成功。其它唯一约束不能回查成 200。
- `failed` 不是已关闭。无键时可以创建直接后继并回到 `running`。`succeeded` 和 `cancelled` 无键时是 422。`draft` 不从重试接口打开。
- 旧 attempt 与新 attempt 共用 `_lock_execution`。成功和失败的条件更新必须带原来的 run id 和 `status = 'running'`。迟到的成功或失败不得修改新行，也不得把成果写到新 attempt 上。

4B 现在写明：

- 取消正在运行的实例时，实例行使用 `finished_at = GREATEST(clock_timestamp(), started_at)`。`draft` 取消保持 `started_at` 为空。
- `manual_recovery` 的 `error_message` 固定为 `manual recovery abandoned this running attempt`。客户端不能传入这句话或别的句子。
- 首次恢复提交成功是 201，同键重放是 200，失败回滚后父行仍是 `running`。
- 4B 必须等待 4A 正式验收。自动超时、租约、心跳和崩溃检测继续留待后续设计。不新增迁移。

## 3. 4C 提示词读取

实现保持在单本机、单一本地工作区、本地文件库之内。没有新增认证、迁移或依赖。没有修改 `workflow_locks.py`。该文件 SHA-256 仍是 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。

`create_app()` 的导入不打开描述符。lifespan 用 `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC` 从文件系统根逐段打开配置里的绝对路径。任一段是符号链接、`.`、`..` 或打不开，就关闭这次已经打开的描述符并拒绝启动，不退回普通路径读取。每个请求用 `F_DUPFD_CLOEXEC` 复制根描述符，只关闭副本和这次打开的子描述符。

读取复用原有的分段、`_open_child_directory`、`_open_regular_file` 和 `_read_limited`。非法键在打开根或复制根之前拒绝。`ENAMETOOLONG`、`EINVAL`、`ENOTDIR` 是 422 `prompt_path_invalid`。`ENOENT` 是 404。符号链接是 422 `prompt_symlink`。超过 1 MiB 是 413。权限和描述符失效是 503，不是 404。

路由是 `GET /api/v1/prompt-files/{prompt_key:path}`。查询或 JSON 正文里的 `root`、`path`、`prompt_root`、`project_id` 返回 422 `prompt_root_not_allowed`，并且不会继续查找工作区。客户端不能指定根目录。

测试使用临时目录。通过 `/var` 这条符号链接祖先的配置会拒绝启动。成功路径使用去掉符号链接后的临时目录，生产代码本身不调用 `realpath()`。测试把数据库 engine 换成会直接失败的桩，没有连接工作室数据库，也没有读取仓库 `prompts/` 里的用户文件。

`.venv/bin/pytest tests/test_prompt_files.py tests/test_prompt_http.py tests/test_health.py tests/test_b2_scope.py`：44 项通过。其中提示词文件 26 项，HTTP 11 项，健康检查 3 项，迁移与锁边界 4 项。迁移文件仍是原来的 3 个。Starlette 提示 `httpx` 与 `TestClient` 的弃用警告，测试没有因此失败。

## 4. 未解决

- OI-02、OI-04、OI-05 仍是未解决的后端 P1。4A 和 4B 本轮只补合同。
- OI-41 仍是部分解决。设置页健康检查没有单独的迟到测试，也没有浏览器点验。
- 自动超时、租约、心跳和崩溃检测仍开放。
- OI-19：仓库根现在有 11 个未跟踪审查 ZIP。旧的 10 个没有移动或覆盖。
- 未关闭计数：P0 为 0，P1 为 3，P2 为 29，P3 为 9。

OI-03、OI-21、OI-44 已有本轮测试证据，移入已解决。

## 5. 4C 验收条件

4C 可以单独验收。它不依赖 4A 的幂等实现，不改锁模块，也不做迁移。验收范围是第 3 节的合同和上面的 37 项提示词测试。通过验收不等于可以把它用到多用户、多工作区、SaaS 或非本机访问。

## 6. 下一轮直接任务

不重新设计 6D-4。下一轮只做 4A。4B 等 4A 正式验收后再做。两轮都不接入真实模型。

### 4A 实施清单

1. 在 `workflow_step_runs.py` 的重试路径上，于构造响应之前完成写入和 `session.commit()`。`get_db()` 之后不得再提交新的业务写入。
2. 写入前检查 `transaction_isolation` 为 `read committed`。不是这个值就返回 500 `isolation_level_unsupported`。不改 engine，也不把隔离级别设成可串行化。
3. 按 1.8 处理 `40001`：仅在提交未成功且回滚已确认时，用同一把键自动重试一次；不确定则 500 且不重放；第二次 409 `serialization_failure`。
4. 从驱动诊断读取 `23505` 的约束名。只有 `uq_workflow_step_runs_idempotency` 在回滚后的新只读事务里回查。尝试号冲突和活动槽冲突返回各自的 409，不返回 200。
5. 实现直接后继：同键重放 200，首次新键 201。父行键、更早键、跳跃键和另一把新键都不得回放成 200。
6. 按 1.9 区分 `failed`、`succeeded`、`cancelled` 和 `draft`。
7. 保持成功和失败的条件更新带有原来的 run id。补旧 attempt 与新 attempt 的并发测试，断言迟到结果不改新行、不写错成果。
8. 补上计划第 4 节标成 4A 的其余回归：同键并发、锁超时、归档与关闭实例、汇总失败回滚。不改 `workflow_locks.py`，不加迁移，不实现取消和恢复。
9. 做完即停，等待 4A 正式验收。

### 4B 在 4A 验收通过之后

1. 增加取消实例的路由。活动 attempt 可以为 0。实例行和步骤行都使用满足现有 CHECK 的数据库时间表达式。
2. 增加人工恢复路由。请求体只有新幂等键和 `confirm_not_running: true`。`error_message` 只写固定句子。
3. 先按直接后继做只读重放：200 返回已有行，201 才插入。插入失败则整笔回滚，父行仍是 `running`。
4. 补计划第 4 节标成 4B 的测试，包括应用时钟快于数据库时钟时取消运行中的实例。
5. 不实现自动超时、租约、心跳、崩溃检测，不加迁移，不改锁模块。
6. 若同时做控制台取消按钮，只改执行控制台和对应 Vitest，并放进同一次 4B 验收。
7. 4B 验收通过后，才进入真实模型调用和 AI 角色执行引擎。那一步还要先有自动超时或租约的架构决策，并且事务内仍然不能调用模型。
