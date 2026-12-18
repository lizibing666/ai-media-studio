# 6D-3 架构盘点独立审查报告

审查基线：`f5c0b74ce55eafb769ca11c1e7d443caa0072098`  
审查对象：`docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md`  
审查日期：2026-12-18

## 1. 总体结论

**总体结论：有条件通过。**

原报告对现有五张业务表、主要关系、状态机和请求级事务的描述总体准确，方向上也正确地把内容生产与成片任务 `VideoTask` 分开。七类核心实体的拆分基本合理，不需要推倒重来。

但原报告存在会影响物理表结构、历史可追溯性和多租户完整性的设计缺口，**不能按当前文字直接转成 SQLAlchemy 模型和 Alembic 迁移**。尤其是：

1. 报告同时写成“六张表”和“七张表”，且使用的表名与审查目标不一致。
2. `VideoTask` 关联在“实例”和“选题”之间自相矛盾，单个 `video_task_id` 也无法表达多个成片任务。
3. 成果表没有成果类型和稳定逻辑成果键，无法区分选题、研究报告、脚本、分镜和配音稿，`(topic_id, version)` 也不能为同一选题下的多种成果独立编版本。
4. 工作流模板没有版本化，实例直接引用可能被修改的模板步骤，历史实例会失真。
5. 新表之间的复合外键闭合不完整：实例与选题/项目、节点执行与模板/步骤、成果与来源节点之间缺少足够的复合约束。
6. 原报告既要求成果通过复合外键引用 `assets`，又要求不改动旧表索引；但现有 `assets` 没有可供复合外键引用的 `(id, workspace_id)` 或 `(id, project_id, workspace_id)` 唯一约束，这两个要求不能同时成立。
7. 节点执行缺少明确的状态、触发方式、时间检查、幂等键和重复执行防护。
8. 审核记录与成果状态存在双重来源，缺少审核者类型、自动审核来源和并发一致性规则。
9. 未定义模型调用与数据库事务的边界，后续接入模型时容易长时间持锁。

**6D-3A 准入结论：当前不允许直接进入 6D-3A 开发。** 先按本报告第 10、12 节修正原架构报告，并完成一次针对性复核，再开始模型和迁移实现。

## 2. 审查证据

本次审查以真实代码和迁移为准，不只依据架构报告：

- SQLAlchemy 模型：`apps/api/app/models/workspace.py`、`project.py`、`video_task.py`、`task_execution.py`、`asset.py`、`common.py`。
- Alembic 迁移：`apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py`、`e6b14c9f2a73_add_asset_status.py`。
- Service 与事务：`apps/api/app/services/projects.py`、`video_tasks.py`、`executions.py`、`assets.py`、`apps/api/app/db/session.py`、`apps/api/app/api/deps.py`。
- API 与 Schema：`apps/api/app/api/v1/`、`apps/api/app/schemas/`。
- 设计文档：`docs/DATABASE_DESIGN.md`、`docs/TECHNICAL_ARCHITECTURE.md`、`docs/DEVELOPMENT_PLAN.md`。
- 提示词和工作流目录：`prompts/`、`agents/`、`workflows/n8n/`，目前均只有占位文件。
- 只读数据库修订检查：在 `apps/api` 执行 `.venv/bin/alembic current`，结果为 `e6b14c9f2a73 (head)`。

## 3. 原报告准确性评价

### 3.1 与实际代码一致的结论

以下结论经代码核对成立：

- 当前库有 `workspaces`、`projects`、`video_tasks`、`task_executions`、`assets` 五张业务表。模型和迁移一致，当前 head 为 `e6b14c9f2a73`。
- 项目、视频任务、执行和素材使用 `workspace_id` 与复合外键防止跨工作区拼接。见 `projects.py:31-47`、`video_task.py:34-56`、`task_execution.py:73-105`、`asset.py:42-68`。
- `VideoTask` 状态为 `draft/queued/running/succeeded/failed/cancelled`，`assignee_role` 为五类工种；执行记录有五类状态、三条不可回退的终态规则、时间形状检查、活动执行部分唯一索引和递增的 `attempt_number`。见 `video_task.py:47-56`、`task_execution.py:79-112`。
- 任务执行创建会先将任务改为 `queued`，执行流转与任务状态更新处于同一请求事务。见 `executions.py:212-246`、`executions.py:249-290`、`session.py:25-34`。
- 素材必须属于项目，`video_task_id` 和 `task_execution_id` 可空；执行产物必须同时绑定任务；执行产物不能解除任务关联；版本在项目或任务范围按 `kind + logical_name` 递增。见 `asset.py:42-109`、`assets.py:114-164`、`assets.py:255-296`。
- 当前请求依赖使用 `slug = local` 的本地工作区，尚无用户、登录、授权或行级安全。见 `bootstrap/local_workspace.py:38-57`、`api/deps.py:13-39`。
- API Schema 的状态 Literal 与数据库状态 CHECK 保持一致：项目、视频任务、执行记录和素材均一一定义；写请求 Schema 使用 `extra="forbid"` 拒绝未知字段，路由将 `workspace_id` 从本地依赖注入。见 `apps/api/app/schemas/*.py`、`api/deps.py:13-39`。
- `Settings` 尚未声明模型环境变量；`docs/TECHNICAL_ARCHITECTURE.md:48` 中“尚未建表”的描述确实已经过时。

### 3.2 发现的不一致和缺口

