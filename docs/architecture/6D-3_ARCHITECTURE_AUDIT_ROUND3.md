# 6D-3 正式架构设计第三轮独立验收报告

审查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`  
前置报告：`docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`、`docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md`  
审查日期：2026-12-18

本次验收独立核对了正式架构设计、两轮既有审查报告、真实 SQLAlchemy Models 和 Alembic 迁移，并在一个完全隔离的临时 PostgreSQL 16.16 容器中先执行项目真实迁移 `a2b4954af564 -> e6b14c9f2a73`，再按正式设计创建七张新表、全部约束和索引，执行事务并发与反例测试。临时容器及数据库已删除，验证过程未连接或修改项目数据库，未修改业务代码、模型、迁移、测试或三份既有架构文档。

## 1. 总体结论

**总体结论：通过。**

第二轮报告提出的四项阻塞或限期整改事项均已真正关闭：

1. **P0 恢复事务与活动唯一索引冲突：通过。** 设计已经将旧 `running` 行先终态化、再在同一事务插入新尝试的流程写清楚；独立 PostgreSQL 验证覆盖正常恢复、插入失败整体回滚、两个并发恢复请求、终态记录显式重试和竞争窗口，未发现重复活动行。
2. **P1 `review_records` 项目闭合：通过。** 三组复合外键均指向列集合完全相同的普通 `UNIQUE` 目标；同工作区跨项目、跨工作区、半组空值以及 AI 无来源绕过均被数据库拒绝。
3. **P1 成果不可变和版本链规则：通过。** `6D-3A` 与 `6D-3B` 的数据库及服务边界清楚；`6D-3B` 已有可执行的事务、锁、条件更新和十项验收测试要求，能够直接指导实现。
4. **P1 `prompt_key` 的 PostgreSQL CHECK：通过。** PostgreSQL 16.16、`standard_conforming_strings = on` 下语法正确；合法样例全部接受，非法值、“..”、反斜杠、空路径段、绝对路径、其他目录和换行全部拒绝。

没有发现阻止 `6D-3A` 建表、建模或写迁移的结构性 P0/P1 缺陷。七张表、`assets` 唯一约束及 `6D-3A` 实施范围保持不变。仍存在的服务层规则缺口均不影响 `6D-3A` 数据库实现，已在本报告第 7、8 节明确列为后续服务阶段门槛。

**正式批准进入 `6D-3A` 数据库实现，范围严格限第 9 节。**

## 2. 第二轮整改逐项结果

| # | 第二轮问题 | 结论 | 本轮验收依据 |
| --- | --- | --- | --- |
| 1 | P0：超时恢复与活动唯一索引矛盾 | **关闭 / 通过** | 正式设计第 5.5、6、7、8.1 节（第 396-519、816-919 行）规定先锁实例和旧行，条件更新旧 `running` 为终态，再在同一事务插入新尝试；独立 PostgreSQL 验证通过。见第 3 节。 |
| 2 | P1：`review_records` 来源可按同工作区跨项目拼接 | **关闭 / 通过** | 正式设计第 5.4、5.6、5.7、9 节（第 313-394、521-637、702-814、923-938 行）增加精确外键目标与三组三列外键，并增加来源形状 CHECK；独立 PostgreSQL 反例全部被拒绝。见第 4 节。 |
| 3 | P1：成果不可变、父版本顺序没有验收层 | **关闭 / 通过** | 正式设计第 3、5.6、6、14 节（第 60-69、521-700、816-866、1015-1025 行）明确数据库能保证与不能保证的边界；第 5.6 节第 687-698 行给出十项可执行服务规则及测试。见第 5 节。 |
| 4 | P1：`prompt_key` 未限制 `prompts/`，正则转义不能拦截 `..` | **关闭 / 通过** | 正式设计第 5.3、5.5 节（第 247-275、462-471 行）给出整段路径正则和正确转义；PostgreSQL 16.16 实测合法 8 项全部接受、非法 37 项全部拒绝。见第 6 节。 |

## 3. P0：恢复事务与活动唯一索引验证

### 3.1 文档规则核对

| 检查项 | 文档结论 | 证据 |
| --- | --- | --- |
| 旧 `running` 终态化与新执行记录插入在同一事务 | 明确 | 第 8.1 节第 902 行规定第 1-7 步属于同一短事务；第 907 行规定不能只改旧行就提交；第 910 行规定第 4-6 步之间不提交。 |
| 旧行更新带 `WHERE status = 'running'` | 明确 | 第 8.1 节第 907 行明确要求条件更新，受影响行数不是 1 即回滚。 |
| 并发恢复不得重复插入 | 明确 | 第 8.1 节第 905-906、917 行要求先锁实例、再锁旧行，后到事务看到旧行非 `running` 后退出。 |
| 实例锁与旧执行行锁顺序 | 明确 | 第 8.1 节第 905 行固定为“实例 -> 旧节点执行记录”；第 10 节第 952 行总顺序为“项目 -> 选题 -> 工作流实例 -> 节点执行或成果”。 |
| 新行插入失败时旧行随事务回滚 | 明确 | 第 7 节第 882 行及第 8.1 节第 902、910 行明确整笔回滚，旧行回到原 `running`。 |
| 旧终态不得回到 `running` | 服务规则明确；数据库不保证 | 第 5.5 节第 514 行、第 6 节第 839、854 行、第 7 节第 883-884 行、第 8.1 节第 916 行明确服务禁止回退；第 5.5 节第 514、919 行明确数据库没有触发器时不能阻止直接 SQL 回退。 |
| 重试使用新 `attempt_number` 和幂等键 | 明确 | 第 6 节第 854 行、第 7 节第 873-878 行、第 8.1 节第 909 行要求新行使用新尝试号和新 `idempotency_key`，旧键终态后不可复用。 |
| 部分唯一索引谓词与状态规则一致 | 明确 | 第 5.5 节第 447-453 行定义 `WHERE status IN ('pending', 'running')`，并规定先终态化、先 `UPDATE` 后 `INSERT`。 |
| 状态转换与唯一索引之间无竞争窗口 | 明确 | 部分唯一索引不可延迟；第 5.5 节第 453 行与第 8.1 节第 905-917 行以实例锁、行锁和条件更新消除窗口。 |

### 3.2 独立 PostgreSQL 16.16 验证结果

临时库使用 PostgreSQL 16.16，活动索引由数据库实际创建为：

~~~sql
CREATE UNIQUE INDEX uq_workflow_step_runs_one_active
  ON public.workflow_step_runs USING btree
  (workspace_id, workflow_instance_id, workflow_step_id)
  WHERE (status = ANY (ARRAY['pending'::text, 'running'::text]));
~~~

测试执行结果：

| 场景 | 实际执行结果 | 结论 |
| --- | --- | --- |
| 正常恢复成功 | 同一事务内锁定实例和旧行，条件更新旧 `running` 为 `failed`，插入 `attempt_number=2`、`trigger='retry'`、新幂等键的 `running` 行；最终为 `(1, failed, manual)` 和 `(2, running, retry)`。对旧行再次执行 `WHERE status='running'` 更新时受影响行数为 `0`。 | 通过 |
| 新记录插入失败后的整体回滚 | 同一事务先把旧行改为 `failed`，再故意插入旧幂等键触发 `uq_workflow_step_runs_idempotency`；事务回滚后库里只有原 `attempt_number=1, status='running'` 一行。 | 通过 |
| 两个并发恢复请求 | 连接 1 锁住实例并持有锁 0.6 秒；连接 2 在实例锁等待约 `0.618s`，获得锁后读取旧行状态为 `failed`，不插入新行。最终只有 `(1, failed)` 和 `(2, running)`。 | 通过 |
| 旧记录已终态时的显式重试 | 旧行 `attempt_number=1, status='failed'` 保持不变；显式重试插入 `attempt_number=2, status='pending', trigger='retry'`，使用新幂等键。 | 通过 |
| 终态行在存在新活动行时回到 `running` | 对旧 `failed` 行执行无条件 `UPDATE ... SET status='running'` 时，被 `uq_workflow_step_runs_one_active` 拒绝。 | 通过 |
| 终态行在没有其他活动行时直接回退 | 直连 SQL 将唯一一条 `failed` 行改回 `running` 成功，受影响行数为 `1`。 | **数据库层不保证**；与设计第 514、919 行声明一致，必须由执行服务锁内守卫拒绝。 |
| 终态更新为 `running` 与插入新活动行的竞争 | 连接 1 将旧 `failed` 行改为 `running` 并延迟提交，连接 2 插入新 `running` 行；连接 2 等待约 `0.613s` 后被 `uq_workflow_step_runs_one_active` 拒绝，未出现两条活动行。 | 通过（无索引窗口） |

**P0 结论：关闭。** 当前设计不再允许“旧行保留 `running` 同时另插一条活动尝试”。活动唯一索引、事务边界、条件更新和并发恢复测试形成闭环。需要保留的限制是：终态不可回退由服务语义保证，数据库未使用触发器，`6D-3A` 不能宣称数据库已强制阻止直接 SQL 回退。

## 4. P1：`review_records` 三组复合外键验证

### 4.1 外键目标精确匹配

独立 PostgreSQL 目录查询确认三组目标列与引用列逐列一致，且都是普通 `UNIQUE`，不是主键或更宽唯一约束的拼接：

| 引用列 | 目标列及对象 | 设计依据 | 实测结果 |
| --- | --- | --- | --- |
| `(artifact_version_id, project_id, workspace_id)` | `artifact_versions (id, project_id, workspace_id)`，目标约束 `uq_artifact_versions_id_project_workspace` | 正式设计第 557、740-742 行 | 目录列为 `[id, project_id, workspace_id]`；外键定义完全匹配。 |
| `(workflow_instance_id, project_id, workspace_id)` | `workflow_instances (id, project_id, workspace_id)`，目标约束 `uq_workflow_instances_id_project_workspace` | 正式设计第 337-339、744-747 行 | 目录列为 `[id, project_id, workspace_id]`；外键定义完全匹配。 |
| `(source_step_run_id, workflow_instance_id, workspace_id)` | `workflow_step_runs (id, workflow_instance_id, workspace_id)`，目标约束 `uq_workflow_step_runs_id_instance_workspace` | 正式设计第 429、749-752 行 | 目录列为 `[id, workflow_instance_id, workspace_id]`；外键定义完全匹配。 |

额外验证了“不得依赖更宽 UNIQUE”：用三列外键指向 `workflow_instances(id, content_idea_id, project_id, workspace_id)` 的四列唯一约束时，PostgreSQL 返回 SQLSTATE `42830`，错误为“number of referencing and referenced columns for foreign key disagree”。因此文档明确补建两个三列目标约束是必要且正确的。

### 4.2 NULL 组合与反例测试

设计通过 `MATCH SIMPLE`、`ck_review_records_source_shape` 和 `ck_review_records_ai_source` 联合处理空值。PostgreSQL 实测结果：

| 场景 | 结果 / 约束 |
| --- | --- |
| 同项目、同工作区、有合法来源节点和实例 | 写入成功 |
| 人工审核，来源节点和实例都为空 | 写入成功；第一组成果外键仍强制成果项目、工作区一致 |
| 同项目但使用另一个工作流实例的审核节点 | 写入成功（设计第 728-729 行明确允许审核实例不同于成果原实例） |
| AI 审核，有合法来源节点 | 写入成功 |
| 同工作区跨项目：成果/项目 A + 来源实例 B（同时带来源节点） | 被 `fk_review_records_instance_project_workspace` 拒绝 |
| 同工作区跨项目：实例 A + 来源节点属于项目 B | 被 `fk_review_records_step_run_instance_workspace` 拒绝 |
| 同项目不同工作流实例：实例 A + 来源节点属于实例 B | 被 `fk_review_records_step_run_instance_workspace` 拒绝 |
| 跨工作区成果版本 | 被 `fk_review_records_version_project_workspace` 拒绝 |
| 无来源节点但把审核记录的 `project_id` 写成其他项目 | 被 `fk_review_records_version_project_workspace` 拒绝 |
| 只填 `source_step_run_id`、不填 `workflow_instance_id` | 被 `ck_review_records_source_shape` 拒绝 |
| 只填 `workflow_instance_id`、不填 `source_step_run_id` | 被 `ck_review_records_source_shape` 拒绝 |
| `reviewer_kind='ai'` 且来源节点为空 | 被 `ck_review_records_ai_source` 拒绝 |
| 成果/项目 A + 跨工作区实例 C 和节点 C | 被 `fk_review_records_instance_project_workspace` 拒绝 |

由此确认不存在借用半组 NULL 绕过项目检查的路径。AI 审核不能使用无来源空值形式；人工和系统审核的无来源形式仍受成果三列外键保护，只能指向同一项目和同一工作区的成果。

**来源业务边界：** `workflow_instance_id` 表示“产生这次审核的节点执行所属实例”，并不要求等于成果的 `workflow_instance_id`（第 718、728 行）。同一项目内跨实例、跨选题的审核是被设计明确允许的，符合“独立审核流程”语义；它不符合“审核必须来自成果原流程实例”的业务解释。当前需求只要求项目级闭合，本项判定通过；若后续产品要求同选题或同实例，需要增加列和外键，不能依赖现有约束。

## 5. P1：成果不可变与版本链规则

### 5.1 `6D-3A` 与 `6D-3B` 的责任边界

正式设计第 647-655 行明确列出 `6D-3A` 只保证的内容：版本号不小于 1、同一逻辑成果版本号唯一、父版本属于同一工作区/选题/类型/逻辑键且不能等于自己、审核指向具体成果版本。文档同时明确：`6D-3A` 不通过触发器保证正文不可变，也不保证父版本必须是直接上一版。

第 657-698 行把不可变内容和“直接前驱”版本链作为 `6D-3B` 的服务验收项，并规定 `6D-3B` 只提供“创建成果版本”和“审核状态迁移”，不提供通用更新接口；更新白名单只有 `status` 和 `updated_at`。这与“`6D-3A` 只建表和约束、不建服务”的实施边界一致。

### 5.2 十项服务验收要求

| # | 正式设计要求 | 可执行位置 | 判断 |
| --- | --- | --- | --- |
| 1 | 成果内容创建后禁原地修改 | 第 5.6 节第 659、683、689 行：不提供通用更新接口，禁止内容字段更新，逐列测试 | 可执行 |
| 2 | 已审核成果禁原地修改 | 第 690 行：`submitted`、`accepted`、`rejected` 不改内容，`accepted`/`rejected` 不回 `draft` | 可执行 |
| 3 | 内容修改必须创建新版本 | 第 691 行：新行从 `draft` 开始，旧行正文不变 | 可执行 |
| 4 | 新版本属于同一 `artifact_type + artifact_key` | 第 692 行：固定逻辑成果四元组 | 可执行 |
| 5 | `parent_version_id` 指向同一逻辑成果上一版 | 第 663-665、693 行：数据库外键 + 服务读取最大版本行 | 可执行 |
| 6 | 版本号严格递增 | 第 694 行：只允许 `max(version) + 1` | 可执行 |
| 7 | 不允许跳过中间版本 | 第 695 行：`v1` 父空，`v>1` 父必须为 `v-1` | 可执行 |
| 8 | 不允许循环引用 | 第 696 行：数据库拒绝自引用；服务只指向当前最大版本，不回写父列 | 可执行（服务路径内） |
| 9 | 并发创建版本安全 | 第 661-668、697 行：项目锁后锁选题行，锁内算 `max + 1`，唯一约束兜底，冲突整笔回滚 | 可执行 |
| 10 | 审核记录始终指向具体版本 | 第 698 行：创建后不改 `artifact_version_id`，新版本不改写旧审核行 | 可执行 |

### 5.3 锁顺序、并发和锁粒度实测

按正式设计第 663、952 行模拟“项目行锁 -> 选题行锁 -> 读取 `max(version)` -> 插入新版本”：

- 两个并发请求为同一逻辑成果创建版本：第一个得到 `v1` 且父空，第二个等待后得到 `v2` 且父指向 `v1`；没有重复版本号或断链。
- 两个并发请求对同一 `submitted` 版本分别提交 `approve` 和 `request_changes`：第二个请求在条件更新处等待约 `0.554s`，更新行数为 `0` 并回滚，最终状态为 `accepted`，数据库只保留胜出的 `approve` 审核记录。
- 一个请求审核 `v1`、另一个请求创建 `v2` 时，两者可以并发完成：最终 `v1=accepted`、`v2=draft` 且父版本为 `v1`，没有数据覆盖。该行为符合“新版本始终从 `draft` 重新送审”的设计；若业务要求审核中禁止创建下一版本，需要另行增加产品规则。

**锁粒度问题：** `5.6` 第 663 行要求先锁项目，再锁 `content_ideas` 行；现有项目锁实现 `lock_project` 使用 `SELECT ... FOR UPDATE`（`apps/api/app/services/projects.py:66-78`）。独立 PostgreSQL 测试两个不同选题在同一项目下并发创建不同逻辑成果时，第二个请求等待约 `0.57s`。同一选题下不同 `artifact_type + artifact_key` 也会因选题行锁串行。该策略保证版本连续和归档互斥，但会产生不必要的并发阻塞，列为 P2 优化项，不阻塞 `6D-3A`。

### 5.4 数据库不变量边界复测

独立 PostgreSQL 验证与文档声明一致：

- 同一逻辑成果中 `v2` 指向 `v1` 成功；
- 直连 SQL 可以让 `v3` 指向 `v1`（数据库不强制直接前驱）；
- 父版本指向其他 `artifact_key` 被 `fk_artifact_versions_parent_logical_workspace` 拒绝；
- `parent_version_id = id` 被 `ck_artifact_versions_parent_not_self` 拒绝；
- 直连 SQL 更新 `body` 和 `title` 成功（数据库不保证内容不可变）。

因此 `6D-3A` 不会错误声称数据库已经保证内容不可变或父版本顺序；`6D-3B` 必须按十项服务规则和测试落实。

## 6. P1：`prompt_key` PostgreSQL CHECK 实测

### 6.1 约束与转义

正式设计第 250-256、465-471 行的 CHECK 为：

~~~sql
CONSTRAINT ck_workflow_steps_prompt_key CHECK (
  prompt_key IS NULL
  OR (
    char_length(prompt_key) <= 512
    AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$'
  )
)
~~~

在 PostgreSQL 16.16、`standard_conforming_strings = on` 下执行成功。`pg_get_constraintdef` 保存并返回的正则中，点号前为一个反斜杠（`\.`），与正式设计一致；若把 SQL 字面写成双反斜杠，正则匹配的是反斜杠加任意字符，实测 `prompts/../secret.md` 不匹配该错误表达式。

### 6.2 样例执行结果

对 `workflow_steps` 执行 8 个合法样例，全部成功：

- `NULL`；
- `prompts/writer.md`、`prompts/writer/script.md`、`prompts/a/b/c.txt`；
- `prompts/writer/script-v2.md`、`prompts/role_1/prompt.md`、`prompts/9.md`；
- `prompts/` 后接 501 个 `a` 再接 `.md`，总长度恰好 512。

对 37 个非法样例执行插入，全部被 `ck_workflow_steps_prompt_key` 拒绝，覆盖：

- 空字符串、`prompts`、`prompts/`、缺少扩展名、仅点号；
- `..`、嵌套 `../..`、`%2e%2e` 编码路径、单独的 `.`；
- 反斜杠路径、绝对路径、盘符路径、`./prompts/...`、`//prompts/...`；
- 双斜杠空路径段、以斜杠结尾；
- `other/ok.md` 等其他根目录；
- 大写目录/扩展名、`.json`、`.md` 后接多余路径、文件名中额外点号；
- 首尾空白、内部空格、以 `-` 或 `_` 开头的段；
- 总长度 513；
- 末尾换行、CRLF 换行、路径内部换行。

