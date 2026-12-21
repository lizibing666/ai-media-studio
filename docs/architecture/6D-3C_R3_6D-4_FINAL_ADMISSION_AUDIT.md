# 6D-3C R3 与 6D-4A/4B/4C 最终编码准入独立审查

日期：2026-12-18。

审查基线：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。

审查范围只包括：6D-3C 前端竞态修复 R3、6D-4A 旧 attempt 重试幂等合同、6D-4B 人工取消与人工恢复合同、6D-4C 提示词可信根与 HTTP 读取合同，以及本轮 Git、测试和 ZIP 交付物。没有重新审查整个 6D-3，也没有执行提交、暂存、重置、清理或 stash。只新增本报告，没有修改业务代码、测试、既有设计文档或数据库迁移。

## 1. 最终结论

| 对象 | 结论 | 说明 |
| --- | --- | --- |
| 6D-3C R3 | **不通过** | 普通 A→B 或卸载路径已加保护，但 `actionTokens.clear()` 与固定令牌 `1` 组合会在 A→B→A 后让旧响应重新生效，并能由旧 `finally` 删除新动作令牌。 |
| 6D-4A | **有条件允许编码** | 直接后继、200/201、归档/关闭实例优先回放、回滚后新事务、锁超时和无迁移均已写清；编码前还要闭合 `40001` 提交边界、`23505` 映射和实例状态矩阵三处条文。 |
| 6D-4C | **允许编码** | 单本机单本地工作区边界、根 FD 生命周期、逐段 `openat`、错误映射和禁止改 `workflow_locks.py` 均已写清。只允许在该边界内实现。 |
| 6D-4B | **设计合同尚未完全闭合；明确等待 4A 验收** | 人工取消/恢复主体、确认字段、重放顺序、同事务终态化与插入、并发和操作者边界已写明；实例行时间约束和 `manual_recovery` 的 `error_message` 还需写死。 |

**4A 和 4C 是否可以开始并行编码？**

按当前文档，**不能无条件立即并行开工**：4C 可以立即开始，4A 必须先完成第 4 节列出的两项窄修订后才能开始；完成后 4A 与 4C 可以并行编码。4A 不需要新迁移，也不需要改动 `workflow_locks.py`。

本次新发现问题计数：**P0=0，P1=0，P2=5，P3=2**。

## 2. Git、测试与交付物核验

### 2.1 Git 状态

- `git rev-parse HEAD`：`b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`，与指定基线一致。
- 暂存区：为空。
- `git diff --check`：通过，无空白错误。
- 相对 HEAD 有 11 个已跟踪文件修改，全部集中在 `apps/web`：
  `WorkflowConsoleView.vue`、`workflowConsole.test.ts`、`api/workflows.ts`、`state/projects.ts`、`ArtifactsView.vue`、`AssetsView.vue`、`DashboardView.vue`、`IdeasView.vue`、`ReviewsView.vue`、`SettingsView.vue`、`WorkflowListView.vue`。
- 这些未提交修改包含前两轮 R2 修复和本轮 R3，不能只按 `git diff HEAD` 当作 R3 增量。以现有 R2 ZIP 为上一快照比对，R3 实际变更的是：
  - `apps/web/src/views/WorkflowConsoleView.vue`
  - `apps/web/src/staleResponse.test.ts`
  - `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`
  - `docs/architecture/6D-3_OPEN_ITEMS.md`
  - 新增 `docs/architecture/6D-3C_FRONTEND_R3_REPORT.md`
  - 新增前序审查文档 `docs/architecture/6D-3C-R2_6D-4_SECOND_AUDIT.md`
- `apps/web/src/state/requestGuard.ts`、`apps/web/src/api/workflows.ts`、`apps/web/src/state/projects.ts` 和 `apps/web/src/workflowConsole.test.ts` 与 R2 ZIP 一致，属于前轮未提交改动。
- 未跟踪文件在本报告写入前为 20 个：10 个 ZIP、2 个前端源/测试文件、8 个架构文档。
- 用户给出的 `apps/web/src/composables/requestGuard.ts` 不存在；实际文件是 `apps/web/src/state/requestGuard.ts`。这是审查提示路径与仓库结构的差异，不是 R3 新增缺陷。

### 2.2 `workflow_locks.py`

- 工作区文件：`apps/api/app/services/workflow_locks.py`。
- `git diff`：无改动。
- SHA-256：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，与要求一致。

### 2.3 前端测试与类型检查

- 在 `apps/web` 执行 `npm test`：3 个测试文件，34 项全部通过。
  - `staleResponse.test.ts` 22 项；`workflowConsole.test.ts` 8 项；`home.test.ts` 4 项。
  - 相对 R2 的 29 项，确实新增 5 个 `it`，报告的数量正确。
