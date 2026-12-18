# 6D-3B-B2-2 节点执行与成果事务专项独立审查报告

审查对象：6D-3B-B2-2 节点执行核心、成果事务与前端执行控制台  
审查日期：2026-12-18  
实施报告：`docs/architecture/6D-3B-B2-2_IMPLEMENTATION_REPORT.md`  
审查包：`ai-media-studio-6D-3B-B2-2-review.zip`  

## 1. 总体结论

**总体结论：有条件通过。**

本批次最关键的数据库正确性目标已经成立：节点按 `position` 严格线性执行；同一节点只有一个活动尝试；旧 attempt 不能覆盖新 attempt；节点终态、成果版本和实例汇总处在同一个根事务中；成果插入成功但后续实例更新失败时，节点终态和成果会一起回滚；项目、选题、模板、实例和节点尝试的锁顺序与已验收的 B1 锁模块一致；归档项目和选题、工作区隔离和 API 入口均未发现绕过。

真实隔离 PostgreSQL 16.16 验证未发现 P0 或 P1：没有数据破坏、孤儿成果、孤儿执行记录、并发双活动尝试、跨工作区写入或死锁。

仍有 4 项 P2 和 1 项 P3。P2 不破坏当前数据库不变量，但涉及 `/retry` 同幂等键重放、前端在 422/网络失败后的状态一致性、正式计划中显式重试范围的边界确认，以及长期回归测试缺口。因此不建议把 B2-2 描述为“无保留通过”。

| 等级 | 数量 | 判断 |
| --- | ---: | --- |
| P0 | 0 | 未发现 |
| P1 | 0 | 未发现 |
| P2 | 4 | 不阻断核心数据与并发正确性，建议收尾或进入 B2-3 前处理/确认 |
| P3 | 1 | 错误文案可改进，不影响状态正确性 |

## 2. 审查范围、方法与约束执行情况

本次只审查 B2-2 已完成实现。审查过程没有修改任何业务代码、`workflow_locks.py`、模型或数据库迁移，没有新增迁移，没有执行 Alembic，没有连接工作室数据库，没有执行 Git commit、reset、clean、stash 或 checkout，也没有开始 B2-3。

实测使用独立 `postgres:16.16-alpine3.25` 容器（镜像 ID `sha256:32d89e53fae4fdd5b1dfc4d5b3bab30ddc63bc11828467ac89f80e4fcb9ae585`）：

- 无数据卷，`--rm -d`，只绑定 `127.0.0.1` 高位临时端口。
- 数据库名均为 `wf6d3b_` 加 16 位随机十六进制。
- 只用 `Base.metadata.create_all` 建表，未执行 Alembic，也未从工作室数据库配置创建测试库。
- 审查结束后已检查 `docker ps -a --filter name=wf6d3b`，无残留容器。

执行的仓内测试：

- `apps/api`：`tests/test_workflow_step_runs.py`，`12 passed, 1 warning`。
- `apps/api`：`test_b2_scope.py`、`test_content_ideas.py`、`test_workflow_definitions.py`、`test_workflow_instances.py`、`test_workflow_step_runs.py`，`42 passed, 1 warning`。
- `apps/web`：`npm test`，`2 files, 8 tests passed`。
- 另运行两轮独立审查探针，用真实 PostgreSQL 和独立 `Session` 覆盖并发、回滚、锁超时和隔离；未修改仓内测试。

审查包 `ai-media-studio-6D-3B-B2-2-review.zip` 通过 `unzip -t` 完整性检查；解包后的 18 个条目与当前工作区对应文件逐字节一致。

受保护文件核对：

- `apps/api/app/services/workflow_locks.py` 的 SHA-256 为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，与 B1-R1 验收记录和 `ai-media-studio-6D-3B-B1-R1-review.zip` 中文件一致。
- `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py` 的 SHA-256 为 `6423e61496a76dad14647a5a5132bb9a335576f3b481a1621d9da5ff15919ba9`，与 6D-3A 审查包一致。
- 当前批次未新增 Alembic 文件。

