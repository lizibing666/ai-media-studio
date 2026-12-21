# 6D-4A / 6D-4C 整合整改报告

日期：2026-12-19。执行角色：Cursor Agent。本文是开发自检记录，不是 DeepSeek Codex 独立审查，也不是 GPT 最终验收。

基线 HEAD：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。分支 `main`。本轮没有 commit、reset、clean、checkout、stash，没有执行 Alembic，没有连接工作室数据库，没有修改 `workflow_locks.py`，没有启动 6D-4B。

## 1. 范围和执行情况

依据 `docs/architecture/6D-4A_4C_R3_INDEPENDENT_AUDIT.md`。已完成：

- 任务 A：修复 D-01。
- 任务 B：补齐 OI-08、OI-22、OI-25、OI-26、OI-27、OI-28，以及 OI-49。
- 任务 C：稳定 OI-46 的两个竞态测试，并新增 D-02 根目录替换回归。
- 任务 D：运行指定后端测试、前端 `npm test` 和 `vue-tsc --noEmit`。
- 任务 E：更新 `docs/architecture/6D-3_OPEN_ITEMS.md`。
- 任务 F：生成本报告和审查 ZIP。

未做：架构合同修改、正式迁移、删除文件、4B 取消或恢复。

## 2. 工作区保护

开始时暂存区为空。已跟踪修改 21 个，与任务说明一致。未跟踪文件包括 13 个既有 ZIP、4C 路由和测试、前端竞态文件，以及既有架构文档。本轮没有覆盖这些开始前已有的修改，只在下列文件上做增量编辑：

- `apps/api/app/services/workflow_step_runs.py`
- `apps/api/app/api/v1/workflow_step_runs.py`
- `apps/api/tests/test_workflow_step_runs.py`
- `apps/api/tests/test_prompt_files.py`
- `docs/architecture/6D-3_OPEN_ITEMS.md`

新增：

- `docs/architecture/6D-4A_4C_CONSOLIDATED_REMEDIATION_REPORT.md`
- `ai-media-studio-6D-4A-4C-consolidated-remediation-review.zip`

## 3. D-01

根因：`retry_step_run` 在 `session.commit()` 之后调用 `session.refresh()`。`refresh()` 会重新打开只读事务。审计探针在函数返回时看到 `session.in_transaction()` 为真。

修复：写入提交后重新读取该行，`expunge` 保住已加载字段，再提交结束这次只读事务。同键重放走同一收尾。没有关闭 Session，没有绕过事务检查，也没有删掉业务查询。幂等、状态矩阵、锁顺序和错误映射保持原样。

证据：`test_retry_return_leaves_no_open_transaction` 使用默认 `Session`（`expire_on_commit=True`），首次重试和同键重放返回后断言 `in_transaction()` 为假，并且仍能读到 attempt 号和 id。不同键冲突、终态拒绝在调用方回滚后不新增行。`test_retry_lock_timeout_and_rollback_leave_no_open_transaction` 覆盖锁超时和实例重开失败，两条路径返回或抛错后事务已结束，数据库仍只有父行。

`test_serialization_failure_retries_once` 的 commit 计数从 2 改为 3：第一次提交注入 `40001`，第二次是重试后的业务提交，第三次是提交后只读重载的结束提交。业务行数断言没有放宽。

## 4. 4A 历史回归

| 编号 | 结果 | 证据 |
| --- | --- | --- |
| OI-08 | 已补齐 | `test_claim_lock_timeout_rolls_back`：占用项目锁后，领取约 2 秒失败，尝试数为 0，实例仍为 `draft` |
| OI-22 | 已补齐 | `test_same_key_two_sessions_claim_one_attempt`：同一键只留一行。原不同键并发测试保留 |
| OI-25 | 已补齐 | `test_aggregate_failure_after_artifact_insert_rolls_back`：成果插入之后汇总失败，步骤仍为 `running`，成果数为 0 |
| OI-26 | 已补齐 | `test_claim_instance_update_failure_leaves_no_attempt`：领取插入后实例更新失败，没有 attempt，实例仍为 `draft` |
| OI-27 | 已补齐 | `test_archived_and_foreign_writes_do_not_change_rows`：项目归档和选题归档下的 start、succeed、fail、retry，以及跨工作区的这四个写路径 |
| OI-28 | 已补齐 | `test_two_instances_on_one_idea_keep_a_version_chain`：同一选题两个实例同时成功，版本为 1 和 2，后一版 parent 指向前一版 |

这些用例都查询隔离 PostgreSQL 的真实行。非幂等唯一冲突没有被改成成功。

## 5. OI-49

活动尝试冲突仍返回 409 `workflow_step_run_conflict` 和原文案。旧幂等键仍返回 409 `workflow_step_run_conflict`，文案改为 `This idempotency key does not identify a direct retry.`，没有改成成功。步骤成功路径上的成果版本冲突改为 409 `artifact_version_conflict`，与成果路由已有 code 一致。`test_conflict_messages_are_distinct` 对照了路由响应。前端只按 409 状态处理，不依赖旧文案。

## 6. OI-46

整改前连续 30 次只跑两个竞态测试：23 次通过，7 次失败。失败与审计一致：

- `test_replacement_cannot_return_an_outside_target` 读到空字符串。`unlink` 之后、重写 `SAFE_CONTENT` 之前，路径上可以短暂出现根内的空普通文件。实现没有返回 `SECRET_OUTSIDE`。
- `test_directory_component_swap_cannot_escape` 收到未列入白名单的 `PromptPathInvalidError`。目录被换成符号链接时，`O_DIRECTORY | O_NOFOLLOW` 可能得到 `ENOTDIR`；随后的不跟随 stat 若已看不到符号链接，就映射成路径无效。读取仍被拒绝。