| 位置 | 问题 | 影响 |
| --- | --- | --- |
| 原报告第 214、296 行 | 一处写“只增加下面六张表”，另一处写“新增第 4 节的七张表”，实际列出了七张 | 正式架构文档不能存在表数量矛盾 |
| 原报告第 158、229、238-240 行 | 第 3 节说工作流实例可选记录 `video_task_id`，第 4 节却把字段放在选题表上，ER 图也画选题到视频任务 | 关联主体和基数都不明确；单字段只能表达最多一个任务 |
| 原报告第 242-246 行 | `workflow_templates` 没有版本号，也没有发布后不可修改的规则 | 修改模板步骤后，历史实例通过 `template_step_id` 读到的语义会被改写 |
| 原报告第 254-258 行 | 实例包含 `project_id` 和 `topic_id`，但只要求“同工作区”，未明确通过复合外键保证选题属于同一个项目 | 同一工作区内可把一个项目的实例接到另一个项目的选题 |
| 原报告第 260-267 行 | 节点执行未列出 `status`、`trigger` 的允许取值，无时间 CHECK、无幂等键；活动唯一索引限定为“同一实例一条活动节点” | 无法直接编写迁移，也无法防止重复请求或完成后的重复执行；还会阻止未来并行节点 |
| 原报告第 269-275 行 | 成果表只有 `topic_id`、`version`，没有 `artifact_type` 和逻辑成果键；`(topic_id, version)` 把同一选题下所有成果混为一个版本序列 | 无法区分研究报告、脚本、分镜、配音稿，也无法追踪某一个逻辑成果的版本链 |
| 原报告第 277-283 行 | 审核表没有审核者类型、角色、自动审核来源；同时写审核和成果两处状态，却未规定事务更新规则 | 人工审核、AI 自动审核和多 Agent 审核无法区分，状态可能不一致 |
| 原报告第 214、309、313、322 行 | 声明不改旧五张表的索引和约束，同时要求新成果表通过复合外键引用 `assets` | `assets` 当前只有主键 `id`，没有 `(id, workspace_id)` 或 `(id, project_id, workspace_id)` 唯一约束，复合外键无法创建 |
| 原报告第 81 行 | 对任务状态机的描述漏掉了 `failed -> cancelled`；实际 `archive_task` 允许 `failed` 归档（`video_tasks.py:14,170-173`） | 属于文档准确性问题，应补齐，不能把已实现的归档状态机写成不存在的规则 |
| 原报告第 343-347 行 | 只说明“节点状态在同一事务里更新”和“调用由一次请求完成”，没有区分短事务领取、外部模型调用、结果落库 | 后续模型调用若放在数据库事务和行锁内，会造成长事务、死锁和故障后状态不清 |

### 3.3 实际代码中需要特别说明的现状

`assets` 表的约束见 `apps/api/app/models/asset.py:39-116`：它有三个带 `workspace_id` 的复合外键，但没有 `UniqueConstraint("id", "workspace_id")` 或 `UniqueConstraint("id", "project_id", "workspace_id")`。现有 `projects`、`video_tasks`、`task_executions` 都专门为下游复合外键提供了 `(id, workspace_id)` 或三列唯一约束，`assets` 缺少对应扩展点。新设计要么允许在 6D-3A 增加一个非破坏性唯一索引，要么放弃数据库层对成果到素材的跨工作区复合约束；后者不满足本项目的多租户隔离原则，因此应选择前者。

## 4. 重点架构决策 A–I

### A. 内容生产任务是否应独立于 VideoTask

**应当独立。** `VideoTask` 已经绑定成片任务状态机、`task_executions` 活动唯一索引、任务归档和媒体素材规则。把研究、策划、写作、审核塞进 `video_tasks` 会破坏这些已验收约束。内容生产使用独立模型和 `workflow_step_runs`；需要成片时再通过后续明确的视频交接关系引用 `VideoTask`，不改写 `video_tasks.status`。

### B. 一个 WorkflowInstance 是否允许关联多个 VideoTask

**领域上应允许一对多或多对多，不应把 `video_task_id` 写成 `content_ideas` 或 `workflow_instances` 上的单个可空列。** 一个选题可以产生长视频、短视频或多个平台版本，而一次内容流程也可能只产出文稿或产出多个成片任务。

6D-3A 当前只建设内容生产数据层，尚无成片交接接口，因此**建议从七张表中移除 `video_task_id`**。等视频交接进入 6D-3B/6D-3C/6D-3D 时，如果确实要追踪流程到成片任务的关系，再增加独立的关联表 `workflow_instance_video_tasks`：至少包含 `workspace_id`、`workflow_instance_id`、`video_task_id`、`role` 和创建时间，使用联合唯一约束和双向复合外键。不要用现有 `video_tasks` 增加反向 FK 的方式破坏旧表结构。

### C. ArtifactVersion 如何区分五类成果

**给成果版本增加必填的 `artifact_type`，并增加稳定的逻辑成果键 `artifact_key`，二者共同界定版本序列。** 建议首版允许值：

- `topic_brief`：版本化的选题方案/说明。稳定的选题实体仍由 `content_ideas` 保存。
- `research_report`：研究报告。
- `script`：脚本。
- `storyboard`：分镜。
- `voiceover_script`：配音稿。

不能用步骤角色推断成果类型，因为同一 `writer` 或 `planner` 可以产出多种成果，人工直接保存的版本也没有 `step_run_id`。同一选题可以同时有 `script/main` 和 `script/short-01`，因此版本唯一键应为 `(workspace_id, content_idea_id, artifact_type, artifact_key, version)`，不能是 `(topic_id, version)`。

### D. 审核通过后能否继续修改原成果

**不能修改已审核通过版本的内容。** 任何标题、正文、格式、文件关联、类型或来源变化，都应插入 `version + 1` 的新行，并用 `parent_version_id` 指向旧版本。旧版本的 `accepted` 状态永久保留，最新通过的版本按同一逻辑成果的最新 `version` 查询。

严格建议所有成果版本的内容与来源字段在插入后不可变；仅 `status` 和 `updated_at` 可在审核流中按规则更新。若产品希望“草稿可反复直接修改”，也必须明确只有 `draft` 可原地改，而一旦进入审核或通过就不可再改；本审查推荐更严格的“每次内容修改都生成新版本”，这样版本历史没有例外。

### E. 节点重试是否生成新的执行记录

**是。** 重试必须新增 `workflow_step_runs` 行，`attempt_number` 递增，旧尝试保持终态不变。这与现有 `task_executions` 的规则一致，见 `executions.py:212-246`、`executions.py:249-290`。不要覆盖旧的失败记录，否则无法还原失败原因、耗时和保留下来的部分产物。

### F. 如何防止同一节点被重复执行而产生重复成果

需要三层共同约束：

1. **活动尝试唯一**：部分唯一索引 `(workspace_id, workflow_instance_id, workflow_step_id) WHERE status IN ('pending', 'running')`，保证同一节点的同一实例最多一条活动尝试。不要限制整个实例只能有一条活动节点，否则未来并行节点会受限。
2. **请求幂等键**：`workflow_step_runs.idempotency_key` 必填，并有唯一约束 `(workspace_id, workflow_instance_id, workflow_step_id, idempotency_key)`。重复提交同一执行请求时返回已有尝试，不新增行。
3. **完成态守卫**：服务在锁住实例和节点执行后，只有 `running` 才能写入成功结果；成果版本、节点成功和实例状态在同一事务提交。第二个并发完成者看到终态后必须拒绝写入。成果版本自身再由 `(workspace_id, content_idea_id, artifact_type, artifact_key, version)` 唯一约束防止重复版本。