- 在 `apps/web` 执行 `npx vue-tsc --noEmit`：通过。
- 未做生产构建，未覆盖 `apps/web/dist/`；未连接工作室数据库。
- 本轮没有后端实现改动，4A/4B/4C 仅做合同与现有约束核对，因此未运行后端 PostgreSQL 测试，也没有启动或连接任何数据库容器。

### 2.4 ZIP 核验

仓库根现有 10 个审查 ZIP。所有 ZIP 的 CRC 检查均通过，没有损坏成员。

本轮相关包的核验结果：

| ZIP | 核验结果 |
| --- | --- |
| `ai-media-studio-6D-3C-R2-4D-design-review.zip` | 存在，未丢失；14 个成员，内部时间均为 2026-12-18 21:52:58，文件系统时间同为 21:52:58；SHA-256 `6eef3e19d2c4c51fce751b20eb2bd662b8abbe7d81aaa085078a308164c664f6`。与当前工作区不同的 4 个文件正是 R3 修改的控制台、迟到测试、4D 计划和 Open Items，说明 R2 包没有被 R3 覆盖。 |
| `ai-media-studio-6D-3C-R3-4D-contract-review.zip` | 6 个成员，CRC 正常，内部时间均为 2026-12-18 22:12:16；6/6 成员 SHA-256 与当前工作区一致；SHA-256 `fff6be3a63212db9179a67a16774a90d265be723408ef79f03fd3ab992a41d3a`。 |

R3 ZIP 成员一致性：

| 成员 | 工作区与 ZIP 一致的 SHA-256 |
| --- | --- |
| `apps/web/src/views/WorkflowConsoleView.vue` | `e318cbc307fcb362cef4a6695b3cf8da0e30e9fb8b78c7b9c20dbac48ff24eb4` |
| `apps/web/src/staleResponse.test.ts` | `27dbf23e45adb3bcfca7888008b33f20f613db2d04e45b50b9052e3862bfc1df` |
| `docs/architecture/6D-3C_FRONTEND_R3_REPORT.md` | `dcbcb9065f194d422acec3251d9b0577118acfd4ae8fc15fcc5d1e0bba04d12b` |
| `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` | `b6478a9a161bf133418c2896e21ed9e8a76b856ba3eb181b8cf2cfa1b7ab338a` |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | `dd3b3e8ec1599c5d88e170dbf63f05f6ab844598e24267e6655887bfa957e32d` |
| `docs/architecture/6D-3C-R2_6D-4_SECOND_AUDIT.md` | `0efa0b4c07b755d6bb331a90de776942583a26fdb165215a57a3d8ea9fc0cfcd` |

结论分两层：

1. **完整性/一致性**：R3 ZIP 的 6 个成员 CRC 正常且与工作区完全一致；R2 及更早 ZIP 未被覆盖。
2. **自包含性**：R3 ZIP 没有收录 `apps/web/src/state/requestGuard.ts`、`apps/web/src/api/workflows.ts` 和 `apps/web/src/workflowConsole.test.ts`。这些文件没有在 R3 变更，且已存在于 R2 ZIP 并与当前工作区一致，但只持有 R3 ZIP 无法独立类型检查控制台和其守卫依赖。这列为 P3 交付物问题，不要求本轮再生成 ZIP。

## 3. 6D-3C R3 前端审查

### 3.1 逐项核对

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 四类动作 await 返回后的写状态保护 | **部分通过** | `saveNext`、`decide`、`succeed`、`fail` 的清空动作都已移到 `runAction` 的 `actionCurrent` 检查之后，但令牌会在 A→B→A 后复用，见 P2-01。 |
| 旧请求清空新项目/实例/成果表单 | **不通过** | 普通切换和切换成果时不会清空；切回同一项目/实例后，旧请求与新同目标请求都得到令牌 `1`，旧成功可以清空新表单。 |
| 旧请求覆盖新上下文通知/成功/失败/loading | **不通过** | 普通 A→B 时会被丢弃；A→B→A 时旧失败可写新上下文 `notice` 并触发额外 `load()`；旧 `finally` 还会删除新动作令牌。旧请求不直接写 `loading`，加载仍由 `pageGuard` 保护。 |
| `finally` 只结束自己的令牌 | **不通过** | `endAction` 虽然比较令牌，但两个不同请求都使用常量 `1`，旧 `finally` 会删除新请求的映射项。 |
| 卸载后不写响应式状态 | **代码通过，测试不足** | `createRequestGuard` 的 `onScopeDispose` 置 `mounted=false`；`actionCurrent`、`load` 和 `endAction` 都检查它，代码路径不会在卸载后写状态。新增卸载测试只观察已卸载 DOM，无法证明子组件 ref 未写，见 P2-02。 |
| 步骤/run/成果令牌隔离 | **通过（键设计）** | 使用 `step:${stepId}`、`run:${runId}`、`artifact:${artifactId}`，并以项目、实例组成复合键；UUID 不含 NUL，键之间不会混淆。失效点是令牌值复用，不是目标键混淆。 |
| 同目标重复点击阻断，不同目标并行 | **稳定上下文下通过** | `actionTokens.has(key)` 阻断同目标；不同目标使用不同键，允许并行。现有自动化只覆盖了重复领取，缺少不同目标并行测试。 |
| 新增 5 项测试是否验证真实时序 | **部分通过** | 前四项确实用 Deferred Promise 控制返回顺序，验证了旧实例成功、旧实例失败、旧 finally 不改新加载、项目切换；第五项卸载测试观察不到组件卸载后的 ref 写入，且四类动作只测了成功/失败两类。 |
| 迟到的服务端写入 | **不撤销服务端结果，但当前有错误刷新** | 前端没有撤销服务端写入，也没有把服务端结果伪装成回滚。普通切换下旧响应被忽略，服务端实际写入只能通过之后重新加载看到；但 P2-01 会让旧响应在 A→B→A 后错误地清表、发通知和额外刷新。 |