另在 `workflow_step_runs` 上验证：合法 `prompts/writer.md` 成功；`prompts/../secret.md` 被 `ck_workflow_step_runs_prompt_key` 拒绝。

### 6.3 符号链接边界

数据库 `CHECK` 无法读取文件系统。正式设计第 273 行已明确将符号链接和根目录约束交给 `6D-3B` 服务：对原始字符串执行同一路径规则，不做先 URL 解码再校验，打开文件时把路径限制在固定 `prompts/` 根目录并拒绝解析后逃出根目录。文档没有错误声称 CHECK 能解决符号链接问题，本项通过。实现提示词加载器时还应采用无 TOCTOU 的打开方式或等价校验，列为 P2 安全实现细节。

## 7. 额外风险分类

### P0

**无。** 未发现阻止 `6D-3A` 的数据库结构、复合外键、唯一约束、CHECK 或迁移顺序问题。

### P1（不阻塞 `6D-3A`，须在对应服务阶段关闭）

| 编号 | 风险 | 证据与影响 | 处理阶段 |
| --- | --- | --- | --- |
| P1-A | 实例状态汇总与取消传播尚未形成算法 | 正式设计第 874、907、1021 行明确说明“实例何时汇总为 `succeeded/failed`、取消实例时如何终态化活动节点”尚未定义。数据库也不阻止实例终态与活动子尝试不一致。 | 执行服务实现前必须补齐算法、锁顺序和并发测试；不影响 `6D-3A` 建表。 |
| P1-B | 已归档项目/选题禁止新写入尚未写成明确规则 | 第 1021 行只说数据库不能跨行保证、执行服务实现前需补规则和测试；未明确给出服务守卫和测试。独立 PostgreSQL 验证表明在 `projects.status='archived'` 下仍可插入 `content_ideas`，在 `content_ideas.status='archived'` 下仍可插入 `artifact_versions`。 | `6D-3B` 或其他写服务实现前必须冻结并测试“先锁父行、检查未归档、再写入”。 |
| P1-C | 旧 `workflow_step_runs` 终态回退不是数据库不变量 | 第 514、919 行明确由服务守卫。实测无其他活动行时直连 SQL 可将 `failed` 改回 `running`；只有部分唯一索引在已有活动行时拒绝。 | 执行服务必须用行锁、条件更新和终态检查测试保证；`6D-3A` 不得宣称数据库已保证。 |