创建新尝试前还要锁住实例并检查节点状态：已成功的节点只能通过显式的重跑操作创建新尝试，不能因为客户端换了幂等键就再次执行并生成重复成果。显式重试应使用新的 `attempt_number` 和新的幂等键；只有业务明确选择重跑时才允许产生新成果版本。

### G. 工作流实例与节点执行记录如何保证状态一致

数据库的 CHECK 只能检查单行，不能自动保证父子表状态一致；在本项目“不建触发器”的前提下，应由服务层事务和数据库约束共同保证：

- 子节点执行通过复合外键绑定到具体实例、具体模板版本和步骤；
- 创建第一条节点尝试时，锁住实例并将 `draft` 改为 `running`；
- 节点进入终态时，锁住实例，在同一个事务内同步判断实例是继续保持 `running`，还是进入 `succeeded`、`failed` 或 `cancelled`；
- 实例状态只能在与其当前状态匹配的迁移上改变，终态和历史记录不可被任意改写；
- 为这些状态迁移编写服务级集成测试和并发测试，不能只依赖数据库 CHECK。

`workflow_instances.status` 只表示编排过程，不表示内容审核结论。人工审批是否通过属于 `review_records` 和成果版本状态，不应把工作流实例改成 `approved`。

### H. 当前是否应建设独立模型供应商数据库表

**不应。** 当前没有模型适配层，也没有多供应商运行时配置需求；把供应商配置和密钥放入数据库会违反项目“密钥不入库”的原则。继续使用根目录 `.env`，由统一适配层读取，并在代码中对提供方和模型做抽象。

后续进入模型接入阶段时，新增的是调用审计表 `ai_invocations`，而不是供应商配置表。该表只保存 `provider`、`model_name`、用途、请求号、状态、耗时、token/用量、结果摘要和关联的 `workflow_step_run_id`，不得保存 API Key、完整请求体中的敏感信息或连接串。这样才能支持 GPT、DeepSeek 和其他供应商切换。

### I. 如何预留人工审批、自动审批和后续多 Agent 协作

- `workflow_steps` 增加 `executor_kind`，取值至少为 `manual`、`agent`、`system`，当前默认 `manual`；不提前引入 `agent_profiles` 表。
- `workflow_step_runs.trigger` 至少区分 `manual`、`retry`、`automated`；`external_ref` 留给 n8n 或其他外部运行号。
- `review_records` 增加 `reviewer_kind`（`human`、`ai`、`system`）、`reviewer_role`、可空的 `reviewer_ref` 和可空的 `source_step_run_id`。当前本地人工审核可使用 `human + local`；AI 审核使用 `ai` 并指向执行它的节点。未来有登录后，再通过迁移增加 `reviewer_user_id` 外键。
- 审核表保持追加式写入，不覆盖旧审核。允许多个审核者和多个 Agent 在同一成果版本上追加意见；最终采纳策略以后再单独建模，不要现在提前做审批策略表。
- 工作流定义只保存稳定步骤和提示词路径，不保存某家模型的调用细节；模型提供方和模型名留在适配层调用记录中。
- 后续多 Agent 并行只扩展到步骤级约束：同一节点不允许并发，不同节点允许并行；如果需要 DAG 依赖，再为步骤增加依赖关系，不在 6D-3A 过早做图引擎。

## 5. 七张表逐一审查

七张表分别承担选题实体、工作流定义、步骤定义、流程实例、节点尝试、成果版本和审核历史七种不同生命周期，**建议全部保留，不合并、不删除**。当前不做第八张表：视频任务关联延后再建，用户、Agent 配置和模型调用审计也不属于 6D-3A。

### 5.1 `content_ideas`（原报告 `content_topics`）

**结论：保留。**

- **核心职责**：保存项目内的稳定选题/创意实体，是后续工作流实例和成果版本的内容主题容器。它不是某一次工作流执行，也不是某个具体版本。
- **建议字段**：`id`、`workspace_id`、`project_id`、`title`、`brief`、`status`、`created_at`、`updated_at`。`status` 取 `draft/active/archived`。建议首版不包含 `video_task_id`。
- **主键与外键**：UUID 主键 `id`；`(project_id, workspace_id) -> projects(id, workspace_id)`，`ON DELETE RESTRICT`。该复合外键同时保证项目和 `workspace_id` 存在且匹配，不需要再重复单列外键。
- **唯一约束**：`UNIQUE (id, workspace_id)`；为下游复合外键提供 `UNIQUE (id, project_id, workspace_id)`。不建议对 `title` 做唯一约束，选题名称允许重复。
- **普通索引**：`(workspace_id, project_id, status, created_at DESC)`。
- **与现有表关系**：项目一对多选题；选题一对多工作流实例和成果版本。选题是一个逻辑实体，不是文件；文件仍由 `assets` 管理。
- **多租户隔离**：`workspace_id NOT NULL`；项目和选题必须同工作区，下游实例通过 `(content_idea_id, project_id, workspace_id)` 同时校验项目归属。
- **潜在风险**：项目归档后仍可在数据库层插入选题，必须在服务层复用项目锁和归档校验；旧报告的单 `video_task_id` 会错误限制一个选题只能关联一个成片任务，应删除。

### 5.2 `workflow_definitions`（原报告 `workflow_templates`）

**结论：保留，但必须版本化。**

- **核心职责**：定义可复用的内容工作流版本，例如“选题研究到脚本审核”的流程。一个 `workflow_definition` 行代表某个工作区中某个 slug 的某一具体版本。
- **建议字段**：`id`、`workspace_id`、`slug`、`version`、`title`、`description`、`status`、`created_at`、`updated_at`。`version > 0`；`status` 取 `draft/published/archived`。
- **主键与外键**：UUID 主键 `id`；`workspace_id -> workspaces(id)`，`ON DELETE RESTRICT`。
- **唯一约束**：`UNIQUE (workspace_id, slug, version)`；`UNIQUE (id, workspace_id)`。可选增加部分唯一索引：同一工作区同一 `slug` 只允许一条 `status = 'published'` 的定义。
- **普通索引**：`(workspace_id, slug, version DESC)`、`(workspace_id, status)`。
- **与现有表关系**：不直接与 `VideoTask` 绑定；一个定义版本有一组有序步骤，多个实例引用同一精确版本。
- **多租户隔离**：`workspace_id NOT NULL`，所有 slug/版本唯一性都以工作区开头。不同工作区可以使用相同 slug。
- **潜在风险**：必须规定 `published` 的定义和步骤不可原地修改；编辑时创建新的 `version` 行。否则历史实例引用的步骤会被改写，无法还原当时的工作流。原报告第 244-246 行的 `active/archived` 方案不足以防止这一点。