### 3.2 P2-01：动作令牌在切回同一上下文后复用，破坏 R3 的核心保护

**位置**：

- `apps/web/src/views/WorkflowConsoleView.vue:121-123`：`leaveProject()` 执行 `actionTokens.clear()`。
- `apps/web/src/views/WorkflowConsoleView.vue:137-143`：`beginAction()` 每次写死 `actionTokens.set(key, 1)` 并返回 `1`。
- `apps/web/src/views/WorkflowConsoleView.vue:145-159`：`actionCurrent()` 只比较令牌是否等于 `1`；`endAction()` 也只看是否等于 `1`。

**根因**：R2 的 `actionGuard.next()` 是单调递增的全局代号；R3 改成“每个目标一把 Map 令牌”以支持并行，却重置为固定值 `1`。切换项目或实例清空 Map 后，旧请求没有携带任何不可复用的代数。只要用户切回同一项目和实例，并对同一目标再次操作，旧请求与新请求就得到相同令牌。

**可复现步骤**（已在 `/private/tmp` 的隔离副本中以可控 Promise 复现，未修改工作区）：

1. 打开项目 A 的实例 I1，输入“同一文本”，点击“标记成功”，POST1 挂起。
2. 把项目切到 B，再切回 A；实例 I1 重新加载完成。
3. 再次输入“同一文本”，点击“标记成功”，POST2 挂起。此时 POST1 和 POST2 的目标键相同，令牌都等于 `1`。
4. 先让 POST1 成功返回。`actionCurrent()` 返回 true，`commit()` 发现 `resultText` 等于旧的 `body`，把新请求正在使用的表单清空，并调用 `load()` 发起额外刷新。
5. POST1 的 `finally` 再调用 `endAction()`，删除当前 Map 中的 `1`，即删除 POST2 的令牌。POST2 晚到成功时 `actionCurrent()` 为 false，新请求结果被丢弃。

**影响**：不损坏服务端数据，但直接违反 R3 必须满足的“旧请求不清空新表单”“旧 finally 只结束自己令牌”“旧请求不额外写通知/刷新”。发送给服务端的旧写入仍然存在，这一点 R3 报告描述正确；问题在于客户端重新采用了旧响应。

**修复建议**：

- 保留按目标键的 Map 以支持不同目标并行，但为每次动作生成全局单调递增令牌，例如 `let actionSerial = 0`、`const token = ++actionSerial`，绝不使用常量 `1`。
- `endAction()` 仅在 `actionTokens.get(key) === token` 时删除，单调令牌可保证旧 `finally` 不删除新动作。
- 改用“上下文代数 + 目标键 + 唯一令牌”，或者 `leaveProject()` 递增一代全局上下文号并让 `actionCurrent()` 同时检查上下文代数和唯一令牌。
- 补 A→B→A 的 Deferred Promise 用例，分别断言旧成功不清新表单、旧失败不覆盖新通知、旧 finally 不删除新请求令牌、旧响应不触发额外 execution 请求。

### 3.3 P2-02：新增 5 项测试未覆盖报告所依赖的全部时序和四类动作

**位置**：`apps/web/src/staleResponse.test.ts:670-766`。

已确认有效的部分：

- `670-687`：旧实例成功迟到，新实例表单保留，且没有显示旧实例刷新通知。
- `689-703`：旧实例失败迟到，新实例加载错误保留。
- `706-720`：旧动作结束后，新实例仍处于 loading，且没有第三次 execution 请求。
- `722-737`：项目切换后，旧动作失败不覆盖“不属于当前项目”错误。
- 以上使用 `mountFinish()` 的 Deferred Promise 控制时序，不是只检查最终静态状态。

不足：