这是测试假设错误，不是越界读取。修复后成功读取仍不得包含 `SECRET_OUTSIDE`；文件替换允许根内空内容或 `SAFE_CONTENT`；目录替换的成功读取必须是 `SAFE_CONTENT`。没有增加重试，没有跳过，没有把根外内容算作通过。整改后同样两个测试加根替换测试连续 40 次全部通过。

## 7. D-02

`test_replaced_root_path_keeps_the_opened_directory`：先 `open_prompt_root`，再把根目录改名为 `held`，并在原路径建立指向根外目录的符号链接。通过原 FD 读取仍得到 `SAFE`，读不到 `SECRET_OUTSIDE`，FD inode 与 `held` 一致。缺失文件的失败路径之后，根 FD 仍可用。测试结束关闭 FD，描述符集合回到打开前。没有改 `openat`、`O_NOFOLLOW` 或请求副本设计。

## 8. 测试

隔离方式与既有 `workflow_pg` 相同：一次性 `postgres:16.16-alpine3.25`，随机高位端口，库名 `wf6d3b_`，只监听 `127.0.0.1`，`Base.metadata.create_all`，结束时 `docker rm -f`。没有连接 `127.0.0.1:5432` 上的工作室库。

| 命令 | 结果 |
| --- | --- |
| 开始前 `pytest tests/test_workflow_step_runs.py tests/test_b2_scope.py tests/test_prompt_files.py tests/test_prompt_http.py tests/test_health.py` | 88 passed |
| 整改后同一组 | 98 passed |
| `pytest tests/test_prompt_files.py` | 27 passed |
| 竞态与根替换，整改前 30 次 | 23 通过，7 失败 |
| 竞态与根替换，整改后 40 次 | 40 通过 |
| `pytest tests/test_workflow_instances.py tests/test_workflow_definitions.py tests/test_content_ideas.py tests/test_artifact_reviews.py tests/test_workflow_locks.py` | 60 passed |
| 先跑 `test_workflow_step_runs.py` 再跑 `test_workflow_instances.py` | `test_create_failure_rolls_the_transaction_back` 失败：它统计全库 `workflow_step_runs` 必须为 0，而前一个文件留下了 76 行。单独跑实例测试通过。先跑实例测试再跑步骤测试，61 passed。这是既有用例的库内全局计数，不是本轮新引入的业务失败。没有改那个测试。 |
| `apps/web` 的 `npm test` | 3 个文件，43 passed |
| `apps/web` 的 `npx vue-tsc --noEmit` | 退出码 0 |

没有跑 `npm run build`，避免覆盖现有前端产物。没有跑会连接工作室库的旧用例（OI-15）。

## 9. 修改文件

| 文件 | 开始前 SHA-256 | 结束后 SHA-256 |
| --- | --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | `826638c3a757a71bec75dabd5d7fafc208697f158c7a1c432237fd39ffb871cd` | `4e0e744920a9d6e2bb1b83f164faf448a6d262bf78db8cb0943517a5b041765c` |
| `apps/api/app/api/v1/workflow_step_runs.py` | `f1f6658fac69c50fb6156d08d60e3204798355b3e6179743e5801f0b3794109c` | `680703d3e51262800dce1bd9da393dc663c5c6c742cab8dafa831b9c134c602b` |
| `apps/api/tests/test_workflow_step_runs.py` | `288bc77cc501d5982ccf20fce10d7e2cdd21acd842e912094cdefd14c3f21445` | `6dd679870d2f08e13f1f3423c729d389c79e52d8ccac5d086cbaf18924f0aea7` |
| `apps/api/tests/test_prompt_files.py` | `255f7b9a16cf2ba4c10d7649e016e4b8559f5118e45f1bec7e996410ef56e170` | `f6fe4aa7949e0f399fb7a5b13e5efd7d9ddc4159a5880e2cd3779faa5b675e11` |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | `f157f4b592cfcb649e2be5dc25d9fd2454bab501c56d3c48fc059529061ff8a8` | `188445c72fde506a1909f0bdf76d0716e7f1fd6fbf5f5582d4ea42f628c7fa1f` |
| `apps/api/app/services/workflow_locks.py` | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` | 未改，仍为同一值 |

## 10. 未解决事项

台账未关闭：P0 为 0，P1 为 2，P2 为 21，P3 为 7。P1 仍是 OI-04、OI-05，留给 4B。OI-41 仍是部分解决。OI-43 仍是未解决。OI-19 仍是未解决。

残留风险：

- 重试在提交前的只读查找若直接抛出冲突，Session 上可能仍有未结束的只读事务，由调用方或 `get_db()` 回滚。成功返回路径已经结束事务。
- `test_create_failure_rolls_the_transaction_back` 依赖空的 step run 表，和步骤测试放在同一次 pytest 会话且步骤测试先跑时会失败。
- 领取、开始、成功、失败仍由 `get_db()` 在请求末尾提交，不在本轮 4A 重试边界内。

## 11. 验收条件

就本轮开发自检：D-01、计划第 4 节标给 4A 的历史回归、OI-49、OI-46 和 D-02 都已有仓库测试。4A 和 4C 是否正式验收，仍要等 DeepSeek Codex 独立审查和 GPT 确认。本报告不能代替那两步。

6D-4B 没有启动。在 4A 正式验收之前，4B 继续等待。

## 12. Git

HEAD 仍是 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。暂存区仍为空。工作区保留开始前的 21 个已跟踪修改，并包含本轮对上述文件的增量修改。没有新增迁移文件。