### 5.3 `workflow_steps`（原报告 `workflow_template_steps`）

**结论：保留。**

- **核心职责**：保存某个工作流定义版本的有序步骤，描述顺序、工种、稳定步骤键、执行者类型和提示词路径。
- **建议字段**：`id`、`workspace_id`、`workflow_definition_id`、`position`、`step_key`、`title`、`role`、`executor_kind`、`prompt_key`、`created_at`、`updated_at`。`position > 0`；`step_key` 非空且不含路径分隔符；`role` 沿用现有 `media/research/planner/writer/reviewer`；`executor_kind` 取 `manual/agent/system`，默认 `manual`；`prompt_key` 可空，但非空时必须是 `prompts/` 下的相对路径。
- **主键与外键**：UUID 主键 `id`；`(workflow_definition_id, workspace_id) -> workflow_definitions(id, workspace_id)`，`ON DELETE RESTRICT`。
- **唯一约束**：`UNIQUE (workspace_id, workflow_definition_id, position)`；`UNIQUE (workspace_id, workflow_definition_id, step_key)`；`UNIQUE (id, workspace_id)`；`UNIQUE (id, workflow_definition_id, workspace_id)`，供节点执行表同时校验“步骤属于哪个定义”。
- **普通索引**：`(workspace_id, workflow_definition_id, position)`。
- **与现有表关系**：仅属于工作流定义版本；不新建 `agent_profiles` 或 `prompt_templates`，不把 n8n JSON 写入步骤表。
- **多租户隔离**：`workspace_id NOT NULL`；定义外键包含工作区，禁止跨工作区引用模板。
- **潜在风险**：只依赖 `position` 不足以提供稳定业务标识；增加 `step_key`，让重排、日志、幂等和未来扩展不依赖易变的位置号。功能变化时应新建定义版本，而不是修改旧步骤。

### 5.4 `workflow_instances`（原报告 `workflow_runs`）

**结论：保留。**

- **核心职责**：表示某个选题在某个工作流定义精确版本上的一次执行。它管理工作流编排状态，不管理成片任务状态，也不直接表达内容审核结论。
- **建议字段**：`id`、`workspace_id`、`project_id`、`content_idea_id`、`workflow_definition_id`、`status`、`started_at`、`finished_at`、`created_at`、`updated_at`。`status` 取 `draft/running/succeeded/failed/cancelled`。
- **主键与外键**：UUID 主键 `id`；`(project_id, workspace_id) -> projects(id, workspace_id)`；`(content_idea_id, project_id, workspace_id) -> content_ideas(id, project_id, workspace_id)`；`(workflow_definition_id, workspace_id) -> workflow_definitions(id, workspace_id)`。均使用 `RESTRICT`。
- **唯一约束/索引**：`UNIQUE (id, workspace_id)`；`UNIQUE (id, workflow_definition_id, workspace_id)`；`UNIQUE (id, content_idea_id, project_id, workspace_id)`。索引 `(workspace_id, project_id, status, created_at DESC)`、`(workspace_id, content_idea_id, status)`。
- **时间约束**：`draft` 时 `started_at/finished_at` 均为空；`running` 时 `started_at` 非空且 `finished_at` 为空；`succeeded/failed` 时两者均非空且 `finished_at >= started_at`；`cancelled` 时 `finished_at` 非空，且 `started_at` 非空时要求 `finished_at >= started_at`。
- **与现有表关系**：通过项目、选题、工作流定义关联；首版不直接保存 `video_task_id`。需要多个成片任务时，未来增加单独关联表。
- **多租户隔离**：所有外键均带 `workspace_id`，且选题外键同时带 `project_id`，不会把 A 项目实例绑定到 B 项目选题。
- **潜在风险**：状态与节点执行的一致性需要服务层保证；`succeeded` 只表示流程步骤执行完成，不表示内容审核通过。不要在实例上增加 `approved` 状态。

### 5.5 `workflow_step_runs`

**结论：保留。**

- **核心职责**：记录某个实例中某个步骤的一次实际尝试，承担状态、耗时、错误、提示词指纹、外部运行号和幂等控制。
- **建议字段**：`id`、`workspace_id`、`workflow_instance_id`、`workflow_definition_id`、`workflow_step_id`、`attempt_number`、`idempotency_key`（非空）、`status`、`trigger`、`started_at`、`finished_at`、`duration_ms`、`error_code`、`error_message`、`prompt_key`、`prompt_sha256`、`external_ref`、`created_at`、`updated_at`。
- **主键与外键**：UUID 主键 `id`；`(workflow_instance_id, workflow_definition_id, workspace_id) -> workflow_instances(id, workflow_definition_id, workspace_id)`；`(workflow_step_id, workflow_definition_id, workspace_id) -> workflow_steps(id, workflow_definition_id, workspace_id)`。两个复合外键共享 `workflow_definition_id`，阻止节点执行把模板 A 的实例和模板 B 的步骤拼在一起。
- **唯一约束**：`UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, attempt_number)`；`UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, idempotency_key)`；`UNIQUE (id, workspace_id)`；`UNIQUE (id, workflow_instance_id, workspace_id)`，供成果版本校验来源。
- **普通及部分索引**：`(workspace_id, workflow_instance_id, created_at DESC)`、`(workspace_id, status, started_at DESC)`；部分唯一索引 `(workspace_id, workflow_instance_id, workflow_step_id) WHERE status IN ('pending', 'running')`。
- **检查约束**：`attempt_number > 0`；`status IN ('pending','running','succeeded','failed','cancelled')`；`trigger IN ('manual','retry','automated')`；时间形状沿用 `task_executions` 的规则：`pending` 全空，`running` 只有 `started_at`，`succeeded/failed` 三者齐全，`cancelled` 必须有 `finished_at` 并按是否启动决定其余字段；`duration_ms >= 0`；`prompt_sha256` 为 64 位十六进制或空。
- **与现有表关系**：不写入 `task_executions`；未来模型调用审计通过 `ai_invocations.workflow_step_run_id` 关联本表。`external_ref` 只保存 n8n 等外部运行号。
- **多租户隔离**：三层外键都包含 `workspace_id`，实例、定义、步骤必须属于同一工作区，且实例和步骤必须属于同一定义。
- **潜在风险**：原报告只约束整个实例一条活动节点，无法支持未来并行；应按“同实例同节点”约束。不要用 `attempt_number` 代替幂等键，`attempt_number` 表示第几次尝试，幂等键表示同一逻辑请求是否有重复提交。