1. R2 发现的是 `saveNext`、`decide`、`succeed`、`fail` 四类动作；R3 新测试只执行了“标记成功”和“标记失败”，没有覆盖“保存为新版本”和“审核”的迟到成功/失败。
2. `739-766` 的卸载用例在 `wrapper.unmount()` 后只比较 `wrapper.text()`。Vue 卸载后组件渲染已停止，子组件的 `notice`、`resultText`、`failureText` 等 ref 即使被写入，也不会更新这个已卸载的 DOM；该测试还不断言 `fetch` 次数，因此不能证明“卸载后不写响应式状态”，只能证明旧 DOM 文本没变化。
3. 没有覆盖 A→B→A 导致的令牌复用，也没有测试不同目标可并行和 run/artifact 同目标重复点击阻断；现有 `workflowConsole.test.ts:449-474` 只覆盖重复领取。

**修复建议**：把卸载后的可观察副作用改为可断言的网络/外部 sink，或给守卫增加测试探针；补 `decide`、`saveNext`、A→B→A、不同目标并行和同目标重复点击用例。代码修复优先于补测，但测试必须能锁住 P2-01。

### 3.4 其他 R3 说明

- `runAction()` 在普通成功或失败后只在 `actionCurrent()` 为真时清理/通知并 `await load()`；`load()` 每次递增 `pageGuard`，旧加载不会结束新加载。这部分正确。
- `load()` 在每个 `await` 之后检查 `pageGuard.active`、项目/实例和返回的 `project_id`；普通切换项目和实例时保护正确。
- `saveNext` 比较原始输入与去空格后的提交正文，若用户输入的文本本身带首尾空格，成功返回后不会自动清空；这是保真/少清理行为，不构成旧响应覆盖新上下文的竞态。
- 迟到的服务端写入并不会被前端撤销。当前代码不假设撤销，也不会在普通切换后错误提示“旧操作已失败”；它会等待用户返回时重新加载服务器状态。P2-01 修复前，切回同一上下文时仍可能错误刷新或错误通知。
- 设置页 `SettingsView.vue` 没有新增独立的迟到成功、迟到失败和卸载测试；`OI-41` 必须继续保持“部分解决”，不能标记为已解决。

## 4. 6D-4A 重试幂等合同审查

### 4.1 逐项核对

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 幂等键归属 `workspace/instance/step/key` | **通过** | 计划 1.1 与现有 `uq_workflow_step_runs_idempotency` 一致；键归属一行 attempt，不跨项目/实例/步骤。 |
| 已存在键只读优先回放 | **通过** | 1.7 在 `_lock_execution` 和归档拒绝之前做只读四元组查找；直接后继返回 200，不插入、不改实例状态。 |
| 直接后继同键重放 200 | **通过** | 1.1/1.3/1.7 要求同工作区、同实例、同步骤、`attempt_number = parent + 1`、`trigger = retry`、键相等；响应 id 不变。 |
| 父行键、更早 attempt、跳跃 attempt、不同键不误判 | **通过** | 1.1/1.3/1.5 明确父行键、更早行、跳跃行、不同键都不得作为 200 回放；同一步骤其他键行不返回。 |
| 关闭实例/归档项目优先回放 | **通过** | 1.7 明确已有直接后继键在 `succeeded`/`failed`/`cancelled` 和归档项目/选题下仍为 200；没有新键才进入写入状态拒绝。 |
| 无键时关闭实例/归档拒绝 | **部分通过** | 归档 422 和关闭实例 422 已写；但 4A 1.7 的“已关闭”没有列出状态矩阵，与 1.3 的“实例 `failed` 可重开”需要统一措辞，见 P2-04。 |
| 首次成功 201，回放 200 | **通过** | 1.3 要求服务返回 `created/replayed`，路由不再固定写 201；当前路由 `workflow_step_runs.py:250` 固定 201，实施时改动。 |
| `READ COMMITTED` 隔离级别 | **基本通过** | 1.8 明确依赖 PostgreSQL 默认 READ COMMITTED，且 `apps/api/app/db/session.py:11-15` 未设置其他隔离级别；但仅依赖部署默认值，实施时应保证部署没有改服务器默认。 |
| SQLSTATE `40001` 最多重试一次，第二次 409 | **不完整** | 1.8 写了规则，但未写捕获位置和提交边界。现有 `workflow_write` 不提交，`get_db` 在 FastAPI 响应发送后才 `session.commit()`；提交阶段若出现 `40001`，服务无法改成 409。见 P2-03。 |
| 锁超时、唯一冲突、其他数据库错误区分 | **部分通过** | `55P03 -> 409 lock_timeout`、幂等唯一约束回滚后新事务、其他错误 500 已写；但 `uq_workflow_step_runs_attempt` 和 `uq_workflow_step_runs_one_active` 的 `23505` 映射未明确，不能把它们误归为“其他错误 500”。见 P2-04。 |
| 唯一冲突后新事务只读回查 | **通过** | 1.4/1.6 明确先回滚失败事务，再开新只读事务按四元组读；不在失败事务里查询，不返回其他键的 attempt。 |
| 同键/不同键并发 | **通过** | 1.4 同键只留一行并 200 回放；1.5 不同键在锁串行化后第二把返回 422；2 秒锁超时返回 409 且不做补偿读取。 |
| 旧 attempt 与新 attempt 并发 | **规则隐含，合同未展开** | 现有 `succeed_step_run`/`fail_step_run` 的条件更新要求 `status = 'running'` 且锁同一组行，旧终态行会 422；计划只在第 4 节测试清单写了“旧、新 attempt 的成功和失败并发交错”，没有在 1.x 列出预期结果，见 P2-04。 |
| 现有约束是否足够，不需要迁移 | **通过** | 现有 `uq_workflow_step_runs_idempotency`、`uq_workflow_step_runs_attempt` 和部分唯一索引 `uq_workflow_step_runs_one_active` 足够；不需要 `parent_attempt_id` 或新迁移。 |

