# OI-05 实现独立审查提示词

你是独立实现审查者。请审查 OI-05 自动超时、租约、心跳和 worker 失联处理的代码、迁移和测试。不要再写一轮纯设计整改。

## 审查材料

- 审查包 `ai-media-studio-OI-05-implementation-review.zip`，成员与 SHA-256 见包内 `MANIFEST.txt`。
- Git 基线 `bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。
- 必读：
  - `docs/architecture/OI-05_INDEPENDENT_ARCHITECTURE_REVIEW_R2.md`
  - `docs/architecture/OI-05_WORKER_LEASE_AND_TIMEOUT_DESIGN.md`
  - `docs/architecture/OI-05_IMPLEMENTATION_REPORT.md`
  - `apps/api/alembic/versions/b7e4c1a90d25_add_workflow_step_run_leases.py`
  - `apps/api/app/services/workflow_locks.py`
  - `apps/api/app/services/workflow_leases.py`
  - `apps/api/app/services/workflow_step_runs.py`
  - `apps/api/app/services/workflow_reaper.py`

## 限制

- 不修改业务代码、测试、模型、迁移或文档。
- 不执行 Alembic，不修改工作室数据库。
- 不执行 Git add、commit、push、reset、clean、stash、checkout。
- 不把密钥、`.env` 或备份文件写入报告。
- 如需运行测试，只使用仓库隔离 PostgreSQL 夹具，并设置 `PYTHONDONTWRITEBYTECODE=1`。
- 只新增一份审查报告。

## 必须核对

1. 第二轮 R2-P1-01 和全部 R2-P2 是否已经落到实现，而不是只改了文档。
2. 多 worker 同时领取和同时 start 时，是否只有一方拿到凭证。
3. 旧执行方在租约过期、回收、取消或恢复之后，是否不能再成功、失败、心跳或写成果。
4. 心跳与回收、取消与回收、恢复与回收竞争时，终态行是否清空租约列，审计与业务状态是否同事务。
5. 归档项目或选题后，普通执行路径是否仍拒绝，清理路径是否仍能回收。
6. 数据库 `clock_timestamp()` 是否是租约判断的权威时间；成功/失败是否同时要求租约未过期且未过截止时间。
7. `lease_required` 是否只在插入时赋值；人工步骤和默认关闭是否保持旧控制台兼容。
8. 降级是否在活动租约行存在时拒绝，且拒绝后 schema 完整。
9. 咨询锁连接是否不会把持锁连接交回业务池；未取得锁时是否不解锁、不 invalidate。
10. start/recover 是否在提交并重载成功后才返回一次性凭证；响应和日志是否不包含哈希以外的持久化秘密。
11. VideoTask 状态机是否未被修改；锁等级和锁顺序是否保持。
12. 现有测试是否被删除或降低断言。

## 输出

- 总体结论：通过、有条件通过或不通过。
- 新问题按 P0、P1、P2、P3 列出，写明文件、证据、影响和修改建议。
- 明确 OI-05 是否可以关闭。未完成真实实现审查前必须保持部分解决。