### P2（非阻塞优化或说明性事项）

| 编号 | 事项 | 实测或文档证据 | 判断 |
| --- | --- | --- | --- |
| P2-1 | 冗余索引 | PostgreSQL 目录确认 3 个显式普通索引与同列唯一约束索引重复：`ix_workflow_definitions_workspace_slug_version`、`ix_workflow_steps_definition_position`、`ix_artifact_versions_logical_version`；另有 6 个未被外键引用的 `(id, workspace_id)` 唯一约束（`content_ideas`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`）。 | 增加写放大和存储，不影响正确性；本轮不扩大整改。 |
| P2-2 | 锁粒度过粗 | `lock_project` 使用 `FOR UPDATE`（`apps/api/app/services/projects.py:66-78`）；实测同一项目下不同选题并发创建成果时第二个请求等待约 `0.57s`。同一选题下不同逻辑成果也因选题行锁串行。 | 正确性安全，属于吞吐优化；后续可评估项目级共享锁或更细粒度版本分配锁。 |
| P2-3 | 未记录哪条审核记录触发成果状态迁移 | 正式设计第 735、814、1019 行明确不保存显式因果指针；多审核记录并存时只能依赖服务事务与日志判断。 | 当前首版可接受；如审计要求数据库直接还原因果链，再增加字段。 |
| P2-4 | 审核来源可跨工作流实例、跨选题（同项目内） | 正式设计第 728-729 行明确允许，PostgreSQL 也允许同项目其他实例来源。 | 与“审核节点”语义和项目级闭合一致；若业务要求同选题/同实例，需另行决策。 |
| P2-5 | 已发布模板的不可变边界需补充结构性变更测试 | 第 5.2 节第 198-203 行已规定仅 `draft` 可改、`published` 仅可归档，并列出了更新测试；未明确列出向 `published` 定义插入/删除步骤、删除已发布定义以及 `published -> draft` 回退的拒绝测试。实测数据库允许这些直接 SQL 操作。 | 服务契约主体已明确；建议在 `6D-3B` 测试清单补齐，非 `6D-3A` 阻塞。 |
| P2-6 | `6D-3B` 范围措辞存在局部歧义 | 第 5.2 节第 203 行把已发布模板不可变交给 `6D-3B`；第 5.6 节第 659 行又写“`6D-3B` 只提供创建成果版本和审核状态迁移”。结合小节标题可理解为仅针对成果服务，但建议明确是否将模板服务纳入 `6D-3B`。 | 不影响 `6D-3A`；实现前澄清即可。 |
| P2-7 | 符号链接检查实现需防 TOCTOU | 第 5.3 节第 273 行明确 CHECK 不负责文件系统；服务需在打开文件时约束根目录。 | 数据库设计通过；加载器实现采用安全打开方式即可。 |

## 8. 允许延后到 `6D-3B` 或后续执行服务的事项

下列事项不进入 `6D-3A`，但必须在对应服务实现和验收前关闭：

1. 成果内容不可变、父版本必须为直接前驱、调用链和版本并发测试（正式设计第 5.6 节第 659-698 行）。
2. 成果状态条件更新、审核记录与状态迁移同事务、并发审核冲突回滚及版本与审核重叠测试（第 670-681 行）。
3. 已发布工作流定义和步骤的不可变服务守卫与测试，包括对步骤增删、定义删除和状态回退的拒绝（第 5.2 节第 198-203 行，补充 P2-5）。
4. `prompt_key` 在文件加载层的根目录限制、原始字符串校验和符号链接逃逸拒绝（第 5.3 节第 273 行）。
5. 已归档项目或选题禁止新写入的明确规则、锁顺序和测试（P1-B）。
6. 实例状态汇总、取消传播和活动子尝试终态化的完整算法与测试（P1-A，属于后续执行服务；若 `6D-3B` 承接实例写入，则必须先补）。
7. 是否需要在数据库中显式记录“触发状态迁移的审核记录”（P2-3）。
8. 冗余索引清理、项目级锁粒度优化（P2-1、P2-2）。

## 9. `6D-3A` 最终实施范围

`6D-3A` 可以且只应包括：

1. 一条新的 Alembic 迁移，`down_revision = e6b14c9f2a73`，不修改 `a2b4954af564` 和 `e6b14c9f2a73`（正式设计第 958、970 行）。
2. 按第 12 节顺序创建七张新表：
   - `content_ideas`
   - `workflow_definitions`
   - `workflow_steps`
   - `workflow_instances`
   - `workflow_step_runs`
   - `artifact_versions`
   - `review_records`
3. 为现有 `assets` 仅增加 `uq_assets_id_project_workspace UNIQUE (id, project_id, workspace_id)`（第 90-109、948、959 行）。独立 PostgreSQL 验证升级后 `assets` 索引集合为：`assets_pkey`、`ix_assets_workspace_project_created_at`、新增的 `uq_assets_id_project_workspace`、原有 `uq_assets_project_logical_version`、`uq_assets_task_logical_version`、`uq_assets_workspace_storage_path`；未修改现有主键、列、检查约束、外键和归档语义。
4. 与迁移一致的 SQLAlchemy 模型和关系。
5. 迁移测试：旧五张表约束和索引名称保留；七张新表、全部复合外键、目标唯一约束、部分唯一索引、`prompt_key` 正反样例、同工作区跨项目审核来源拒绝、来源为空审核可插入、并发活动尝试唯一、升级和降级顺序。

明确不包括：

- 路由、业务服务、页面、工作流执行引擎、模型调用；
- 修改现有五张表的列、主键、状态机或索引；
- 第八张表、`users`、`workspace_members`、`workflow_instance_video_tasks`、`ai_invocations`、供应商配置；
- 触发器、RLS、n8n JSON 入表、Redis/Celery、种子数据。

## 10. 是否正式批准进入 `6D-3A`

**正式批准进入 `6D-3A` 数据库实现。**

批准范围严格限第 9 节：七张新表、`assets` 的非破坏性唯一约束、对应模型和迁移测试。该批准不包含 `6D-3B` 服务、执行服务或模型调用，也不代表数据库已经保证成果内容不可变、父版本直接前驱、实例终态汇总、取消传播或已归档父级禁写。这些规则必须在对应服务实现前按第 8 节完成并验收。

## 11. 审查环境与 Git 复核

- 验证环境：独立临时 PostgreSQL 16.16 容器，仅连接该容器的临时验证库；先真实执行项目迁移至 `e6b14c9f2a73`，再执行正式设计 DDL 和测试。
- 清理结果：临时容器已验证不存在，临时数据库已删除；未连接或修改项目数据库。
- Git 基线：`f5c0b74ce55eafb769ca11c1e7d443caa0072098`，审查过程中未切换基线、未提交 Git。
- 变更范围：审查开始时 `docs/architecture/` 下三份输入文档已处于未跟踪状态；本轮只新增本报告 `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md`。业务代码、SQLAlchemy Models、Alembic migrations、测试、项目数据库和既有审查报告均未修改。