### 4.2 P2-03：`40001` 重试与现有提交边界未闭合

**位置**：

- `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:120-136`、`:494-500`。
- `apps/api/app/db/session.py:25-34`：`get_db()` 在端点返回后提交。
- `apps/api/app/services/workflow_locks.py:121-145`：`workflow_write()` 不提交，只设置锁超时并对异常回滚。
- `apps/api/.venv/.../fastapi/routing.py`：FastAPI 的 yield dependency 清理发生在响应发送之后；因此 `get_db()` 的 `session.commit()` 不在端点可改写响应的范围内。

**问题**：计划说“若仍出现 40001，服务端可以用同一把键把整次操作再做一遍，最多再做一次；第二次返回 409 `serialization_failure`”。但如果 40001 在 `get_db()` 的提交阶段出现，响应已经发送，端点/服务既无法重试，也无法把第二次结果改成 409；如果只在服务内部捕获，实际语义又没有被写清楚。

另外，`create_db_engine()` 没有显式设置 `READ COMMITTED`，只是依赖数据库服务器默认配置。计划明确要求 READ COMMITTED，实施时应说明这是部署硬性前提，或在连接/启动时校验，避免服务器默认被改为 REPEATABLE READ/SERIALIZABLE。

**修复建议（编码准入条件）**：二选一写死并测试边界：

1. 将 40001 的捕获放在包含提交的可重试请求边界内：在响应构造前完成提交，遇到 40001 回滚后以同一幂等键重跑一次，第二次 40001 映射为 409 `serialization_failure`；或
2. 明确 40001 处理仅适用于服务事务内语句错误，并在入口/测试中锁定数据库隔离级别为 READ COMMITTED，明确提交阶段不会出现该错误。不能把“服务端可重试”停留在没有捕获位置的口号上。

### 4.3 P2-04：约束、状态和旧/新尝试并发矩阵需要补全

**位置**：`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:68,113-118,132-136,469`；`apps/api/app/services/workflow_step_runs.py:46,156-172,510-543`。

需要补成唯一状态表：

1. **实例状态**：4A 1.3 的“实例若是 `failed`，同一事务改回 `running`”与 1.7 的“已关闭实例返回 422”容易被理解为 `failed` 也属于关闭。按现有语义应明确：同键直接后继在 `succeeded`/`failed`/`cancelled` 都 200；无键时 `succeeded`/`cancelled` 422，`failed` 允许创建新尝试并恢复 `running`，`draft` 只能在异常历史行情形下按明确规则处理。
2. **唯一约束映射**：明确 `uq_workflow_step_runs_idempotency` 的 `23505` 走“回滚后新事务只读回放”；`uq_workflow_step_runs_attempt` 和 `uq_workflow_step_runs_one_active` 仍为明确的状态/并发冲突 409（或按 OI-49 分码），不能落入“其他数据库错误 500”。锁超时 `55P03` 必须是独立 409 `lock_timeout`，其他真正数据库错误才 500。
3. **旧/新 attempt 并发**：旧 attempt 已是 `failed` 时，旧 `succeed`/`fail` 必须保持 422 且不写成果、不改新行；新 attempt 在自己的 `status = 'running'` 条件下可正常落库。两边由同一实例/步骤锁串行化，不能因为锁顺序或状态检查产生“旧行已改、成果归属错误”。

这三项不需要新增迁移或改动 `workflow_locks.py`，但应补进 4A 合同和测试断言后再开始编码。

## 5. 6D-4B 人工取消与人工恢复合同审查