### 5.6 `artifact_versions`（原报告 `content_revisions`）

**结论：保留，但必须重构字段和唯一约束。**

- **核心职责**：保存选题研究报告、脚本、分镜、配音稿等成果的不可变版本快照，并记录来源节点、来源工作流和文件附件。`content_ideas` 保存稳定选题实体，`artifact_type = 'topic_brief'` 保存该选题被流程输出后的版本化方案；两者职责不同，不构成重复实体。
- **建议字段**：`id`、`workspace_id`、`project_id`、`content_idea_id`、`workflow_instance_id`（可空）、`producing_step_run_id`（可空）、`artifact_type`、`artifact_key`、`version`、`title`、`content_format`（可空）、`body`（可空）、`content_sha256`（可空）、`asset_id`（可空）、`parent_version_id`（可空）、`status`、`created_at`、`updated_at`。
- **建议取值**：`artifact_type` 至少包含 `topic_brief`、`research_report`、`script`、`storyboard`、`voiceover_script`；`artifact_key` 非空且不含路径分隔符；`status` 为 `draft/submitted/accepted/rejected`；`content_format` 为 `markdown/plain_text/json`；`version > 0`；`body` 与 `asset_id` 至少一个非空；`body` 非空时要求 `content_format` 非空。
- **主键与外键**：UUID 主键 `id`；`(project_id, workspace_id) -> projects(id, workspace_id)`；`(content_idea_id, project_id, workspace_id) -> content_ideas(id, project_id, workspace_id)`；`(workflow_instance_id, content_idea_id, project_id, workspace_id) -> workflow_instances(id, content_idea_id, project_id, workspace_id)`；`(producing_step_run_id, workflow_instance_id, workspace_id) -> workflow_step_runs(id, workflow_instance_id, workspace_id)`；`(asset_id, project_id, workspace_id) -> assets(id, project_id, workspace_id)`。可空外键使用 `MATCH SIMPLE`。
- **素材外键前置条件**：要在 6D-3A 保持数据库级复合外键，必须给现有 `assets` 表增加非破坏性的唯一约束/唯一索引 `UNIQUE (id, project_id, workspace_id)`。这是原报告遗漏的迁移前置条件；它不改变素材列、语义或删除规则。
- **版本与父版本约束**：`UNIQUE (workspace_id, content_idea_id, artifact_type, artifact_key, version)`；`UNIQUE (id, workspace_id)`；`UNIQUE (id, content_idea_id, artifact_type, artifact_key, workspace_id)`；自关联外键 `(parent_version_id, content_idea_id, artifact_type, artifact_key, workspace_id) -> artifact_versions(id, content_idea_id, artifact_type, artifact_key, workspace_id)`，保证父版本属于同一逻辑成果和同一工作区。自关联外键不保证版本号严格连续，服务层仍应校验 `parent.version < version`。
- **普通索引**：`(workspace_id, content_idea_id, artifact_type, artifact_key, version DESC)`、`(workspace_id, status, updated_at DESC)`、`(workspace_id, project_id, created_at DESC)`。
- **关系与职责边界**：一个选题有多个逻辑成果键，每个逻辑成果键有版本序列；版本可由节点执行产生，也可由人工直接保存；审核记录指向具体版本。`assets` 只保存文件元数据，正文不写入 `storage_path`。
- **多租户隔离**：`workspace_id`、项目、选题、实例和素材外键全部联合校验，禁止跨工作区；同时通过 `project_id` 阻止同一工作区内跨项目挂接素材或工作流。
- **潜在风险**：项目要求首版不使用触发器，因此“内容字段不可变”必须由服务层更新白名单和测试保证，不能只靠普通 CHECK；`accepted` 版本绝不能再改 `body`、`asset_id`、`artifact_type`、`artifact_key`、`version`、来源字段或 `parent_version_id`。原报告的 `(topic_id, version)` 和缺少 `artifact_type` 必须废弃。

### 5.7 `review_records`（原报告 `content_reviews`）

**结论：保留。**

- **核心职责**：追加记录对某个成果版本的审核决定，支持人工审核、AI 自动审核和系统审核，不覆盖旧意见。
- **建议字段**：`id`、`workspace_id`、`artifact_version_id`、`decision`、`comment`、`reviewer_kind`、`reviewer_role`、`reviewer_ref`（可空）、`source_step_run_id`（可空）、`created_at`、`updated_at`。`decision` 取值首版用 `approve/request_changes`；`reviewer_kind` 取 `human/ai/system`；`request_changes` 要求非空 `comment`。
- **主键与外键**：UUID 主键 `id`；`(artifact_version_id, workspace_id) -> artifact_versions(id, workspace_id)`；`(source_step_run_id, workspace_id) -> workflow_step_runs(id, workspace_id)`，可空时 `MATCH SIMPLE`。
- **唯一约束**：`UNIQUE (id, workspace_id)`。**不要**对 `artifact_version_id` 做全局唯一，否则未来多审核者、多 Agent 对同一版本分别给出意见时会被数据库直接阻断。当前单审核者的“只能做一次最终决定”由服务层锁和状态机保证。
- **普通索引**：`(workspace_id, artifact_version_id, created_at DESC)`、`(workspace_id, reviewer_kind, created_at DESC)`。
- **与现有表关系**：审核记录只指向成果版本，必要时指向执行审核的节点；不再冗余保存 `topic_id`，项目、选题和成果类型都从 `artifact_version_id` 追出，避免重复字段不一致。当前不建 `users`；未来增加 `reviewer_user_id` 外键时，旧记录通过可空列兼容。
- **多租户隔离**：成果外键和来源节点外键都带 `workspace_id`，不能把 A 工作区的审核挂到 B 工作区的成果。
- **潜在风险**：`artifact_versions.status` 是当前审核状态，`review_records` 是决策历史，两者必须有清晰主从关系：审核记录追加写入，只有被规则认定为最终决定的记录才能在同一事务中更新成果状态；辅助 Agent 意见只留痕，不直接改状态。服务必须防止无权限或并发的第二次最终决定。不能把审核结论写入 `workflow_instances.status`。

## 6. ER 关系与多租户隔离审查

### 6.1 推荐的 ER 关系

