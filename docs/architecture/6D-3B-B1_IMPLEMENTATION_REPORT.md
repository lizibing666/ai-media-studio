# 6D-3B-B1 实施报告：公共锁与提示词文件安全

日期：2026-12-18

开发前 HEAD 与开发后 HEAD 相同：`f5c0b74ce55eafb769ca11c1e7d443caa0072098`。6D-3A 未提交成果全部保留。没有提交 Git。

## 1. 本批次实现内容

- 工作流公共锁：`apps/api/app/services/workflow_locks.py`
- 提示词安全读取：`apps/api/app/services/prompt_files.py`
- 对应单元测试

没有选题、模板、实例、节点执行、成果版本、人工审核、取消、恢复、状态汇总、模型调用、队列、前端或新迁移。没有提前实现 B2。

## 2. 文件修改清单

本批次新增：

- `apps/api/app/services/workflow_locks.py`
- `apps/api/app/services/prompt_files.py`
- `apps/api/tests/test_workflow_locks.py`
- `apps/api/tests/test_prompt_files.py`
- `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md`

本批次没有修改已有文件。6D-3A 的模型、迁移 `9c4e7b2a1d60`、`assets` 唯一约束和结构测试保持原样。

## 3. 公共锁设计

沿用现有服务写法：`SELECT ... FOR UPDATE` 加 `populate_existing=True`。不新增框架。

`workflow_write(session)` 是唯一入口。它执行 `SET LOCAL lock_timeout = '2s'`，并在 `session.info` 记录已持有的锁等级。后续领取、取消、恢复和成果版本创建只能调用这里的函数，不能自己决定顺序。

提供的基础接口：

- `lock_project`
- `lock_content_idea`
- `lock_workflow_definition`
- `lock_workflow_instance`
- `lock_step_runs`
- `lock_instance_chain`：先无锁读出父级，再锁项目、选题、实例

实例状态是否允许领取，不在本批次判断。

## 4. 锁顺序及死锁防护

固定顺序：

1. `project`
2. `content_idea`
3. `workflow_definition`
4. `workflow_instance`
5. `workflow_step_run`

可以跳过中间等级，不能在持有后面的等级后再锁前面的等级。同一事务只能锁一个项目、一个选题、一个定义和一个实例。多条节点执行记录按 `id` 升序锁一次；第二次调用直接拒绝，避免两条事务以相反顺序锁同一组记录。

以后各操作应使用的顺序：

| 操作 | 顺序 |
| --- | --- |
| 成果版本创建 | 项目，选题 |
| 模板写入 | 定义。不先锁项目 |
| 创建实例 | 项目，选题，定义，然后才是实例 |
| 领取、取消、恢复 | `lock_instance_chain`，再按 id 锁相关节点执行记录 |

等级检查发生在发出下一条 `FOR UPDATE` 之前。顺序不合法时不会先把锁拿到手。

## 5. 事务边界

锁语句运行在调用方已经打开的数据库事务里。`workflow_write` 不提交。

成功时，现有 `get_db` 在服务返回后提交。失败时，`workflow_write` 先 `rollback` 再把异常抛出，避免半成品被外层提交。进程内锁记录在离开代码块时清除。

这个代码块内禁止模型 API、提示词读取、网络和其他耗时外部调用。锁超时为 2 秒。本批次没有路由，因此还没有把数据库锁超时映射成 HTTP 409。

## 6. 提示词路径校验

根目录由调用方传入可信的 `prompts/` 目录。`prompt_key` 只作为该目录下的相对键。

必须整段匹配与 6D-3A 检查约束相同的表达式：

```text
^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$
```

模块导入时核对该表达式仍在 `PROMPT_KEY_CHECK` 中。不先 URL 解码，也不只判断前缀。空路径、绝对路径、`..`、反斜杠、非法字符、非法扩展名和大写在打开目录之前拒绝。

## 7. 文件描述符安全打开

1. 用 `O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC` 打开根目录。
2. 每一层子目录用 `dir_fd` 和同样的目录标志打开，然后关闭上一层描述符。
3. 最终文件用 `O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK` 打开。`O_NONBLOCK` 避免命名管道把读取卡住。
4. `fstat` 确认是普通文件。
5. 用 `stat(..., follow_symlinks=False)` 核对目录项的设备和 inode。不一致就关闭描述符并拒绝，不读取。
6. 只从该文件描述符读取，读完或拒绝后关闭文件和目录描述符。