### 5.1 逐项核对

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 取消作用于整个实例，成功步骤保留 | **通过** | 2.3/2.9 明确只把 `pending`/`running` 改为 `cancelled`，`succeeded`/`failed` 旧行保持，实例变 `cancelled`。 |
| 人工恢复路由、请求字段、响应明确 | **通过** | 2.6 固定 `POST /workflow-step-runs/{run_id}/recover`、`idempotency_key`、`confirm_not_running`、`StepRunResponse` 200/201 和取消路由。 |
| `confirm_not_running: true` 与新幂等键必需 | **通过** | 2.4/2.6 要求 JSON `true`，缺失或非 true 返回 422 `recovery_not_confirmed`；新键规则沿用 4A。 |
| 只读幂等重放优先于状态拒绝 | **通过** | 2.8 先按四元组查找；直接后继无论后来成功/失败/取消、实例关闭或项目归档都返回 200；父行键或其他键为 409；只有键不存在才检查状态并 422。 |
| 旧 `running` 终态化与新 attempt 插入同事务 | **通过** | 2.4 先条件更新旧行为 `failed`，再插入新 `running` 行，最后更新实例，全部在一个事务；失败整笔回滚。 |
| 失败时整笔事务回滚 | **通过** | 2.4 明确更新行数不是 1、插入或汇总失败均回滚，旧行仍为 `running`。 |
| 多步骤成功/取消/失败汇总规则 | **基本通过** | 2.9 明确部分成功 + 实例取消、零活动行取消和恢复只改目标步骤；失败汇总沿用现有 `_aggregate` 规则。 |
| 取消与恢复并发不留下错误活动 attempt | **基本通过** | 2.3/2.4/2.8 说明同一组行锁串行化；取消先提交则新键恢复 422、已有后继重放 200；恢复先提交则取消新 running 行。 |
| 数据库时钟与 `GREATEST(clock_timestamp(), started_at)` | **部分通过** | 2.10 对 step run 时间约束写清楚；但取消实例行的 `workflow_instances.started_at` 也可能来自应用时钟，现有 `ck_workflow_instances_times` 同样要求 `finished_at >= started_at`，2.3/2.10 未显式覆盖。见 P2-05。 |
| 单本地使用者操作者边界 | **通过** | 2.7 明确没有用户表/登录，操作者就是能访问本机本地 API 的本地使用者，不新增用户审计列。 |
| 自动超时/租约/心跳/崩溃检测不属于本轮 | **通过** | 2.1/2.5 明确这些都是待架构决策，若加列须单独迁移审查；第一阶段只做人工取消和人工恢复。 |
| 是否明确等待 4A 验收 | **是** | 2.5、第 5 节、第 6 节和 4B 准入均明确 4B 必须排在 4A 实现并验收之后，不能与 4A 并行。 |

### 5.2 P2-05：取消运行中实例时也要满足实例行时间 CHECK

**位置**：

- `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:208,326-335`。
- `apps/api/app/models/content_checks.py:19-40`：`ck_workflow_instances_times` 要求 `cancelled` 且有 `started_at` 时 `finished_at >= started_at`。
- `apps/api/app/services/workflow_step_runs.py:260-273,348-361`：实例 `started_at` 由应用进程时间写入。

**问题**：2.10 只点名了 `ck_workflow_step_runs_times`，其 `pending`/`duration_ms` 规则也都是 step run 特有。取消一个 `running` 实例会同时写实例 `finished_at`；如果历史实例的 `started_at` 来自比数据库快的应用时钟，直接使用 `clock_timestamp()` 会小于 `started_at`，触发 `ck_workflow_instances_times`，整笔取消失败并返回 500。

**修复建议**：在 2.3 和 2.10 明确：对任何已有 `started_at` 的实例行，取消写 `finished_at = GREATEST(clock_timestamp(), started_at)`；`draft` 取消时 `started_at` 保持空、`finished_at = clock_timestamp()`。验收增加“应用时钟快于数据库时钟时取消运行中实例仍成功”的用例。该修订不改变 4A/4C 的并行准入。

### 5.3 P3-01：人工恢复的固定 `error_message` 未定义

`docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:217` 要求把旧行写成 `error_code = manual_recovery`、`error_message`，并继续拒绝密钥样式；但恢复请求体只有 `idempotency_key` 和 `confirm_not_running`，没有定义服务端固定文案、是否可为空以及如何测试。建议在合同中写死一个不含敏感信息的固定消息（或明确为 `NULL`），避免实现者自造文案或把客户端自由文本写入。

### 5.4 4B 结论

人工取消和人工恢复的事务、锁顺序、幂等优先级、确认字段、并发和操作者边界主体完整；但仍有 P2-05（实例时间约束）和 P3-01（错误消息）未写死。设计合同**尚未完全闭合**，且明确必须先完成 4A 实现和验收，不能在 4A 之前开工。自动超时、租约、心跳和崩溃自动检测继续不属于本轮实施范围。

## 6. 6D-4C 提示词可信根与 HTTP 读取合同审查