## 3. 问题清单

### P2-1：`/retry` 相同重试幂等键重放返回 422，不返回已经创建的新尝试

- **文件与行号**：`apps/api/app/services/workflow_step_runs.py:494-545`，关键判断在 `:510-529`；`apps/api/app/schemas/workflow_step_run.py:23-26`；正式依据 `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md:873`。
- **触发条件**：attempt 1 失败后，使用幂等键 `K2` 调用 `retry_step_run` 创建 attempt 2；由于网络超时或客户端重放，再次以同一 `K2` 对 attempt 1 调用 `/retry`。
- **实际影响**：第二次请求在当前尝试已为 `pending` 时命中 `:510-514`，抛出 `StepRunTransitionError`，API 返回 422 `workflow_step_run_transition`，而不是返回由同一幂等键创建的 attempt 2。它不会插入第二行，也不会造成数据损坏，但重试命令本身不是可安全重放的幂等操作。对同一失败父尝试换用不同新键也会返回 422。
- **证据**：真实 PostgreSQL 探针中，retry `K2` 创建 attempt 2 后，重复 retry `K2` 返回 `StepRunTransitionError`，retry `K3` 同样返回 `StepRunTransitionError`，数据库中仍只有 attempt 1（failed）和 attempt 2（pending）两行；反之以 `claim_step_run(..., K2)` 查询会返回 attempt 2。现有测试 `apps/api/tests/test_workflow_step_runs.py:283-315` 只覆盖旧尝试键不能复用，没有覆盖 `/retry` 对自身新键的重放。
- **修复方向（仅审查建议）**：在要求当前最新行必须为 `failed` 之前，先按 `(workspace_id, instance_id, step_id, idempotency_key)` 查找已有行；若键属于同一步骤的既有重试请求则返回该行，同时继续拒绝旧 attempt 键冒充新尝试，并用真实 PostgreSQL 双请求测试锁定行为。

### P2-2：前端只在 409 时重新读取状态，遇到 422 或网络失败会保留过期界面

- **文件与行号**：`apps/web/src/views/WorkflowConsoleView.vue:60-77`（`:67-73` 只在 409 调用 `load()`）、`:79-116`（每次点击重新 `crypto.randomUUID()`）；现有前端测试 `apps/web/src/workflowConsole.test.ts:209-253` 只覆盖 409 刷新。
- **触发条件**：
  1. 两个标签页打开同一实例。标签 B 已推进或完成节点，标签 A 仍显示旧按钮；标签 A 点击领取、开始、成功、失败或重试，后端返回 422，例如 `workflow_step_not_ready`、`workflow_step_run_transition` 或 `workflow_instance_closed`。
  2. 请求已在服务端提交，但响应在网络中丢失。用户再次点击时，`claim` 因新生成的键不同会收到 409 并刷新；`start`、`succeed`、`fail` 和 `retry` 会收到 422，而前端不会刷新。
- **实际影响**：服务端状态仍然正确，但页面继续展示过期按钮和过期状态，只显示英文错误或“操作失败”，用户可能反复点击却看不到真实进展，直到手动刷新页面。服务端数据没有不一致，但前端没有在 409 之外的失败情形中保持与服务端状态同步。
- **证据**：静态代码明确只对 `caught.status === 409` 执行 `await load()`；本审查的真实数据库探针确认重复 start/succeed/retry、过期 step 领取等均返回 422 类状态错误而非 409。浏览器双标签并发未做 E2E，本项按静态分析定级为 P2。
- **修复方向（仅审查建议）**：在写操作失败后，对状态类 4xx（尤其是 `workflow_step_not_ready`、`workflow_step_run_transition`、`workflow_step_not_claimable`、`workflow_instance_closed`、归档错误）也重新读取执行详情；网络异常后也应尝试刷新。若希望自动重试，应按一次逻辑操作保留同一幂等键，而不是每次点击重建。