```mermaid
erDiagram
  workspaces ||--o{ projects : scopes
  workspaces ||--o{ workflow_definitions : defines
  workspaces ||--o{ workflow_instances : scopes
  workspaces ||--o{ workflow_step_runs : scopes
  workspaces ||--o{ artifact_versions : scopes
  workspaces ||--o{ review_records : scopes

  projects ||--o{ content_ideas : contains
  projects ||--o{ workflow_instances : owns
  content_ideas ||--o{ workflow_instances : starts
  content_ideas ||--o{ artifact_versions : versions
  workflow_definitions ||--o{ workflow_steps : orders
  workflow_definitions ||--o{ workflow_instances : instantiates
  workflow_instances ||--o{ workflow_step_runs : attempts
  workflow_steps ||--o{ workflow_step_runs : defines
  workflow_instances ||--o{ artifact_versions : may_produce
  workflow_step_runs ||--o{ artifact_versions : may_produce
  artifact_versions ||--o{ review_records : receives
  artifact_versions }o--o| assets : may_attach
```

`VideoTask` 不放进 6D-3A 的核心 ER 图。它继续由现有项目、执行记录和素材表管理；未来需要把某个实例与多个成片任务关联时，再增加独立关联表，避免在当前表上强塞不准确的单值外键。

### 6.2 多租户和跨父记录完整性

结构级隔离应满足：

- 七张新表都有 `workspace_id NOT NULL`，主键为全局唯一 UUID，查询索引以 `workspace_id` 开头。
- 每个作为复合外键目标的父表都要提供恰好匹配的唯一键，例如 `(id, workspace_id)`、`(id, project_id, workspace_id)`、`(id, workflow_definition_id, workspace_id)`。原报告只写了“使用复合外键”，没有把这些父级唯一键列出来，不能直接生成可用迁移。
- `workflow_instances` 通过 `(content_idea_id, project_id, workspace_id)` 保证选题属于同一项目；仅检查工作区不够。
- `workflow_step_runs` 通过共享 `workflow_definition_id` 的两个复合外键，保证实例和步骤属于同一个工作流定义；否则同一工作区内可以把定义 A 的实例和定义 B 的步骤拼接。
- `artifact_versions` 通过实例、选题、项目和来源节点组成的复合外键，保证来源和产物属于同一工作区、同一项目、同一选题。
- 所有新外键使用 `ON DELETE RESTRICT`；归档只改变状态，不物理删除。

### 6.3 受控重复字段和循环依赖

推荐模型中存在三类受控重复字段，它们不是独立事实来源，而是为了数据库外键闭合和索引效率保留，并由复合外键保证不可漂移：

- `workflow_instances.project_id` 由 `content_idea_id` 所属项目决定；保留它便于按项目查询，并由 `(content_idea_id, project_id, workspace_id)` 复合外键防止项目不一致。
- `workflow_step_runs.workflow_definition_id` 同时出现在实例和步骤中；保留它是为了让实例外键和步骤外键共享同一定义 ID，阻止跨定义拼接。
- `artifact_versions.project_id` 和 `workflow_instance_id` 用于让成果同时闭合到项目、选题、实例和来源节点；普通索引可据此直接过滤，不必多次关联。

这几处重复值应在记录创建后不可变；修改它们应通过新建实例或新成果版本完成。表间依赖没有循环：定义→步骤、选题/定义→实例→节点执行→成果版本→审核记录；`artifact_versions.parent_version_id` 是同表自引用，不构成跨表循环依赖。

### 6.4 租户隔离的边界

上述约束解决的是“不能在数据库里把跨工作区的两行拼起来”，不能替代 SaaS 认证和授权。当前仍只有 `local` 工作区；未来引入登录后，还需要 `users`、`workspace_members`、请求中的工作区身份、服务层过滤和可选 RLS。报告把这一点列为后续工作是正确的。

## 7. 状态机与事务边界审查

### 7.1 状态边界

| 对象 | 应表达的含义 | 建议状态 | 边界 |
| --- | --- | --- | --- |
| `projects` | 内容容器 | `draft/active/archived` | 不表达工作流或审核 |
| `video_tasks` | 成片任务 | 现有 `draft/queued/running/succeeded/failed/cancelled` | 不改造成通用任务 |
| `task_executions` | 成片任务的一次尝试 | 现有 `pending/running/succeeded/failed/cancelled` | 终态不可回退 |
| `workflow_definitions` | 工作流定义的发布状态 | `draft/published/archived` | 发布后不可原地改 |
| `workflow_instances` | 一次内容流程编排 | `draft/running/succeeded/failed/cancelled` | 不表达内容是否审核通过 |
| `workflow_step_runs` | 某个节点的单次尝试 | `pending/running/succeeded/failed/cancelled` | 重试新增行，终态不可覆盖 |
| `artifact_versions` | 一个成果快照的编辑/审核生命周期 | `draft/submitted/accepted/rejected` | 内容不可变，修改生成新版本 |
| `review_records` | 对某个版本的审核决定 | 无独立流程状态，直接保存 `approve/request_changes` | 只追加，不覆盖 |

建议的工作流实例迁移：

- `draft -> running | cancelled`
- `running -> succeeded | failed | cancelled`
- `failed -> running` 仅在创建新的节点重试并明确恢复流程时允许
- `succeeded`、`cancelled` 为该实例终态；需要重新跑完整流程时新建实例，保留原实例历史。

节点执行迁移沿用现有 `task_executions`：

- `pending -> running | cancelled`
- `running -> succeeded | failed | cancelled`
- 三个终态不可变；重试插入 `attempt_number + 1` 的新行。

审核状态建议：

- 成果版本 `draft -> submitted -> accepted | rejected`。
- 进入 `submitted` 后，内容字段不可再修改；要求修改时生成新版本，重新提交。
- 通过的版本保持 `accepted`；后续修改产生更高版本，不修改旧版本的内容。
- 自动审批也必须走同一套审核记录和状态迁移，不能绕过 `review_records`。

### 7.2 事务边界

现有 `get_db` 在请求正常结束时提交、抛异常时回滚，见 `apps/api/app/db/session.py:25-34`。写服务通过 `flush()` 触发约束并在必要时回滚，见 `projects.py:43-51`、`executions.py:90-103`、`assets.py:479-489`。新表应保持相同模式，但要补齐以下边界：

