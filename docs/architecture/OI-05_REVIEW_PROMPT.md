# OI-05 架构设计独立审查提示词

你是独立架构审查者。请审查 `docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md`。本轮只做了设计：没有实现代码，没有执行迁移。

## 审查材料

- 审查包 `ai-media-studio-OI-05-design-review.zip`，成员与 SHA-256 见包内 `MANIFEST.txt`。
- Git 基线 `bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。
- 本轮工作区改动只有：新增设计文档、本提示词、审查清单生成所需的文档；修改 `docs/architecture/6D-3_OPEN_ITEMS.md` 和 `docs/DEVELOPMENT_PLAN.md` 中 OI-05 的设计状态。

## 限制

- 不修改业务代码、测试、模型、迁移或文档。
- 不执行 Alembic，不修改数据库，不连接工作室数据库。
- 不执行 Git add、commit、push、reset、clean、stash、checkout。
- 不删除或移动文件，包括审查 ZIP。
- 如需运行测试，只使用仓库自带的隔离 PostgreSQL 夹具，并设置 `PYTHONDONTWRITEBYTECODE=1`。
- 只新增一份审查报告。

## 必须核对

1. **现状证据**：设计文档第 1 节的文件路径、行号、函数、约束和状态流转是否与代码一致。特别核对：没有心跳、租约或 worker；领取、开始、成功、失败使用应用时钟；取消、恢复使用数据库时钟；`_write` 不提交，领取到失败由 `get_db` 在响应后提交；`_lock_execution` 锁定实例的全部 attempt。
2. **并发与事务**：故障矩阵中每个场景是否真的被锁顺序串行化；回收先无锁查询再加锁重读是否正确；心跳、回收采用服务内提交是否与现有提交边界兼容。
3. **锁顺序**：新路径是否完全沿用 project → content_idea → workflow_definition → workflow_instance → workflow_step_run；设计声称不需要修改 `workflow_locks.py` 是否成立。
4. **fencing**：凭证生成、generation、哈希存储、条件更新是否能保证旧执行方无法修改 attempt、实例或成果；只在入口校验的风险是否被排除；过渡期 `lease_required = false` 是否留下绕过路径。
5. **旧执行方迟到结果**：恢复、回收、取消之后旧执行方的成功、失败、心跳、成果写入是否全部被拒绝。
6. **时间**：是否全部使用 `clock_timestamp()`；过期边界是否没有两边都成功的窗口；时钟跳变和数据库不可用的处理是否合理。
7. **状态机与原因码**：是否没有新增状态枚举；`worker_lost`、`execution_timeout` 与 `user_cancel`、`manual_recovery` 是否区分清楚；取消与回收的先后结果是否符合现有规则。
8. **迁移兼容与回滚**：新列默认值是否让现有行行为不变；约束和索引是否正确；回滚前置条件是否充分；两个写死旧 head 的迁移测试是否被纳入计划。
9. **调度**：进程内循环加咨询锁是否适合当前单机部署；调度停摆时是否仍不会产生错误写入。
10. **文档状态**：OI-05 是否仍为部分解决，未实现的功能是否没有被写成已完成。

## 输出

- 总体结论：通过、有条件通过或不通过。
- 按 P0、P1、P2、P3 列出问题，每项写明文件、位置、证据、影响和修改建议。
- 明确是否建议批准该设计进入 OI-05-A 迁移批次。