### 6.1 逐项核对

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 严格限定单本机、单本地工作区、本地文件库 | **通过** | 3.4 明确一个本地工作区（slug `local`）、一台机器、API 只绑定 `127.0.0.1`、本地文件库、不是 SaaS/多租户；当前 README 与 API 默认启动方式也使用 loopback。 |
| 明确不支持多用户、多 workspace、SaaS、非本机访问 | **通过** | 3.4/3.5 明确能访问本机 API 的调用方都可读共享提示词库；离开边界必须先有认证、workspace 授权和按工作区分根 FD。 |
| 每个 worker 进程持有自己的可信根 FD | **通过** | 3.7 明确每个进程独立 lifespan 打开和关闭自己的 FD，父进程不传 FD 给子进程，`O_CLOEXEC` 保持边界。 |
| 根 FD 生命周期、初始化失败和关闭时机 | **通过** | 3.1/3.7：lifespan 打开，不放在 `create_app()` 导入期；逐段打开失败关闭已开 FD 并拒绝启动；正常关闭 lifespan FD；请求关闭副本。 |
| 请求只用 FD 副本，不关进程根 FD | **通过** | 3.1/3.7 指定 `F_DUPFD_CLOEXEC` 复制缓存根 FD，读取结束只关副本和本次子 FD；不得关闭 `app.state` 共享 FD。 |
| 路径逐段 `openat`、禁止符号链接穿越 | **通过** | 3.1/3.2 从文件系统根逐段 `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC`，键去前缀后从副本根逐级 `openat`，最终文件 `O_NOFOLLOW` + `fstat` 普通文件；不先 `realpath()` 再按字符串打开，目录被替换后已持 FD 不跟随。 |
| 错误 HTTP 映射明确 | **通过** | 3.3/3.6 明确 `ENAMETOOLONG`/`EINVAL`/空段/超长单段 422，`ENOENT` 404，`ELOOP`/symlink 422，`ENOTDIR` 422，权限/资源不足/FD 失效/读取失败 503，超 1 MiB 413，非法 UTF-8 422，错误体和日志不泄露路径、内容、密钥。 |
| 不接受客户端 `prompt_root` 或 `project_id` | **通过** | 3.1/3.3 明确路径、查询和请求体不能传 `root`/`path`/`prompt_root`/`project_id`，拒绝为 422 `prompt_root_not_allowed`；根只来自服务端配置。 |
| 不修改 `workflow_locks.py` | **通过** | 第 0 节、3.1 和本次实现文件清单明确 4C 不接入业务行锁、不改 `workflow_locks.py`；工作区 SHA-256 仍为指定值。 |
| 不需要迁移 | **通过** | 4C 只改提示词服务、配置、lifespan、只读路由和测试，不新增数据库列或迁移。 |

### 6.2 实现时必须保留的接口与边界

4C 可以编码，但以下已写合同不得在实现时被放松：

- 服务只允许绑定本机 loopback；如果未来要把 API 暴露到局域网、公网、多用户或多 workspace，本批实现不能直接沿用单个进程级根 FD。
- `prompt_root` 必须来自服务端配置、只读一次、必须是绝对路径；实现应拒绝空段、`.`、`..` 等配置段，避免通过配置路径越过预期目录，同时不得用 `realpath()` 掩盖祖先符号链接。
- `load_prompt_text_at(dir_fd, prompt_key)` 不能调用会关闭传入根 FD 的旧 `load_prompt_text(root)`；请求清理只能关闭 `F_DUPFD_CLOEXEC` 副本和自己的子 FD。
- 错误映射要按 errno 区分，不能把 `ENAMETOOLONG`、`ENOTDIR` 或权限错误都归为 404/符号链接/503；关闭失败不得吞掉原异常。

4C 与 4A 不共享业务文件，不与 4A 的幂等实现产生依赖。在当前单本机、单本地工作区边界内，4C 可以立即开始编码。

## 7. 新旧缺陷清单与计数

### P0（0）

无。未发现数据破坏、跨项目服务端写入、越权文件读取或已实现密钥泄露。

### P1（0）

无。当前事务、锁顺序、可信根 FD 隔离方向没有需要推翻重做的关键架构问题。

### P2（5）

1. **P2-01 R3 令牌复用**：`WorkflowConsoleView.vue:121-159`，切回同一项目/实例后旧动作与新同目标动作复用令牌 `1`，旧成功清空新表单、旧失败写通知并额外刷新、旧 finally 删除新令牌。
2. **P2-02 R3 测试证据缺口**：`staleResponse.test.ts:670-766`，未覆盖 `decide`/`saveNext`、A→B→A、不同目标并行和卸载后真实响应式写入；卸载 DOM 断言无法观察 ref 写入。
3. **P2-03 4A `40001` 提交边界**：`6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:120-136` 与 `db/session.py:25-34` 不闭合；`get_db()` 在响应后提交，提交期 40001 无法重试或映射 409。
4. **P2-04 4A 约束/状态/并发矩阵不完整**：幂等约束之外的 `23505`、实例 `failed` 是否属于“关闭”、旧/新 attempt 并发预期未逐项写死。
5. **P2-05 4B 实例时间约束**：`6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md:208,326-335` 只明确 step run 的 `GREATEST`，未明确实例行取消也需满足 `ck_workflow_instances_times`。