1. **项目归档与新内容对象写入**：未来任何同时涉及项目和内容行的写操作，统一按“项目 → 选题 → 工作流实例 → 节点执行/成果版本”的顺序加锁，复用现有项目归档锁模式。
2. **节点状态与成果写入**：节点完成、成果版本插入、成果状态更新、工作流实例状态汇总必须在同一事务中完成，先锁父实例/节点行，再写入成果。
3. **审核决定与成果状态**：插入 `review_records` 与更新 `artifact_versions.status` 必须在同一事务完成；同一成果版本的最终决定不能靠两个独立请求各自修改。
4. **模型调用不得占用数据库事务或行锁**：未来 6D-3D 应分成三个阶段：短事务领取/创建 `running` 节点；事务外调用模型；短事务落库结果并流转状态。6D-3B 当前不调用模型，可以继续使用同步请求事务，但接口设计不要假设未来能在一个长事务里调用外部服务。
5. **失败恢复**：外部调用超时或服务崩溃后，`running` 节点可依据重试策略创建新尝试；不能把旧尝试改回 `pending`。

## 8. 版本管理与幂等设计审查

### 8.1 成果版本

原报告的 `content_revisions` 只能满足“单一文稿按选题编号”，不能满足内容生产全链路。必须改成逻辑成果键加版本快照模型：

- 选题主记录：`content_ideas`。
- 逻辑成果分组键：`artifact_type + artifact_key`。例如同一选题下的 `research_report/main`、`script/main`、`storyboard/main`、`voiceover_script/zh`。
- 快照：每个组合下的 `version = 1, 2, ...`。
- 来源：产物可以关联 `workflow_instance_id` 和 `producing_step_run_id`，也可以由人工直接保存而两者为空。
- 历史：`parent_version_id` 连接同一逻辑成果的上一版；旧版本永不覆盖。
- 审核：`review_records` 指向具体版本，不指向逻辑成果的整体，避免“审核了 v1 却误认为 v3 也通过”。

版本分配应在同一工作区、同一选题、同一逻辑成果的锁内计算 `max(version) + 1`，数据库唯一约束作为并发兜底。若并发冲突返回明确冲突错误，不能静默覆盖。

### 8.2 修订与审核通过后的规则

- 修改任何成果内容都生成新版本。
- 审核通过后，旧版本的 `body`、`asset_id`、`artifact_type`、`artifact_key`、`title` 和来源字段都不允许修改。
- 旧版本保持 `accepted`；新版本必须重新送审，不能继承旧版本的 `accepted` 状态。
- 如业务需要撤回某个通过版本，应另增一条审核记录并明确新的成果状态策略，不应物理删除或让无记录的状态突变。
- 在“不建触发器”的首版约束下，上述不可变性由服务层只暴露创建接口、禁止更新内容字段、并配并发与回归测试来保证。

### 8.3 幂等与重复执行

- 节点重试：新行 + 新 `attempt_number` + 新幂等键，旧行保持终态。
- 尝试号分配：在锁住工作流实例（必要时锁住该节点的历史尝试范围）后计算 `max(attempt_number) + 1`，由唯一约束兜底并发冲突。
- 重复提交同一节点执行：相同 `idempotency_key` 命中唯一约束，返回既有尝试，不写入第二条。
- 并发启动同一节点：部分唯一索引拒绝第二个活动尝试。
- 节点完成重复上报：锁住节点行后检查当前状态，非 `running` 直接拒绝，成果写入和节点完成同事务提交。
- 重复创建成果：版本唯一约束拒绝同一逻辑成果同一版本号；只有明确的新版本意图才能写入。
- 跨工作区重复：工作区前缀的唯一键和复合外键共同隔离，不依赖调用方在应用层自行拼接 UUID。

## 9. 未来 Agent 和模型扩展能力审查

现有架构方向正确，但原报告仅写了“后续按环境变量选择国内云端模型”和“未来 `ai_invocations`”，预留还不够具体。建议：

- 不在 6D-3A 建 `model_providers` 或 `ai_model_configs` 表，不存密钥。
- 在 `workflow_steps` 用 `executor_kind` 区分 `manual/agent/system`，在节点执行中用 `trigger` 区分 `manual/retry/automated`；这样未来的自动 Agent 可复用同一执行表。
- 在 6D-3D 新增 `ai_invocations`，记录 `provider`、`model_name`、调用目的、请求外部 ID、状态、延迟、token/用量和结果摘要，关联 `workflow_step_run_id`；不存 API Key。
- 提示词正文继续放 `prompts/`，节点执行保存 `prompt_key` 和 `prompt_sha256`。这样切换模型供应商不会改变提示词历史，也不会把模型提示词写入数据库。
- 模型适配层接收“步骤、提示词、输入成果、配置引用”等供应商无关输入；GPT、DeepSeek 和其他供应商只实现统一适配接口。
- 多 Agent 协作可在后续引入 `agent_profiles` 和步骤分配表；当前通过 `role`、`executor_kind` 和 `review_records.reviewer_kind` 预留身份边界即可，不要提前建编排框架。

## 10. 必须修改的设计问题

以下为进入 6D-3A 前必须修正的 P0 问题：