### P2-3：显式重试只接受 `failed`，与正式计划对 `succeeded/cancelled` 旧行的文字存在范围差异

- **文件与行号**：`apps/api/app/services/workflow_step_runs.py:510-517` 要求 `current.status == "failed"`；正式文字见 `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md:398`、`:873-876`，`docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md:309`、`:321-326`，以及实例终态限制 `:227-233`、`:350-353`。
- **触发条件**：在一个多步骤且仍为 `running` 的实例中，步骤 1 最新尝试已经 `succeeded`，步骤 2 尚未成功；对步骤 1 调用显式 retry。当前服务会把当前开放步骤判为步骤 2，且步骤 1 状态不是 `failed`，因此拒绝。取消传播尚未在本批次实现，`cancelled` 旧尝试的重试路径当前也不可达。
- **实际影响**：本批次不能显式重跑一个已经成功的步骤并生成下一次 attempt/成果版本；在单步骤实例上实例已进入 `succeeded`，拒绝重试与正式规则“succeeded 实例不能重试”一致；差异只存在于“实例仍 running，但较早步骤已经 succeeded”的场景。若 B2-2 的产品范围明确限定为“失败后重试”，这是可接受的阶段性限制；若按正式计划第 5.5/9 节的完整显式重试解释，则这是一个待补的状态转换缺口。
- **证据**：静态分析确认 `:510-517` 的 `current.status != "failed"` 会拒绝 `succeeded` 和 `cancelled`；独立数据库探针对单步骤成功实例调用 retry 得到 `WorkflowInstanceClosedError`，符合实例终态规则，不构成缺陷。多步骤 running 实例中的成功步骤重试未做浏览器操作，本项为静态分析，不作为数据库已验证结论。
- **处理建议**：在 GPT 最终验收时明确 B2-2 是否只验收失败重试。若后续批次负责重跑已成功步骤，应写入遗留并补状态机测试；若 B2-2 已要求完整显式重试，则需要在实现成功后重新评估该状态转换。

### P2-4：关键边界缺少长期回归测试

- **文件与行号**：`apps/api/tests/test_workflow_step_runs.py:251-280`、`:347-416`、`:480-512`、`:515-588`；`apps/web/src/workflowConsole.test.ts:209-253`。
- **触发条件**：后续修改锁、事务顺序或前端错误处理时，回归测试不足以拦截以下场景。
- **缺失场景**：
  1. 两个真实 Session 以相同幂等键并发领取（现有并发测试使用两个不同键）。
  2. `/retry` 在服务端已提交后以相同新键重放。
  3. 旧 attempt 与新 attempt 的完成/失败请求真实并发交错（现有测试主要是顺序调用）。
  4. 节点更新成功、成果插入成功、随后实例汇总更新失败时的整笔回滚（现有回滚测试只覆盖写入前的校验和失败）。
  5. 领取插入尝试后实例 `draft -> running` 更新失败、重试插入新尝试后实例 `failed -> running` 更新失败时，不留孤儿尝试。
  6. 节点服务在项目行被占用时的 2 秒锁超时映射及事务清理。
  7. 归档项目/选题下 start、succeed、fail、retry 的逐项拒绝，以及跨工作区对 start/succeed/fail/retry 的隔离。
  8. 同一选题下，两个实例同时成功并创建同一逻辑成果时的连续版本链与父版本。
  9. 前端在 422、网络异常、响应丢失后的状态刷新。
- **实际影响**：这些场景在本次独立探针中均有验证，但未沉淀到仓库测试，未来改动可能重新引入孤儿数据、死锁或前端假性失败。
- **证据**：本次独立探针均实际执行了上述 1-8；结果见第 4、5 节。仓库测试文件只包含第 3 节列出的既有用例。