没有 `Path.resolve()`，也没有检查完路径后再按路径 `open`。

## 8. TOCTOU 防护

读取对象是第一次 `openat` 得到的描述符。目录项若在打开之后被换成符号链接或其他 inode，核对失败，内容不会返回。测试覆盖最终文件被换成外部符号链接，以及中间目录被换成指向外部目录的符号链接。成功结果只能是普通文件中的安全文本。

## 9. macOS / Linux 兼容性

要求 `O_NOFOLLOW`、`O_DIRECTORY`、`O_CLOEXEC`、`O_NONBLOCK`。缺少任一标志就拒绝，没有退回普通路径打开。

本机 macOS 上，文件符号链接返回 `ELOOP`。目录符号链接配合 `O_DIRECTORY | O_NOFOLLOW` 返回 `ENOTDIR`。打开失败后只用 `lstat` 或 `follow_symlinks=False` 判断该目录项是不是符号链接，用来选择异常类型，不会再次打开目标。Linux 通常对 `O_NOFOLLOW` 返回 `ELOOP`，同一套分支可以覆盖。不能提供这些标志的平台直接失败。

根目录、中间目录和最终文件上的符号链接一律拒绝，包括指向根目录内部的链接。

## 10. 文件大小限制

正式架构没有规定提示词大小。默认上限 `MAX_PROMPT_BYTES` 为 1 MiB。读取在达到上限加 1 字节时停止，超过上限抛出 `PromptTooLargeError`，不解码，也不继续读完整个文件。

## 11. 异常与日志安全

| 情况 | 异常 |
| --- | --- |
| 非法路径 | `PromptPathInvalidError` |
| 文件不存在 | `PromptNotFoundError` |
| 符号链接 | `PromptSymlinkError` |
| 目录或其他非普通文件 | `PromptFileTypeError` |
| 非 UTF-8 | `PromptEncodingError` |
| 超过 1 MiB | `PromptTooLargeError` |
| 根目录不可用 | `PromptRootError` |
| 锁顺序错误 | `WorkflowLockOrderError` |
| 未进入 `workflow_write` | `WorkflowTransactionError` |
| 项目或选题已归档 | `WorkflowProjectArchivedError`、`WorkflowIdeaArchivedError` |
| 资源不存在 | 对应的 `Workflow*NotFoundError` |

异常不携带服务器绝对路径。模块不写日志，因此不会记录文件内容、密钥或敏感路径。

## 12. 测试覆盖和测试结果

新增测试使用临时目录和内存会话。它们实际调用 `os.open` / `openat`，不是只检查字符串。覆盖 Markdown、TXT、空文件、缺失文件、绝对路径、`..`、非法字符、非法扩展名、根目录外文件、根外符号链接、内部符号链接、文件替换、目录组件替换、目录和命名管道、非 UTF-8、刚好 1 MiB 和超出 1 字节。

锁测试覆盖顺序、同一事务内的重复锁、异常回滚、成功路径不回滚、多条执行记录的稳定排序，以及上述基础接口。

```text
cd apps/api && .venv/bin/pytest -q --tb=line
196 passed, 1 warning in 12.67s
```

警告是既有的 Starlette 测试客户端提示。虚拟环境没有 ruff 或 mypy。新增文件已通过 `compileall`。

## 13. 数据库隔离

本批次没有新增迁移，没有修改 `9c4e7b2a1d60` 和更早迁移，没有连接工作室数据库来建测试库，也没有升级工作室库。

锁和提示词测试不读取 `DATABASE_URL`。完整回归里的旧测试仍按原来的配置访问本地数据库；那些测试不是本批次新增的，本批次没有改它们。

## 14. 未解决风险和后续建议

- `FOR UPDATE` 目前由语句检查保证，还没有在独立 PostgreSQL 16.16 容器里做双会话锁等待。后续业务批次在隔离容器中调用这些助手时补上。
- 锁超时还没有 HTTP 映射。
- 直接写 SQL 可以绕过 `workflow_write`。后续服务不应自行锁工作流行。
- 1 MiB 是读取上限，不是数据库约束。

## 15. 没有提前实现 B2

没有选题、模板、实例、节点、成果、审核、取消、恢复或状态汇总的业务服务和路由。