### P3（2）

1. **P3-01 交付物/报告表述**：审查提示中的 `composables/requestGuard.ts` 实际为 `state/requestGuard.ts`；R3 ZIP 对 6 个成员完整一致但不是自包含包；R3 报告“切换后旧键不再匹配”在 A→B→A 下不成立。
2. **P3-02 4B 恢复错误消息未定义**：`manual_recovery` 的 `error_message` 没有固定文案或 `NULL` 合同。

## 8. 既有 Open Items 处置建议

本轮是审查，不修改代码或实施，因此不能关闭任何需要后端实现或测试落地的条目。

| Open Item | 建议 | 理由 |
| --- | --- | --- |
| OI-41 | **保留“部分解决”** | 设置页仍缺独立迟到测试；R3 的控制台修复又发现 P2-01，且新增测试只覆盖四类动作中的两类。 |
| OI-02、OI-08、OI-22、OI-23、OI-24、OI-27、OI-28、OI-49 | **保留未解决/部分解决** | 4A 目前仍是设计合同，只有实现和隔离 PostgreSQL 测试通过后才能逐一关闭；OI-08 和 OI-27 的现有状态不应升级。 |
| OI-04、OI-05、OI-25、OI-26 | **保留未解决** | 4B 尚未实现，且必须先等 4A 验收；自动超时/租约/心跳仍为待架构决策。 |
| OI-03、OI-21、OI-44 | **保留未解决/部分解决** | 4C 设计覆盖了根 FD、HTTP 路由和 errno 映射，但代码和测试还未实现；OI-44 不能提前关闭。 |
| OI-43 | **保留未解决** | 明确不修改 `workflow_locks.py`；4A/4B 继续使用既有 `workflow_write` 边界。 |
| OI-19 | **保留并更新数字** | 仓库根当前是 10 个未跟踪 ZIP，不是 8 个；本轮不移动文件、不提交。 |
| 其他未涉及 Open Items | **维持原状态** | 本轮没有足够实现和测试证据关闭它们。 |

没有既有条目需要重新打开；OI-41 已经是“部分解决”，本轮建议保持该状态并补充 R3 的 P2-01/P2-02 说明。

## 9. 尚需满足的准入条件

### R3 重新验收前

1. 修复动作令牌复用：使用不可复用的单调令牌或上下文代数 + 目标令牌，确保旧 `finally` 不能删除新动作。
2. 增加 A→B→A、`saveNext`、`decide`、不同目标并行和可观察的卸载副作用测试。
3. 保留 `OI-41` 为部分解决，直到设置页补测且执行控制台回归通过。

### 4A 编码前

1. 写死 40001 的捕获/提交边界，保证同一幂等键最多重试一次且第二次确实能返回 409；同时保证 READ COMMITTED 是运行前提。
2. 补全 `23505` 按约束的映射、实例 `failed` 的显式状态矩阵和旧/新 attempt 并发结果表。
3. 保持现有唯一约束，不新增迁移，不改 `workflow_locks.py`。

### 4B 编码前

1. 保持等待 4A 实现并验收。
2. 将 `GREATEST(clock_timestamp(), started_at)` 明确应用到运行中实例取消的实例行。
3. 固定 `manual_recovery` 的 `error_message` 文案或明确为 `NULL`。
4. 自动超时、租约、心跳、崩溃自动检测仍需独立架构决策和迁移审查，不在本阶段编码。

### 4C 编码前/中

1. 保持单本机、单本地工作区、loopback 部署前提；不新增权限中间件或多 workspace 根 FD。
2. 实现 lifespan 根 FD、请求副本、逐段 `openat` 和 errno 错误映射，不改 `workflow_locks.py`。
3. 4C 可以立即开工，与 4A 在边界内并行。

## 10. 最终回答

- R3：**不通过**。核心竞态在 A→B→A 后仍可复现。
- 4A：**有条件允许编码**。补齐 40001 提交边界、约束/状态映射和旧/新 attempt 并发规则后可开工；无需迁移。
- 4C：**允许编码**。仅在单本机、单本地工作区、本地文件库边界内；无需迁移，不改 `workflow_locks.py`。
- 4B：**设计合同尚未完全闭合；明确等待 4A 验收**。人工取消/恢复主体合同成立，先补实例时间约束和恢复错误消息，再在 4A 验收后实施。
- 新发现计数：**P0=0，P1=0，P2=5，P3=2**。
- **4A 和 4C 是否可以开始并行编码？** 按当前文档：**4C 可以立即开始；4A 先完成上述窄修订后才可以开始，因此当前不能无条件同时开工，修订完成后可以与 4C 并行。**