### P3-1：不同冲突源被合并成同一条“已有活动尝试”错误文案

- **文件与行号**：`apps/api/app/services/workflow_step_runs.py:161-168`、`apps/api/app/api/v1/workflow_step_runs.py:164-168`、`apps/web/src/views/WorkflowConsoleView.vue:68-69`。
- **触发条件**：重试时复用旧幂等键触发 `StepRunConflictError`，或成果版本唯一约束触发 `ArtifactVersionConflictError`。
- **实际影响**：客户端收到 409 `workflow_step_run_conflict` 和“This step already has an active attempt.”，但此时可能没有任何活动尝试；前端还统一提示“节点正在被其他操作领取”。状态仍然拒绝写入，只是诊断信息不准确。
- **证据**：`:164-165` 将 `StepRunActiveError`、`StepRunConflictError` 和 `ArtifactVersionConflictError` 合并到同一响应分支；真实数据库探针确认旧键复用产生的是唯一约束冲突而非活动尝试冲突。
- **修复方向（仅审查建议）**：为“活动尝试冲突”“旧幂等键复用”“成果版本冲突”分别返回不同错误码或至少不同 message，前端按 code 展示。

## 4. 并发测试结果

以下结果均来自真实 PostgreSQL 16.16 和独立 `Session`；没有使用进程内假锁。每组使用独立项目/实例或独立事务，并在线程进入服务前用 `Barrier` 同步。

| 场景 | 实测结果 | 判定 |
| --- | --- | --- |
| 两个 Session 使用不同幂等键同时领取同一节点 | 一方成功，一方 `StepRunActiveError`；数据库 1 条 `pending`、0 条额外记录 | 通过 |
| 两个 Session 使用相同幂等键同时领取同一节点 | 两方均成功并返回同一 run ID；数据库仅 1 条 `pending` | 通过 |
| 一个 Session 领取后，另一个 Session 使用相同幂等键 | 返回同一行，不增加尝试 | 通过 |
| 一个 Session 领取后，另一个 Session 使用不同幂等键 | `StepRunActiveError`；数据库仅 1 条活动尝试 | 通过 |
| 两个 Session 对同一失败 attempt 并发 retry | 一方创建 attempt 2，另一方 `StepRunTransitionError`；最终 attempt 1 failed、attempt 2 pending | 通过 |
| 两个 Session 对同一 pending attempt 并发 start | 一方成功为 running，另一方 `StepRunTransitionError` | 通过 |
| 两个 Session 对同一 running attempt 并发 succeed（带成果） | 一方成功，另一方被拒；数据库只有 1 条成果 | 通过 |
| 旧 attempt 在新 attempt pending 时尝试成功 | `StepRunTransitionError`；attempt 1 仍 failed、attempt 2 仍 pending，成果为 0 | 通过 |
| 旧 attempt 成功与新 attempt 失败并发交错 | 旧请求被拒，新请求写入 failed；实例 failed，attempt 1 不被改写 | 通过 |
| 旧 attempt 失败与新 attempt 成功（带成果）并发交错 | 新 attempt 胜出时旧请求被 `WorkflowInstanceClosedError` 拒绝；最终实例 succeeded，仅 1 条成果且关联新 attempt | 通过 |
| 同一选题下两个实例并发带成果成功 | 两个事务均成功；成果版本连续为 1、2，v2 父版本为 v1 | 通过 |
| 锁占用下的领取 | 等待约 2.01 秒后抛出 `StepRunLockTimeoutError`；Session 已回滚，数据库 0 条执行记录 | 通过 |
| 两步骤线性推进和前序失败阻断 | 前序失败或重试 pending 时领取后续步骤均 `StepRunNotReadyError`；两步最新尝试成功后实例 succeeded、进度 2/2、current 为空 | 通过 |
| 归档项目和选题的所有写路径 | 项目的 start/succeed/fail 和选题的 retry 均被对应归档异常拒绝，无状态变化 | 通过 |
| 跨工作区调用 | 领取返回 `WorkflowInstanceNotFoundError`；start/succeed/fail 返回 `StepRunNotFoundError`；原 attempt 不变 | 通过 |