1. **统一表名和数量**：修正原报告第 214 行的“六张表”，明确采用七张表及唯一命名。建议采用本审查报告的规范名：`content_ideas`、`workflow_definitions`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`。
2. **移除错误的单值 `video_task_id`**：修正原报告第 158、229、238-240 行的主体矛盾。6D-3A 不把 `video_task_id` 放在选题或实例上；未来按多对多方案增加关联表。
3. **为工作流定义增加版本化**：修正原报告第 242-246 行。定义发布后步骤不可原地改，实例引用精确 `workflow_definition_id`。
4. **补全父级唯一键和复合外键闭合**：为每张新父表增加 `(id, workspace_id)` 或上下文组合唯一键；实例同时校验 `project_id + content_idea_id`；节点执行同时校验实例和步骤的 `workflow_definition_id`。
5. **补全节点执行状态和幂等设计**：明确 `status/trigger/时间 CHECK/idempotency_key`，将活动唯一索引限定为“同一实例同一节点”，并规定重试新增行。原报告第 260-267 行不能直接建表。
6. **重构成果版本模型**：增加 `artifact_type`、`artifact_key`、`parent_version_id`、来源节点和来源实例；将 `(topic_id, version)` 改为包含成果类型和逻辑成果键的联合唯一约束。
7. **解决 `assets` 复合外键前置条件**：在 6D-3A 范围内为现有 `assets` 增加 `UNIQUE (id, project_id, workspace_id)`（或至少 `(id, workspace_id)` 并配套项目校验），同时修正原报告“旧索引完全不变”的自相矛盾。不能保留复合外键却拒绝任何素材表索引变更。
8. **明确审核边界与状态一致性**：`review_records` 增加审核者类型、角色、自动审核来源；审核记录与成果状态在同一事务更新；审核决定绝不写入工作流实例状态。
9. **补全 `assets`、`video_tasks` 与新表的关联约束**：成果到素材使用 `(asset_id, project_id, workspace_id)` 复合外键；视频任务关系不在 6D-3A 强塞单值字段。
10. **补充状态与事务规则**：把原报告第 343-347 行的模糊描述改成可执行规则：短事务领取、事务外调用、短事务落库；模型调用阶段不得持有数据库锁。

## 11. 可延后处理的优化建议

- **视频任务关联表**：在真正出现“一个流程产出多个成片任务”的接口或服务时，再增加 `workflow_instance_video_tasks`，避免现在创建无调用方的第八张表。
- **`ai_invocations`**：放到模型适配层阶段，记录供应商、模型、用量、耗时和结果摘要，不保存密钥。
- **多 Agent 审核策略**：当需要多个 Agent 对同一版本投票、自动聚合或重新审核时，再设计 `review_assignments`/`approval_policies`，不要提前固化到审核记录。
- **并行编排/DAG**：6D-3A 先保持步骤顺序；数据库唯一约束按步骤而不是按整个实例限制并发，后续可平滑增加步骤依赖。
- **角色扩展**：现有五个工种通过 CHECK 约束；未来新增角色时使用迁移更新词汇表，不提前引入 role 表。
- **RLS 和用户系统**：出现真实登录和多工作区后，再增加 `users`、`workspace_members`、RLS 和审计操作者外键。
- **工作流发布的唯一默认版本**：如果需要同一 slug 只能有一个 `published` 版本，可增加部分唯一索引；这不影响历史实例继续引用 `archived` 的旧定义版本。
- **内容摘要/去重检索**：先使用 `content_sha256` 和普通索引；内容搜索或向量检索出现明确需求后再引入。
- **素材来源扩展**：现有 `assets.origin` 只有 `upload/ffmpeg/manual/import`（`apps/api/app/models/asset.py:78-81`）。6D-3A 不改该检查；未来 TTS/模型生成音频若要单独标识，再通过迁移扩展 `origin`，不要复用含义不清的枚举值。
- **现状文档清理**：`README.md:35` 仍写“业务表仍未创建”，`docs/PROJECT_OVERVIEW.md:20` 把已建表列在“尚未开始”下，均与当前迁移状态冲突；进入实现阶段时一并修正，避免继续误导后续审查。

## 12. 最终推荐的 6D-3A 数据库设计

### 12.1 表清单和迁移顺序

推荐保留七张表，并在现有 `assets` 上增加一个非破坏性唯一索引：

1. `workflow_definitions`
2. `workflow_steps`
3. `content_ideas`
4. `workflow_instances`
5. `workflow_step_runs`
6. `artifact_versions`
7. `review_records`
8. 在现有 `assets` 上增加 `uq_assets_id_project_workspace`（供 `artifact_versions` 复合外键使用）

建议迁移顺序：先创建 `workflow_definitions`、`workflow_steps`、`content_ideas`，再增加 `assets` 的唯一索引，然后创建 `workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`。所有新表使用 UUID 主键、`timestamptz`、`workspace_id NOT NULL`、`MATCH SIMPLE` 复合外键和 `ON DELETE RESTRICT`。

该顺序没有跨表循环依赖。`assets` 的唯一索引应通过新的 6D-3A 迁移添加，不修改已有迁移文件；`artifact_versions.parent_version_id` 是表内自引用，可在建表语句内直接声明。

### 12.2 最小必需约束清单

- `content_ideas`：`(project_id, workspace_id)` 外键；`UNIQUE (id, project_id, workspace_id)`；`status` 检查。
- `workflow_definitions`：`workspace_id` 外键；`UNIQUE (workspace_id, slug, version)`、`UNIQUE (id, workspace_id)`；`version > 0`；`draft/published/archived`。
- `workflow_steps`：`(workflow_definition_id, workspace_id)` 外键；`UNIQUE (workspace_id, workflow_definition_id, position)`、`UNIQUE (workspace_id, workflow_definition_id, step_key)`、`UNIQUE (id, workspace_id)`、`UNIQUE (id, workflow_definition_id, workspace_id)`；`position > 0`。
- `workflow_instances`：项目、选题、定义三组复合外键；`UNIQUE (id, workspace_id)`、`UNIQUE (id, workflow_definition_id, workspace_id)`、`UNIQUE (id, content_idea_id, project_id, workspace_id)`；状态和时间检查。
- `workflow_step_runs`：实例+定义、步骤+定义两组复合外键；`UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, attempt_number)`；幂等键唯一约束；`UNIQUE (id, workspace_id)`、`UNIQUE (id, workflow_instance_id, workspace_id)`；同实例同节点活动尝试部分唯一索引；时间/状态/触发方式检查。
- `artifact_versions`：项目、选题、实例、来源节点、素材五组复合外键；`UNIQUE (workspace_id, content_idea_id, artifact_type, artifact_key, version)`；同逻辑成果自关联唯一键和外键；`body` 或 `asset_id` 至少一个非空；`artifact_type/status` 检查。
- `review_records`：成果版本和来源节点复合外键；`UNIQUE (id, workspace_id)`；审核类型和决定检查；对 `artifact_version_id` 不设全局唯一，以兼容多审核者。

### 12.3 不在 6D-3A 范围内

- 不建 `users`、`workspace_members`、`agent_profiles`、`prompt_templates`、`model_providers`。
- 不建 `ai_invocations`；模型接入阶段再建。
- 不建 `workflow_instance_video_tasks`，等视频交接需求明确后再建。
- 不引入 n8n JSON、队列、Redis、Celery、RLS 或触发器。
- 6D-3A 只建模型、迁移、约束和迁移测试，不接路由、不调用模型、不写入种子数据。

6D-3A 实现验收至少应覆盖：模型元数据中的全部复合外键与匹配唯一键、升级和降级迁移顺序、`assets` 既有约束和部分唯一索引保持不变、跨工作区/跨项目/跨定义写入被数据库拒绝，以及并发重复节点尝试只能成功一条。

## 13. 是否允许进入 6D-3A 开发

**当前不允许直接按原报告进入 6D-3A。**

允许进入的最低条件是：

1. 将本报告第 10 节的 P0 修改落实到正式架构文档；
2. 确认表名统一为七张新表，并明确 `assets` 唯一索引这一项增量迁移；
3. 对修订后的 ER、外键目标、唯一约束、状态机、幂等和事务边界做一次简短复核；
4. 再开始 6D-3A 的 SQLAlchemy 模型与 Alembic 迁移实现。

在上述条件满足前，原报告只能作为现状盘点材料，不能作为数据库 DDL 和迁移的正式实施依据。