补充说明：在“旧 attempt 失败”与“新 attempt 成功”并发时，若新 attempt 先提交并把实例汇总为 `succeeded`，旧请求会先在实例终态检查处得到 `WorkflowInstanceClosedError`；若旧请求先进入，则因旧行不是 `running` 得到 `StepRunTransitionError`。两者都是正确的拒绝，且均不会改变终态；审查不能把异常类型差异误判为状态错误。

## 5. 事务原子性验证

`apps/api/app/services/workflow_step_runs.py:156-172` 把所有写操作包在 `workflow_write` 中；`apps/api/app/db/session.py:25-35` 只在请求成功返回后提交。节点成功路径 `:395-445` 在同一根事务内依次完成节点状态更新、`create_artifact_version`、实例汇总；成果服务 `apps/api/app/services/artifact_versions.py:66-134` 也只在同一根事务中 `flush`，没有自行提交。内层 `workflow_write` 因已在根事务中会沿用锁状态，异常退出时执行根事务回滚。

为了验证异常路径，本次在独立容器内临时建立数据库触发器，并在每个用例结束后删除，未修改业务代码或迁移：

| 强制失败点 | 实测结果 | 结论 |
| --- | --- | --- |
| 领取插入 attempt 后，`workflow_instances` 的 `draft -> running` 更新失败 | 数据库中执行记录为 0，实例仍 draft | 无孤儿执行记录 |
| 重试插入 attempt 2 后，`workflow_instances` 的 `failed -> running` 更新失败 | 仅保留 attempt 1 failed，attempt 2 不存在，实例仍 failed | 重试与实例恢复同事务 |
| `workflow_step_runs` 更新为 succeeded 时失败 | 节点仍 running，成果为 0 | 节点更新失败不会生成成果 |
| 节点更新成功后，`artifact_versions` 插入失败 | 节点回滚为 running，实例仍 running，成果为 0 | 成果失败整体回滚 |
| 节点更新、成果插入均完成后，`workflow_instances` 汇总为 succeeded 的更新失败 | 节点回滚为 running，成果回滚为 0，实例仍 running | 成果创建成功后后续失败也不会部分提交 |
| 已有测试：校验和不匹配 | 节点回滚为 running，成果为 0，实例仍 running | 校验失败整体回滚 |

需要准确说明顺序：实现中节点状态先在 `:415-431` 更新，成果随后在 `:432-441` 插入。因此“成果先成功、节点状态更新随后失败”在真实执行顺序中不会出现；本次用“成果插入成功后，实例汇总更新失败”验证了更靠后的失败点，结果证明节点终态与成果都整体回滚。

## 6. 状态机分析

### 6.1 节点状态转换

- `pending -> running`：`start_step_run` 在 `apps/api/app/services/workflow_step_runs.py:367-392` 先锁定项目、选题、模板、实例和已有尝试，再执行带 `status = 'pending'` 的条件更新；受影响行数不是 1 即回滚。
- `running -> succeeded` / `running -> failed`：`succeed_step_run` `:395-445` 与 `fail_step_run` `:448-491` 都检查 `started_at`，并以条件更新限定旧状态为 `running`。终态行不可回写。
- `failed -> pending` 的新尝试：`retry_step_run` `:494-545` 不修改旧行，插入 `attempt_number + 1`、`trigger = retry`、新幂等键的新行；要求旧行是最新尝试且是当前开放步骤，插入后在同一事务恢复 failed 实例为 running。
- 旧尝试隔离：所有写路径都先通过 `_lock_execution` 锁定该实例全部已有尝试，随后以条件更新限定状态；旧行已终态时无法再进入 `pending/running`。`_latest_map` 以 `attempt_number` 最大值识别最新尝试，数据库唯一约束保证同一步骤的尝试号不重复。
- 前序阻断：`_open_step` 按 `workflow_steps.position` 顺序找到第一个最新尝试不是 `succeeded` 的节点。前序失败时该节点成为开放步骤，后续节点既不能领取也不能因失败自动越级。

结论：B2-2 已实现的失败重试状态机符合 `pending -> running -> succeeded/failed`、`failed` 人工重试新增 attempt、终态不可逆的规则。成功/取消旧行的重试范围差异见 P2-3。

### 6.2 实例汇总

`_aggregate` 位于 `apps/api/app/services/workflow_step_runs.py:276-315`：

1. `succeeded`、`cancelled` 实例直接返回，不会退回 running。
2. 任一节点的最新尝试仍为 `pending/running` 时保持 running。
3. 没有活动尝试且任一节点最新尝试为 `failed` 时，条件更新 `running -> failed` 并写 `finished_at`。
4. 定义中每一步的最新尝试均为 `succeeded` 时，条件更新 `running -> succeeded` 并写 `finished_at`。
5. 首次领取把 draft 改为 running；显式重试在同一事务把 failed 改回 running 并清空 `finished_at`。

实测两步骤实例在前序失败、重试成功、后续再成功之后，实例进入 `succeeded`，历史失败尝试仍保留且不影响最新状态汇总。

## 7. 锁顺序与死锁分析

节点写路径的实际加锁顺序为：

1. 非锁定读取实例的 `project_id`、`content_idea_id`、`workflow_definition_id`。
2. `lock_project`：锁项目并检查归档。
3. `lock_content_idea`：锁选题并检查归档。
4. `lock_workflow_definition`：锁实例绑定的模板版本。
5. `lock_instance_chain`：重入同一项目、同一选题，再锁实例。
6. `lock_step_runs`：按 UUID 升序锁定该实例的全部已有执行记录。

对应代码：`apps/api/app/services/workflow_step_runs.py:208-252`。节点成功时，`artifact_versions.create_artifact_version` 会再次进入同一个 `workflow_write` 并重入同一项目和选题，不尝试获取更早等级的新资源；`workflow_locks.py:158-188` 只允许对同一项目/选题幂等重入，拒绝另一资源或降级获取。

与其他写服务的横向比较：

- 选题创建/更新/归档：项目 -> 选题（`apps/api/app/services/content_ideas.py:80-102,148-192`）。
- 模板写入：只锁模板（`apps/api/app/services/workflow_definitions.py:368-539`）。
- 实例创建：项目 -> 选题 -> 模板 -> 新实例（`apps/api/app/services/workflow_instances.py:156-193`）。
- 直接成果版本创建：项目 -> 选题（`apps/api/app/services/artifact_versions.py:87-130`）。
- 既有项目归档：只锁项目（`apps/api/app/services/projects.py:66-78,144-150`）；既有任务/素材写服务只锁项目和任务/素材，不接触工作流表。

审查未发现从高等级工作流资源反向锁项目或选题的路径。真实 PostgreSQL 探针中，两个 Session 同时领取、同时重试、并发旧/新 attempt 完成和同选题并发成果版本均无死锁或锁顺序异常；项目锁占用时第二个领取在约 2.01 秒后映射为 `StepRunLockTimeoutError` 并完成事务回滚。`workflow_locks.py` 与已验收 B1-R1 版本逐字节一致。

## 8. 归档、工作区隔离与 API 入口

### 8.1 归档与工作区

所有节点写操作都经过 `_lock_execution`，因此都会重锁项目与选题并检查 `status == 'archived'`；成果创建还会在 `artifact_versions.py:87-89` 再次锁项目/选题。独立数据库探针验证：项目归档后 start/succeed/fail 均被 `WorkflowProjectArchivedError` 拒绝；选题归档后 retry 被 `WorkflowIdeaArchivedError` 拒绝，原行状态保持不变。

所有查询和锁定条件都带 `workspace_id`；`_instance_id` 只按当前 workspace 查找执行记录，`_lock_execution` 再以同一 workspace 锁定项目、选题、模板、实例和尝试。跨 workspace 调用返回 404 对应异常，不改变原数据。API 的 `workspace_id` 只能来自本地工作区；query 和 body 传入均返回 422。

### 8.2 API 入口

`apps/api/app/api/v1/workflow_step_runs.py` 的所有写路由只调用 `workflow_step_runs` 服务，不直接写 SQL、不直接提交事务；`get_db` 负责请求结束提交或回滚。没有发现可以绕过服务直接改 `workflow_step_runs`、`workflow_instances` 或创建带 `producing_step_run_id` 成果的接口。`StepRunClaim`、`StepRunRetry`、`StepRunFail`、`StepRunSucceed` 均设置 `extra='forbid'`，客户端无法注入 `workspace_id` 或服务端字段。

写入口本身没有发现非法状态转换；但错误码将活动冲突、旧幂等键冲突和成果冲突合并的问题见 P3-1。

## 9. 前端审查

- 正常路径：`WorkflowConsoleView.vue` 从执行详情接口读取真实状态，按 `phase` 显示领取、开始、完成/失败、失败重试操作；成功后重新 `load()`，刷新页面能恢复服务端状态。现有 Vitest 8 项通过。
- 重复提交：同一标签页通过 `busy` 和按钮禁用阻止在途重复请求；跨标签页的并发由服务端项目/实例锁和唯一约束兜底。
- 前端问题：`runAction` 只在 409 时重新读取状态，422 和网络异常不会刷新，见 P2-2。该问题在服务端不会产生重复行或错误终态，但会造成前端显示与服务端真实状态短期或持续不一致，直到手动刷新。
- 前端测试未覆盖双标签页真实并发操作、422 刷新和网络失败后重放，已列入 P2-4。

## 10. 测试覆盖结论与建议

现有 12 个 B2-2 API/服务测试覆盖了主要 happy path、线性前序阻断、不同键并发、失败重试、顺序旧 attempt 拒绝、实例汇总、归档和工作区部分路径、校验和回滚；这些测试全部通过。

它们没有把本次审查中最重要的几个不变量固化为仓库回归测试：同键并发领取、重试幂等重放、并发旧/新 attempt 交错、成果插入后的后续失败回滚、领取/重试失败后的孤儿记录、锁超时、归档与跨工作区全部写操作、跨实例同选题成果版本链和前端 422 刷新。建议在 B2-2 收尾或下一批开始前补入独立 PostgreSQL 测试和 Vitest 用例；本次审查已用外部探针验证这些行为，但外部探针不替代仓库测试。

## 11. 是否建议批准 B2-2

**建议有条件批准 B2-2 的核心实现，暂不把结论写成“无保留通过”。**

核心数据正确性、节点状态机、线性执行、最新 attempt 隔离、同事务成果插入、整笔回滚、锁顺序、归档和工作区隔离已经通过静态审查与真实 PostgreSQL 16.16 并发/异常验证，没有 P0/P1。

批准条件如下：

1. 将 P2-1（`/retry` 同幂等键重放返回已有尝试）和 P2-2（前端 422/网络失败后刷新状态）作为 B2-2 收尾或 B2-3 前置项，至少由 GPT 最终验收明确登记处理时点。
2. 明确 B2-2 是否只验收失败重试；若正式要求显式重跑已成功步骤，则 P2-3 必须在后续执行批次中落实，并重新审查线性执行与当前节点定义。
3. 将 P2-4 中列出的关键数据库并发/回滚场景补成仓库回归测试，避免后续修改锁或事务边界时静默退化。

本次审查到此停止，未进入 B2-3，未修改任何业务代码，等待 GPT 最终验收。
