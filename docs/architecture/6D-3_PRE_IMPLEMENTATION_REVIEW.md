# 6D-3 正式架构设计

状态：可作为 6D-3A 的数据库设计依据。本文落实第一轮审查 `docs/architecture/6D-3_ARCHITECTURE_AUDIT.md`，并按第二轮审查 `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md` 修订恢复流程、审核记录的项目闭合、成果版本验收和 `prompt_key` 约束。两份审查报告保留原文件。

6D-3A 只建立数据库能够表达的表和约束。成果内容不可变、父版本必须是直接前驱，都还不是数据库保证；验收要求在第 5.6 节，由 6D-3B 的服务和测试完成。

调查基线：`main`，`f5c0b74ce55eafb769ca11c1e7d443caa0072098`。已执行迁移 head 为 `e6b14c9f2a73`。

本文只定义将要新增的结构。它不修改已有模型、迁移或接口。6D-3A 在人工确认本文之后才能开始写模型和迁移。

## 1. 当前系统中必须保持不变的部分

已落库的业务表是 `workspaces`、`projects`、`video_tasks`、`task_executions`、`assets`。

一个项目包含多条视频任务。任务状态是 `draft`、`queued`、`running`、`succeeded`、`failed`、`cancelled`。`failed` 可以通过任务归档变成 `cancelled`。`succeeded` 不能通过归档变成 `cancelled`。创建执行记录把任务改成 `queued`；执行流转在同一事务里把任务改成 `running`、`succeeded`、`failed` 或 `cancelled`。执行记录的终态是 `succeeded`、`failed`、`cancelled`，重试插入新的 `attempt_number`。

素材必须属于项目。`video_task_id` 和 `task_execution_id` 可空。一条素材最多属于一个任务。版本按项目级或任务级的 `kind + logical_name` 分配。归档只改 `assets.status`。这些规则保持不变。

`assets` 的主键只有 `id`。它有指向项目、任务和执行记录的复合外键，但没有 `UNIQUE (id, project_id, workspace_id)`。因此其他表不能用 `(asset_id, project_id, workspace_id)` 引用它。`projects`、`video_tasks`、`task_executions` 都为下游准备了对应的唯一键，`assets` 没有。

工作区隔离已经落在每张业务表的 `workspace_id` 和复合外键上。应用只使用 `slug = local` 的工作区。没有用户表、登录和行级安全。

`agents/`、`prompts/`、`workflows/n8n/` 仍是目录。模型供应商配置仍只存在于根目录 `.env` 的约定中，Settings 尚未读取这些变量。

## 2. 七张新表的职责

| 表 | 职责 |
| --- | --- |
| `content_ideas` | 项目内稳定的选题实体 |
| `workflow_definitions` | 某个工作区内、某个 slug 的一个模板版本 |
| `workflow_steps` | 该模板版本的有序步骤 |
| `workflow_instances` | 某个选题在某个模板精确版本上的一次流程 |
| `workflow_step_runs` | 该实例中某个步骤的一次尝试 |
| `artifact_versions` | 某个逻辑成果的一份不可变快照 |
| `review_records` | 对某一成果版本追加的一条审核决定 |

6D-3A 不创建第八张表。一个流程以后如果要关联多条 `VideoTask`，再增加 `workflow_instance_video_tasks`。`content_ideas` 和 `workflow_instances` 都不放单值 `video_task_id`。

```mermaid
erDiagram
  workspaces ||--o{ workflow_definitions : defines
  workflow_definitions ||--o{ workflow_steps : orders
  projects ||--o{ content_ideas : contains
  content_ideas ||--o{ workflow_instances : starts
  workflow_definitions ||--o{ workflow_instances : instantiates
  workflow_instances ||--o{ workflow_step_runs : attempts
  workflow_steps ||--o{ workflow_step_runs : defines
  content_ideas ||--o{ artifact_versions : versions
  workflow_instances ||--o{ artifact_versions : may_produce
  workflow_step_runs ||--o{ artifact_versions : may_produce
  artifact_versions ||--o{ artifact_versions : parent
  artifact_versions ||--o{ review_records : receives
  workflow_instances |o--o{ review_records : may_scope
  workflow_step_runs |o--o{ review_records : may_source
  artifact_versions }o--o| assets : may_attach
```

`VideoTask` 和 `task_executions` 留在现有成片链路中，不进入这张图。

## 3. 公共约定

- 主键是 UUID。`created_at`、`updated_at` 是 `timestamptz NOT NULL`，默认 `now()`。
- 每张新表都有 `workspace_id uuid NOT NULL`。
- 复合外键使用 `MATCH SIMPLE` 和 `ON DELETE RESTRICT`。
- PostgreSQL 的外键目标必须是主键，或列集合完全相同的 `UNIQUE` 约束。多列外键不能指向一个更宽的唯一约束，也不能只指向 `PRIMARY KEY (id)`。因此每个外键目标都单独建同列唯一约束。
- `MATCH SIMPLE` 在任一引用列为空时跳过整组外键。可空引用必须再用 `CHECK` 禁止「子列有值、父列为空」的组合。
- 部分唯一索引写成 `CREATE UNIQUE INDEX ... WHERE ...`。PostgreSQL 的表级 `UNIQUE` 不能带 `WHERE`。部分唯一索引不作为外键目标。
- 状态使用 `text` 加 `CHECK`。不使用 PostgreSQL 枚举，不建触发器，不启用行级安全。
- 跨行的「内容不可变」和「父版本必须是同一逻辑成果的直接前驱」不能写成合法的 `CHECK`。`CHECK` 看不到更新前的旧值，也不能比较另一行的版本号。6D-3A 只建库能够表达的约束，不把这两条写成已经由数据库保证。6D-3B 的服务、锁、条件更新和测试按第 5.6 节验收。

## 4. `assets` 的非破坏性唯一约束

现有主键：

```sql
PRIMARY KEY (id)
```

要创建的外键是：

```sql
FOREIGN KEY (asset_id, project_id, workspace_id)
REFERENCES assets (id, project_id, workspace_id)
MATCH SIMPLE
ON DELETE RESTRICT
```

`PRIMARY KEY (id)` 的列集合不是 `(id, project_id, workspace_id)`，PostgreSQL 会拒绝这组外键。只增加 `UNIQUE (id, workspace_id)` 也不够，因为它不能作为包含 `project_id` 的外键目标。

6D-3A 新增，且只新增：

```sql
ALTER TABLE assets
  ADD CONSTRAINT uq_assets_id_project_workspace
  UNIQUE (id, project_id, workspace_id);
```

列顺序是 `id`，`project_id`，`workspace_id`。约束名是 `uq_assets_id_project_workspace`。

这条约束是非破坏性的：

- `id` 已经是主键，三列组合不可能重复。现有行都能通过。
- 不新增列，不改空值约束，不改 `ck_assets_status`、`ck_assets_kind`、`ck_assets_origin` 和其他检查。
- 不改 `uq_assets_workspace_storage_path`。
- 不改 `uq_assets_project_logical_version` 和 `uq_assets_task_logical_version` 两个部分唯一索引。
- 不改三条已有复合外键。
- 素材创建、版本、关联、归档和路径校验的行为不变。

降级时先删除引用它的 `artifact_versions` 外键，再删除该唯一约束。不修改历史迁移文件 `a2b4954af564` 和 `e6b14c9f2a73`。

## 5. 表设计

### 5.1 `content_ideas`

稳定选题。它不是某一次流程，也不是某一版文稿。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| project_id | uuid | 否 | 所属项目 |
| title | text | 否 | 标题，允许重复 |
| brief | text | 是 | 简短说明 |
| status | text | 否 | `draft`、`active`、`archived` |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_content_ideas_id_workspace UNIQUE (id, workspace_id)`
- `uq_content_ideas_id_project_workspace UNIQUE (id, project_id, workspace_id)`

外键：

```text
fk_content_ideas_project_workspace
(project_id, workspace_id) -> projects (id, workspace_id)
```

`projects` 已有 `uq_projects_id_workspace UNIQUE (id, workspace_id)`，这组外键可以直接创建。

检查：`ck_content_ideas_status CHECK (status IN ('draft', 'active', 'archived'))`。

索引：`ix_content_ideas_workspace_project_status_created ON (workspace_id, project_id, status, created_at DESC)`。

不设 `video_task_id`。标题不唯一。

### 5.2 `workflow_definitions`

一行是某个工作区里某个 `slug` 的一个版本。`published` 之后，服务不再修改该行和它的步骤的内容。要改流程就写成新的 `version`。数据库不阻止直接更新，规则见本节末尾。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| slug | text | 否 | 稳定短名 |
| version | integer | 否 | 从 1 开始 |
| title | text | 否 | 显示名 |
| description | text | 是 | 说明 |
| status | text | 否 | `draft`、`published`、`archived` |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_workflow_definitions_workspace_slug_version UNIQUE (workspace_id, slug, version)`
- `uq_workflow_definitions_id_workspace UNIQUE (id, workspace_id)`

外键：

```text
fk_workflow_definitions_workspace
(workspace_id) -> workspaces (id)
```

检查：

- `ck_workflow_definitions_version CHECK (version >= 1)`
- `ck_workflow_definitions_status CHECK (status IN ('draft', 'published', 'archived'))`
- `ck_workflow_definitions_slug CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$')`

部分唯一索引，保证同一工作区的同一 slug 同时只有一个已发布版本：

```sql
CREATE UNIQUE INDEX uq_workflow_definitions_one_published
  ON workflow_definitions (workspace_id, slug)
  WHERE status = 'published';
```

普通索引：`ix_workflow_definitions_workspace_slug_version ON (workspace_id, slug, version DESC)`，`ix_workflow_definitions_workspace_status ON (workspace_id, status)`。

发布规则：

- 只有 `draft` 可以改标题、说明和步骤。
- `draft -> published` 之后，不能再改定义或步骤的内容。归档只允许把 `published` 改为 `archived`。
- 历史实例继续指向原来的 `workflow_definition_id`。归档旧版本不影响已经跑过的实例。
- 修改流程时插入 `version + 1` 的新定义和新步骤。不复用旧步骤的 `id`。

已发布后不可原地修改，是 6D-3B 的服务规则，不是 6D-3A 的数据库约束。本文不建触发器，单行 `CHECK` 也看不到更新前的标题、说明或步骤内容。6D-3B 只允许修改仍为 `draft` 的定义和步骤；`published` 行只允许把 `status` 改为 `archived`。测试要拒绝直接更新已发布定义的标题、说明，以及已发布版本下步骤的标题、顺序、`step_key` 和 `prompt_key`。绕过服务的 SQL 仍然可以改这些行。6D-3A 不得把这条规则写成数据库已经阻止更新。

### 5.3 `workflow_steps`

某个定义版本中的一个步骤。`position` 只表示顺序。`step_key` 是该版本内稳定的业务键。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| workflow_definition_id | uuid | 否 | 所属定义版本 |
| position | integer | 否 | 从 1 开始 |
| step_key | text | 否 | 版本内稳定键 |
| title | text | 否 | 步骤名 |
| role | text | 否 | `media`、`research`、`planner`、`writer`、`reviewer` |
| executor_kind | text | 否 | `manual`、`agent`、`system`，默认 `manual` |
| prompt_key | text | 是 | `prompts/` 下的仓库相对路径；空值表示没有提示词。非空时必须通过下面的 CHECK |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_workflow_steps_definition_position UNIQUE (workspace_id, workflow_definition_id, position)`
- `uq_workflow_steps_definition_key UNIQUE (workspace_id, workflow_definition_id, step_key)`
- `uq_workflow_steps_id_workspace UNIQUE (id, workspace_id)`
- `uq_workflow_steps_id_definition_workspace UNIQUE (id, workflow_definition_id, workspace_id)`

外键：

```text
fk_workflow_steps_definition_workspace
(workflow_definition_id, workspace_id)
-> workflow_definitions (id, workspace_id)
```

检查：

- `ck_workflow_steps_position CHECK (position >= 1)`
- `ck_workflow_steps_role CHECK (role IN ('media', 'research', 'planner', 'writer', 'reviewer'))`
- `ck_workflow_steps_executor CHECK (executor_kind IN ('manual', 'agent', 'system'))`
- `ck_workflow_steps_step_key CHECK (step_key <> '' AND step_key !~ '[/\\\\]')`

`prompt_key` 的检查是整段路径匹配，不是「以 `prompts/` 开头」再加上若干否定条件。下面的 SQL 在 PostgreSQL 16、`standard_conforming_strings = on` 时可以直接执行。正则中的 `\.` 在这条 SQL 字符串里只写一个反斜杠，数据库收到的才是「字面点」。若把文档或迁移写成 `\\.`，正则匹配的是反斜杠加任意字符，`prompts/../secret.md` 不会被拒绝。不要只在 Python 里用另一套正则，然后声称数据库已经做了同样的检查。

```sql
CONSTRAINT ck_workflow_steps_prompt_key CHECK (
  prompt_key IS NULL
  OR (
    char_length(prompt_key) <= 512
    AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$'
  )
)
```

用 Python 普通字符串把这条约束写进迁移时，源码里的点要写成 `\\.`，发到数据库的 SQL 才是上面的 `\.`。6D-3A 的迁移测试必须在数据库里执行本约束，并核对 `pg_get_constraintdef` 保存的正则。`workflow_step_runs.prompt_key` 使用同一谓词，约束名是 `ck_workflow_step_runs_prompt_key`。

路径规则：

- 必须位于 `prompts/` 之下，且至少还有一个路径段。`prompts/writer.md` 和 `prompts/writer/script.md` 都合法。
- 只使用 `/`。拒绝绝对路径，包括以 `/` 开头和以盘符开头。
- 拒绝反斜杠。
- 拒绝 `..`、单独的 `.`、空路径段（`//`）、首尾空白，以及以 `/` 结尾。
- 每个路径段以小写字母或数字开头，其余只能是小写字母、数字、下划线或连字符。
- 文件名里恰好一个点，并且只用来分隔扩展名。扩展名只能是小写 `md` 或 `txt`。
- 最长 512 个字符。`NULL` 允许，空字符串不允许。

`prompts/../secret.md`、`prompts/foo/../../etc/passwd` 和 `prompts/%2e%2e/secret.md` 都因为路径段不符合字符规则而被拒绝，不是因为另做了一次前缀判断。

数据库看不到文件系统。6D-3B 在解析提示词文件时还要做服务层校验：对原始字符串套用同一规则；禁止先做 URL 解码再校验；禁止只判断 `prompts/` 前缀。打开文件时把路径限制在仓库内固定的 `prompts/` 根目录，并拒绝符号链接解析后逃出该根目录。文件不存在留到执行时失败，不能因此放宽路径。

下列样例已在 PostgreSQL 16.16 上用这条 CHECK 执行。`pg_get_constraintdef` 保存的正则是 `^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$`。合法值全部接受，非法值全部拒绝。

合法：

| 值 | 说明 |
| --- | --- |
| `NULL` | 该步骤没有提示词 |
| `prompts/writer.md` | 直接放在 `prompts/` 下 |
| `prompts/writer/script.md` | 一层子目录 |
| `prompts/a/b/c.txt` | 多层目录，`.txt` |
| `prompts/writer/script-v2.md` | 路径段中的连字符 |
| `prompts/role_1/prompt.md` | 下划线和数字 |
| `prompts/9.md` | 以数字开头 |
| `prompts/` 后接 501 个 `a` 再加 `.md` | 总长度恰好 512 |

非法：

| 值 | 拒绝原因 |
| --- | --- |
| 空字符串 | 不是完整相对路径 |
| `prompts`、`prompts/`、`prompts/foo`、`prompts/foo.`、`prompts/.md` | 没有合法文件名和扩展名 |
| `prompts/foo/`、`prompts/foo.md/` | 以斜杠结尾 |
| `/prompts/foo.md`、`//prompts/foo.md`、`./prompts/foo.md`、`C:/prompts/foo.md` | 绝对路径或非法形式 |
| `prompts/../secret.md`、`prompts/foo/../../etc/passwd`、`prompts/foo/../bar.md`、`prompts/../prompts/ok.md`、`prompts/%2e%2e/secret.md` | `..` 或编码后的穿越 |
| `prompts/./foo.md` | 当前目录段 |
| `prompts//foo.md`、`prompts/foo//bar.md` | 空路径段 |
| `prompts\foo.md`、`prompts/foo\bar.md` | 反斜杠 |
| `other/ok.md` | 不在 `prompts/` 下 |
| `prompts/Foo.md`、`prompts/foo.MD` | 大写 |
| `prompts/foo.json` | 扩展名不在允许集合 |
| `prompts/foo.md/extra`、`prompts/foo..bar.md` | 多余路径或文件名中的额外点 |
| `prompts/foo.md `、` prompts/foo.md`、`prompts/foo bar.md` | 空白 |
| `prompts/-bad.md`、`prompts/_bad.md` | 路径段不以字母或数字开头 |
| `prompts/` 后接 502 个 `a` 再加 `.md` | 长度 513 |
| `prompts/foo.md` 后接换行 | 非法字符 |

索引：`ix_workflow_steps_definition_position ON (workspace_id, workflow_definition_id, position)`。

### 5.4 `workflow_instances`

一次内容流程。状态只表示编排是否还在进行，不表示文稿是否审核通过。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| project_id | uuid | 否 | 与选题相同的项目 |
| content_idea_id | uuid | 否 | 所属选题 |
| workflow_definition_id | uuid | 否 | 精确的模板版本 |
| status | text | 否 | `draft`、`running`、`succeeded`、`failed`、`cancelled` |
| started_at | timestamptz | 是 | 进入 `running` 的时间 |
| finished_at | timestamptz | 是 | 进入终态的时间 |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_workflow_instances_id_workspace UNIQUE (id, workspace_id)`
- `uq_workflow_instances_id_definition_workspace UNIQUE (id, workflow_definition_id, workspace_id)`
- `uq_workflow_instances_id_idea_project_workspace UNIQUE (id, content_idea_id, project_id, workspace_id)`
- `uq_workflow_instances_id_project_workspace UNIQUE (id, project_id, workspace_id)`

最后这条是审核记录项目外键的目标。已有的 `(id, content_idea_id, project_id, workspace_id)` 列更多，PostgreSQL 不允许三列外键指向这个更宽的唯一约束。`(id)` 主键的列集合也不是 `(id, project_id, workspace_id)`。因此必须单独建同列的普通 `UNIQUE`。它不是部分唯一索引，可以作为外键目标。`id` 已是主键，这个三元组不会重复。

外键：

```text
fk_workflow_instances_project_workspace
(project_id, workspace_id) -> projects (id, workspace_id)

fk_workflow_instances_idea_project_workspace
(content_idea_id, project_id, workspace_id)
-> content_ideas (id, project_id, workspace_id)

fk_workflow_instances_definition_workspace
(workflow_definition_id, workspace_id)
-> workflow_definitions (id, workspace_id)
```

第二组外键同时保证选题属于该项目和该工作区。只检查工作区不足以阻止同一工作区内跨项目拼接。

检查：

```sql
CONSTRAINT ck_workflow_instances_status
  CHECK (status IN ('draft', 'running', 'succeeded', 'failed', 'cancelled'))

CONSTRAINT ck_workflow_instances_times CHECK (
  (
    status = 'draft'
    AND started_at IS NULL
    AND finished_at IS NULL
  )
  OR (
    status = 'running'
    AND started_at IS NOT NULL
    AND finished_at IS NULL
  )
  OR (
    status IN ('succeeded', 'failed')
    AND started_at IS NOT NULL
    AND finished_at IS NOT NULL
    AND finished_at >= started_at
  )
  OR (
    status = 'cancelled'
    AND finished_at IS NOT NULL
    AND (started_at IS NULL OR finished_at >= started_at)
  )
)
```

索引：

- `ix_workflow_instances_workspace_project_status_created ON (workspace_id, project_id, status, created_at DESC)`
- `ix_workflow_instances_workspace_idea_status ON (workspace_id, content_idea_id, status)`

`project_id` 和 `workflow_definition_id` 在插入后不可改。换模板或换选题时新建实例。

### 5.5 `workflow_step_runs`

某个实例中某个步骤的一次尝试。重试必须新增一行。第一次尝试没有旧行。若该步骤已有一行仍是 `pending` 或 `running`，必须先把它终态化，才能插入下一条活动尝试；旧行不能继续保持 `running`。旧行已经是 `failed`、`cancelled` 或 `succeeded` 时，显式重试只插入新行，不改写旧行。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| workflow_instance_id | uuid | 否 | 所属实例 |
| workflow_definition_id | uuid | 否 | 与实例和步骤相同的定义 |
| workflow_step_id | uuid | 否 | 所属步骤 |
| attempt_number | integer | 否 | 该步骤上从 1 递增 |
| idempotency_key | text | 否 | 同一次逻辑请求的幂等键 |
| status | text | 否 | `pending`、`running`、`succeeded`、`failed`、`cancelled` |
| trigger | text | 否 | `manual`、`retry`、`automated` |
| started_at | timestamptz | 是 | 开始时间 |
| finished_at | timestamptz | 是 | 结束时间 |
| duration_ms | bigint | 是 | 耗时，大于等于 0 |
| error_code | text | 是 | 短错误码 |
| error_message | text | 是 | 失败说明，禁止写入密钥 |
| prompt_key | text | 是 | 与步骤表相同的提示词路径；空值表示这次尝试没有提示词 |
| prompt_sha256 | char(64) | 是 | 64 位小写十六进制 |
| external_ref | text | 是 | n8n 或其他外部运行号 |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_workflow_step_runs_attempt UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, attempt_number)`
- `uq_workflow_step_runs_idempotency UNIQUE (workspace_id, workflow_instance_id, workflow_step_id, idempotency_key)`
- `uq_workflow_step_runs_id_workspace UNIQUE (id, workspace_id)`
- `uq_workflow_step_runs_id_instance_workspace UNIQUE (id, workflow_instance_id, workspace_id)`

外键：

```text
fk_workflow_step_runs_instance_definition_workspace
(workflow_instance_id, workflow_definition_id, workspace_id)
-> workflow_instances (id, workflow_definition_id, workspace_id)

fk_workflow_step_runs_step_definition_workspace
(workflow_step_id, workflow_definition_id, workspace_id)
-> workflow_steps (id, workflow_definition_id, workspace_id)
```

两组外键共用 `workflow_definition_id`。实例属于定义 A、步骤属于定义 B 时，无法同时满足两组外键。

活动尝试的部分唯一索引按「同一实例的同一步骤」限制，不限制整个实例只有一个活动节点：

```sql
CREATE UNIQUE INDEX uq_workflow_step_runs_one_active
  ON workflow_step_runs (workspace_id, workflow_instance_id, workflow_step_id)
  WHERE status IN ('pending', 'running');
```

同一实例的同一步骤，同一时刻只能有一条 `pending` 或 `running`。旧行仍是 `running` 时再插入一条活动尝试，会被这个索引拒绝。此时必须先在同一事务里把旧的 `running` 行改成 `failed` 或 `cancelled`，确认它不再满足上面的 `WHERE` 谓词，再插入新行。旧行已经是终态时，不需要再次修改它，直接插入新尝试即可。终态行不进入这个索引，所以多次失败可以保留多行历史。终态行不能改回 `pending` 或 `running`，否则会重新进入索引，并在已有活动行时冲突。索引不是可延迟约束，所以终态化的 `UPDATE` 必须先于新行的 `INSERT` 完成。具体恢复步骤在第 8.1 节，与本节是同一条规则。

检查：

- `ck_workflow_step_runs_attempt CHECK (attempt_number >= 1)`
- `ck_workflow_step_runs_status CHECK (status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled'))`
- `ck_workflow_step_runs_trigger CHECK (trigger IN ('manual', 'retry', 'automated'))`
- `ck_workflow_step_runs_idempotency_key CHECK (idempotency_key <> '')`
- `ck_workflow_step_runs_prompt_sha256 CHECK (prompt_sha256 IS NULL OR prompt_sha256 ~ '^[0-9a-f]{64}$')`
- `ck_workflow_step_runs_prompt_key` 与 `ck_workflow_steps_prompt_key` 使用同一谓词，SQL 如下，转义规则也相同：

```sql
CONSTRAINT ck_workflow_step_runs_prompt_key CHECK (
  prompt_key IS NULL
  OR (
    char_length(prompt_key) <= 512
    AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\.(md|txt)$'
  )
)
```
- 时间形状与 `task_executions` 相同：

```sql
CONSTRAINT ck_workflow_step_runs_times CHECK (
  (duration_ms IS NULL OR duration_ms >= 0)
  AND (
    started_at IS NULL
    OR finished_at IS NULL
    OR finished_at >= started_at
  )
  AND (
    (
      status = 'pending'
      AND started_at IS NULL
      AND finished_at IS NULL
      AND duration_ms IS NULL
    )
    OR (
      status = 'running'
      AND started_at IS NOT NULL
      AND finished_at IS NULL
      AND duration_ms IS NULL
    )
    OR (
      status IN ('succeeded', 'failed')
      AND started_at IS NOT NULL
      AND finished_at IS NOT NULL
      AND duration_ms IS NOT NULL
    )
    OR (
      status = 'cancelled'
      AND finished_at IS NOT NULL
      AND (
        (started_at IS NULL AND duration_ms IS NULL)
        OR (started_at IS NOT NULL AND duration_ms IS NOT NULL)
      )
    )
  )
)
```

`CHECK` 只看写入后的这一行，不能阻止终态被改回 `pending` 或 `running`。终态不回退由服务在锁住该行后拒绝。恢复只能把仍为 `running` 的旧行改成终态，不能把已经终态的行重新变成 `running`。

索引：

- `ix_workflow_step_runs_instance_created ON (workspace_id, workflow_instance_id, created_at DESC)`
- `ix_workflow_step_runs_workspace_status_started ON (workspace_id, status, started_at DESC)`

### 5.6 `artifact_versions`

一个逻辑成果的一份快照。同一选题下，不同 `artifact_type + artifact_key` 各自从 1 编号。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| project_id | uuid | 否 | 所属项目 |
| content_idea_id | uuid | 否 | 所属选题 |
| workflow_instance_id | uuid | 是 | 来源流程；人工直接保存时可空 |
| producing_step_run_id | uuid | 是 | 来源节点执行 |
| artifact_type | text | 否 | 成果类型 |
| artifact_key | text | 否 | 该类型下的稳定逻辑键 |
| version | integer | 否 | 该逻辑成果内从 1 开始 |
| title | text | 否 | 本版标题 |
| content_format | text | 是 | `markdown`、`plain_text`、`json` |
| body | text | 是 | 正文 |
| content_sha256 | char(64) | 是 | 正文指纹 |
| asset_id | uuid | 是 | 可选的现有素材 |
| parent_version_id | uuid | 是 | 同一逻辑成果的上一版 |
| status | text | 否 | `draft`、`submitted`、`accepted`、`rejected` |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

`artifact_type` 取值：`topic_brief`、`research_report`、`script`、`storyboard`、`voiceover_script`。

`content_ideas` 保存选题实体。`artifact_type = topic_brief` 保存该选题被流程输出后的版本化方案。两者不是同一行。

主键：`PRIMARY KEY (id)`。

唯一约束：

- `uq_artifact_versions_logical UNIQUE (workspace_id, content_idea_id, artifact_type, artifact_key, version)`
- `uq_artifact_versions_id_workspace UNIQUE (id, workspace_id)`
- `uq_artifact_versions_id_logical_workspace UNIQUE (id, content_idea_id, artifact_type, artifact_key, workspace_id)`
- `uq_artifact_versions_id_project_workspace UNIQUE (id, project_id, workspace_id)`

最后这条是审核记录引用具体成果版本时的外键目标。`(id, workspace_id)` 不含 `project_id`，不能阻止同一工作区内跨项目引用。父版本使用的 `(id, content_idea_id, artifact_type, artifact_key, workspace_id)` 列更多，不能当作三列外键的目标。新约束是普通 `UNIQUE`，不是部分唯一索引，PostgreSQL 可以把它当作外键目标。`id` 已是主键，三元组不会重复。

外键：

```text
fk_artifact_versions_project_workspace
(project_id, workspace_id) -> projects (id, workspace_id)

fk_artifact_versions_idea_project_workspace
(content_idea_id, project_id, workspace_id)
-> content_ideas (id, project_id, workspace_id)

fk_artifact_versions_instance_idea_project_workspace
(workflow_instance_id, content_idea_id, project_id, workspace_id)
-> workflow_instances (id, content_idea_id, project_id, workspace_id)
MATCH SIMPLE

fk_artifact_versions_step_run_instance_workspace
(producing_step_run_id, workflow_instance_id, workspace_id)
-> workflow_step_runs (id, workflow_instance_id, workspace_id)
MATCH SIMPLE

fk_artifact_versions_asset_project_workspace
(asset_id, project_id, workspace_id)
-> assets (id, project_id, workspace_id)
MATCH SIMPLE

fk_artifact_versions_parent_logical_workspace
(parent_version_id, content_idea_id, artifact_type, artifact_key, workspace_id)
-> artifact_versions (id, content_idea_id, artifact_type, artifact_key, workspace_id)
MATCH SIMPLE
```

`MATCH SIMPLE` 让来源实例、来源节点、素材和父版本可以整体为空。下面的检查补上「只填一半」的漏洞：

```sql
CONSTRAINT ck_artifact_versions_source CHECK (
  producing_step_run_id IS NULL
  OR workflow_instance_id IS NOT NULL
)

CONSTRAINT ck_artifact_versions_payload CHECK (
  (body IS NOT NULL AND content_format IS NOT NULL)
  OR asset_id IS NOT NULL
)

CONSTRAINT ck_artifact_versions_format CHECK (
  content_format IS NULL
  OR content_format IN ('markdown', 'plain_text', 'json')
)

CONSTRAINT ck_artifact_versions_type CHECK (
  artifact_type IN (
    'topic_brief',
    'research_report',
    'script',
    'storyboard',
    'voiceover_script'
  )
)

CONSTRAINT ck_artifact_versions_key CHECK (
  artifact_key <> '' AND artifact_key !~ '[/\\\\]'
)

CONSTRAINT ck_artifact_versions_version CHECK (version >= 1)

CONSTRAINT ck_artifact_versions_status CHECK (
  status IN ('draft', 'submitted', 'accepted', 'rejected')
)

CONSTRAINT ck_artifact_versions_sha256 CHECK (
  content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'
)

CONSTRAINT ck_artifact_versions_parent_not_self CHECK (
  parent_version_id IS NULL OR parent_version_id <> id
)
```

父版本外键保证父行属于同一工作区、同一选题、同一成果类型和同一逻辑键。它不能比较两个版本号，也不能阻止跳过中间版本。`ck_artifact_versions_parent_not_self` 只拒绝父版本等于自己。数据库没有触发器，`CHECK` 也看不到 `OLD` 与 `NEW`，所以插入后的内容不可变同样不是数据库保证。

索引：

- `ix_artifact_versions_logical_version ON (workspace_id, content_idea_id, artifact_type, artifact_key, version DESC)`
- `ix_artifact_versions_workspace_status_updated ON (workspace_id, status, updated_at DESC)`
- `ix_artifact_versions_workspace_project_created ON (workspace_id, project_id, created_at DESC)`

#### 6D-3A 已经由数据库保证的部分

6D-3A 完成表结构和下面这些约束，然后停止：

- 版本号大于等于 1，同一逻辑成果的版本号唯一。
- 父版本若不为空，必须属于同一工作区、同一选题、同一 `artifact_type` 和同一 `artifact_key`，并且不能等于自己。
- 审核记录通过外键指向某一行 `artifact_versions.id`，并同时指向该行的 `project_id` 和 `workspace_id`。

6D-3A 不得声称数据库已经保证成果内容不可变，也不得声称数据库已经保证父版本顺序或「上一版」这条链。直接 `UPDATE` 正文，或把 v3 的父版本指到 v1，在没有触发器时都会成功。

#### 6D-3B 的服务验收

6D-3B 只提供「创建成果版本」和「审核状态迁移」。不提供通用更新接口。创建版本和会改变成果状态的审核必须各在一个数据库事务里完成。

创建版本时的并发控制：

1. 按第 10 节的锁顺序锁定项目，再对 `content_ideas` 行执行 `SELECT FOR UPDATE`。不在持有成果行锁之后回头锁项目或选题。
2. 在这个锁内，按 `(workspace_id, content_idea_id, artifact_type, artifact_key)` 读取 `max(version)`。没有行时新版本是 1，`parent_version_id` 为空。已有行时新版本只能是 `max(version) + 1`，父版本只能是这个最大版本那一行的 `id`。
3. 客户端传入的版本号或父版本与上述结果不一致时，整笔事务回滚。不允许在事务外预分配版本号，也不允许由客户端指定一个更大的版本号来跳号。
4. 插入新行后提交。`uq_artifact_versions_logical` 是最后防线。唯一冲突时整笔事务回滚，映射为冲突，不得改成更新已有版本。

选题行锁使同一选题上的版本分配串行。后进入的事务会看到前一个事务已提交的最大版本，因此版本号既唯一也连续。不同 `artifact_type + artifact_key` 是不同的逻辑成果，各自从 1 编号。

审核状态使用条件更新，不更新内容列：

```sql
UPDATE artifact_versions
SET status = :new_status,
    updated_at = now()
WHERE id = :id
  AND workspace_id = :workspace_id
  AND status = :expected_status
```

受影响行数不是 1 就回滚。两个并发请求不能把同一版本从 `submitted` 改成两个不同结果。会改变成果状态的审核记录，必须和这次条件更新放在同一事务；只留痕时只插入 `review_records`，不执行这条更新。允许的状态迁移只按第 6 节。更新白名单只有 `status` 和 `updated_at`。

内容列和其他身份列不得出现在更新语句中：`title`、`body`、`content_format`、`content_sha256`、`asset_id`、`artifact_type`、`artifact_key`、`version`、`project_id`、`content_idea_id`、`workflow_instance_id`、`producing_step_run_id`、`parent_version_id`。

6D-3B 必须同时满足下面十项，并为每一项准备测试。

| # | 验收要求 | 服务规则 | 测试 |
| --- | --- | --- | --- |
| 1 | 成果内容创建后禁止原地修改 | 不提供内容更新接口 | 插入后分别尝试修改 `title`、`body`、`content_format`、`content_sha256`、`asset_id`、`artifact_type`、`artifact_key`、`version`、`project_id`、`content_idea_id`、`workflow_instance_id`、`producing_step_run_id`、`parent_version_id`。服务拒绝，除允许的状态迁移外该行保持原值 |
| 2 | 已审核成果禁止原地修改 | `submitted`、`accepted`、`rejected` 同样不能改内容列 | 对这三种状态提交内容修改，服务拒绝。`accepted` 和 `rejected` 不能回到 `draft` |
| 3 | 任何内容修改必须创建新版本 | 只插入新行，不更新旧行正文 | 修改正文后旧行 `body` 不变，新行是另一条记录，`status` 从 `draft` 开始，不继承旧的 `accepted` |
| 4 | 新版本属于同一个逻辑成果 | 新行使用同一个 `workspace_id`、`content_idea_id`、`artifact_type`、`artifact_key` | 更换 `artifact_type` 或 `artifact_key` 的插入是另一个逻辑成果，不能当作当前成果的下一版 |
| 5 | `parent_version_id` 指向同一逻辑成果的上一版本 | 父版本外键加上服务核对 `max` 那一行 | 父版本属于其他 `artifact_key`、其他类型或其他选题时，数据库外键拒绝。服务在插入前也拒绝 |
| 6 | 版本号必须严格递增 | 新版本只能是 `max(version) + 1` | 已有 v1、v2 时，新版本必须是 3。拒绝 2、4、0 和客户端自行指定的版本号 |
| 7 | 父版本必须是直接前驱 | `version = 1` 时父版本为空；`version > 1` 时父版本的 `version` 必须等于新版本减 1 | 已有 v1、v2 时，v3 的父版本必须是 v2。指向 v1 被拒绝，不能跳过中间版本，也不能形成同代分支 |
| 8 | 禁止循环引用 | 数据库拒绝 `parent_version_id = id`。服务只允许指向当前最大版本，因此不能指向自身、后代或不存在的版本 | `parent_version_id = id` 被 `CHECK` 拒绝。服务拒绝把新版本的父版本指到比 `max` 更新的行，或指回更早的非直接前驱 |
| 9 | 并发创建时版本号唯一且连续 | 选题行锁内计算 `max + 1`。唯一冲突则整笔回滚，不覆盖旧行 | 两个并发请求为同一逻辑成果创建版本：成功的版本号不重复、不跳号。失败的一方回滚，已成功的那一版内容不变。去掉锁时，唯一约束仍必须拒绝重复版本号 |
| 10 | 审核记录绑定具体成果版本 | 插入时写入 `artifact_version_id`，此后服务不更新该列，也不因新版本而改写旧审核行 | 给 v1 写入审核后再创建 v2。审核行仍然指向 v1，不跟随到 v2 |

`accepted` 行永久保留其正文和来源。新版本不继承旧版本的 `accepted`。

### 5.7 `review_records`

对某一个成果版本追加的一条决定。旧决定不覆盖。

| 列 | 类型 | 空值 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 否 | 主键 |
| workspace_id | uuid | 否 | 工作区 |
| project_id | uuid | 否 | 与被审核成果相同的项目。受控冗余，不是第二份项目事实 |
| artifact_version_id | uuid | 否 | 被审核的那一版 |
| workflow_instance_id | uuid | 是 | 来源节点所属的实例。来源节点为空时必须为空 |
| decision | text | 否 | `approve`、`request_changes` |
| comment | text | 是 | 意见 |
| reviewer_kind | text | 否 | `human`、`ai`、`system` |
| reviewer_role | text | 否 | 五个工种之一 |
| reviewer_ref | text | 是 | 当前人工审核使用 `local`；以后可记外部主体 |
| source_step_run_id | uuid | 是 | 产生这次审核的节点执行。为空时表示没有来源节点 |
| created_at | timestamptz | 否 | 创建时间 |
| updated_at | timestamptz | 否 | 更新时间 |

字段职责：

- `reviewer_kind` 区分谁做的决定：人、模型角色或系统规则。
- `reviewer_role` 区分工种，不表示登录用户。
- `reviewer_ref` 是可空的主体标记。6D-3A 没有 `users`，本地人工审核写 `local`。
- `source_step_run_id` 是审核来源。AI 审核必须指向执行该审核的节点。人工审核和系统审核可以没有节点。
- `project_id` 必须与成果的项目相同。`workflow_instance_id` 只在有来源节点时填写，并且必须是该来源节点自己的实例。不要求这个实例等于成果的 `workflow_instance_id`。人工直接保存的成果可以没有来源实例，仍然可以被同一项目中的节点审核。
- 闭合停在同一个 Workspace 和同一个 Project。不额外要求来源节点和成果属于同一个选题。以后若要闭合到选题，再增加列，不在本次新增第八张表。

主键：`PRIMARY KEY (id)`。

唯一约束：`uq_review_records_id_workspace UNIQUE (id, workspace_id)`。

不对 `artifact_version_id` 建唯一约束。同一版本可以有多条意见。哪一条改变成果状态，由服务在锁内决定。服务不更新已插入审核记录的 `artifact_version_id`、`project_id`、`workflow_instance_id` 和 `source_step_run_id`。

外键替换原来只比较 `workspace_id` 的两组引用。只比较工作区不能阻止项目 A 的成果指向项目 B 的节点执行。新的三组外键列集合必须与目标唯一约束完全相同：

```text
fk_review_records_version_project_workspace
(artifact_version_id, project_id, workspace_id)
-> artifact_versions (id, project_id, workspace_id)

fk_review_records_instance_project_workspace
(workflow_instance_id, project_id, workspace_id)
-> workflow_instances (id, project_id, workspace_id)
MATCH SIMPLE

fk_review_records_step_run_instance_workspace
(source_step_run_id, workflow_instance_id, workspace_id)
-> workflow_step_runs (id, workflow_instance_id, workspace_id)
MATCH SIMPLE
```

外键目标是否够用：

- `uq_artifact_versions_id_project_workspace` 的列正是 `(id, project_id, workspace_id)`，是普通 `UNIQUE`，可以作为第一组外键的目标。
- `uq_workflow_instances_id_project_workspace` 的列正是 `(id, project_id, workspace_id)`。实例表上更宽的 `(id, content_idea_id, project_id, workspace_id)` 不能代替它。PostgreSQL 会以 `42830` 拒绝指向更宽唯一约束的外键。
- `uq_workflow_step_runs_id_instance_workspace` 已经是 `(id, workflow_instance_id, workspace_id)`，与第三组外键一致，可以作为目标。节点执行表不增加 `project_id`。
- 三组都不是部分唯一索引。部分唯一索引不能作为外键目标。
- 不新增第八张表，不改变 `assets` 的 `uq_assets_id_project_workspace`。

项目闭合由两段组成，不把 `project_id` 重复存进节点执行表：来源节点通过第三组外键属于 `workflow_instance_id`，该实例通过第二组外键属于同一个 `project_id` 和 `workspace_id`，成果通过第一组外键也属于这个 `project_id` 和 `workspace_id`。因此来源非空时，成果、工作流实例和来源节点执行属于同一个 Workspace 和同一个 Project。

检查：

```sql
CONSTRAINT ck_review_records_decision
  CHECK (decision IN ('approve', 'request_changes'))

CONSTRAINT ck_review_records_kind
  CHECK (reviewer_kind IN ('human', 'ai', 'system'))

CONSTRAINT ck_review_records_role
  CHECK (reviewer_role IN ('media', 'research', 'planner', 'writer', 'reviewer'))

CONSTRAINT ck_review_records_comment CHECK (
  decision <> 'request_changes'
  OR (comment IS NOT NULL AND comment <> '')
)

CONSTRAINT ck_review_records_ai_source CHECK (
  reviewer_kind <> 'ai'
  OR source_step_run_id IS NOT NULL
)

CONSTRAINT ck_review_records_source_shape CHECK (
  (
    source_step_run_id IS NULL
    AND workflow_instance_id IS NULL
  )
  OR (
    source_step_run_id IS NOT NULL
    AND workflow_instance_id IS NOT NULL
  )
)
```

`NULL` 规则：

- `source_step_run_id` 和 `workflow_instance_id` 要么都为空，要么都不为空。只填其中一个时，`ck_review_records_source_shape` 拒绝。
- 两者都为空：这是没有来源节点的人工或系统审核。`MATCH SIMPLE` 会跳过实例外键和节点外键，因为这两组都含有空列。`project_id` 仍然非空，成果外键继续要求审核记录和成果属于同一个项目、同一个工作区。这里没有节点可以跨项目。
- 两者都不为空：三组外键全部生效。来源节点必须属于写出的那个实例和工作区，该实例必须属于写出的那个项目和工作区，成果也必须属于同一个项目和工作区。
- `reviewer_kind = 'ai'` 时 `source_step_run_id` 不能为空，因此 AI 审核同时必须有 `workflow_instance_id`，不能借空值跳过项目检查。
- 空值不表示「任意项目」。它只表示「没有来源节点」。

若不加形状检查，只把 `source_step_run_id` 写成非空、把 `workflow_instance_id` 留空，`MATCH SIMPLE` 会把节点外键整组跳过，跨项目来源又能写入。形状检查专门堵住这个半组空值。

索引：

- `ix_review_records_version_created ON (workspace_id, artifact_version_id, created_at DESC)`
- `ix_review_records_kind_created ON (workspace_id, reviewer_kind, created_at DESC)`

成果当前状态在 `artifact_versions.status`。审核历史在 `review_records`。最终决定插入审核行，并在同一事务里迁移成果状态。只留痕、不采纳的意见只插入审核行，不改成果状态。审核结论不写入 `workflow_instances.status`。

## 6. 状态机

四套状态彼此独立。

| 对象 | 状态 | 不表达的内容 |
| --- | --- | --- |
| `workflow_definitions` | `draft`、`published`、`archived` | 某一次运行是否成功 |
| `workflow_instances` | `draft`、`running`、`succeeded`、`failed`、`cancelled` | 文稿是否审核通过 |
| `workflow_step_runs` | `pending`、`running`、`succeeded`、`failed`、`cancelled` | 实例的汇总结论 |
| `artifact_versions` | `draft`、`submitted`、`accepted`、`rejected` | 流程是否还在跑 |
| `review_records` | 无流程状态，直接保存 `approve` 或 `request_changes` | 不替代成果状态 |

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> running
  draft --> cancelled
  running --> succeeded
  running --> failed
  running --> cancelled
  failed --> running: 新的节点重试并恢复流程
```

`succeeded` 和 `cancelled` 没有出边。整段流程要重跑时新建实例。`failed -> running` 只发生在实例行上：显式重试已经插入新的节点尝试，并且服务决定在同一事务里恢复该实例。节点执行的旧行不能从 `failed`、`cancelled` 或 `succeeded` 回到 `running`。

节点执行：

```mermaid
stateDiagram-v2
  [*] --> pending
  [*] --> running: 恢复事务插入新尝试
  pending --> running
  pending --> cancelled
  running --> succeeded
  running --> failed
  running --> cancelled
```

`succeeded`、`failed`、`cancelled` 不可改回 `pending` 或 `running`。重试插入 `attempt_number + 1` 的新行，并使用新的 `idempotency_key`。超时或中断时，先把仍为 `running` 的旧行改成 `failed` 或 `cancelled`，再插入新行。这次新行直接写成 `running` 并带有 `started_at`，因为提交后马上在事务外执行工作。旧行保持 `running` 时不能插入另一条活动尝试。过程见第 8.1 节。

成果审核：

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> submitted
  submitted --> accepted
  submitted --> rejected
```

已插入的成果版本都不能原地修改内容列，包括 `draft`。`submitted`、`accepted` 和 `rejected` 同样不能改内容列。需要改内容时创建更高版本，新版本从 `draft` 重新提交。`accepted` 和 `rejected` 不回到 `draft`。自动审核走同一组审核记录和同一条迁移。验收见第 5.6 节。

## 7. 重试、幂等和重复成果

三层一起起作用。

1. 活动尝试唯一。`uq_workflow_step_runs_one_active` 拒绝同一实例、同一步骤上的第二条 `pending` 或 `running`。不同步骤可以同时活动。旧行仍是 `running` 时，必须先按第 8.1 节在同一事务里终态化，再插入新行。旧行已经是终态时，显式重试只插入新行。旧行保持 `running` 时，新行会被这个索引拒绝。
2. 幂等键唯一。`uq_workflow_step_runs_idempotency` 在重复提交同一个 `idempotency_key` 时冲突。服务返回已有尝试，不插入第二行。`attempt_number` 只表示第几次尝试，不代替幂等键。旧行终态后，它的幂等键仍然不能复用。
3. 完成态守卫。服务先锁实例，再锁节点行。只有当前状态是 `running` 才能写入成功结果。成果插入、节点改为 `succeeded`、实例状态更新在同一事务提交。实例何时可以汇总为 `succeeded` 或 `failed` 尚未在本文定义，见第 14 节。第二个完成请求看到终态后拒绝写入。`uq_artifact_versions_logical` 再挡住同一个版本号。恢复事务不是成功落库：它按第 8.1 节终态化旧的 `running` 行并插入新行，不把终态行改回 `running`。

已成功的步骤不能因为客户端更换幂等键就再执行一次。只有显式重试才分配新的尝试号和新的幂等键，并因此允许产生新的成果版本。

尝试号在锁住实例之后，对该实例和步骤取 `max(attempt_number) + 1`。唯一约束是并发兜底。冲突时整笔事务回滚。

失败和回滚：

- 数据库约束失败、状态不合法或锁超时，回滚当前事务，不留下半条成果或半个状态。恢复事务若在终态化之后插入新行失败，也整笔回滚，旧行回到原来的 `running`。
- 节点已经是 `failed`、`cancelled` 或 `succeeded` 时，不把该行改回 `pending` 或 `running`。
- 结果事务已经把节点写成 `failed` 或 `cancelled` 时，旧行保持该终态，随后的显式重试只插入新尝试。超时或进程中断使旧行仍停在 `running` 时，必须按第 8.1 节在同一事务内先终态化，再插入新尝试。两种情况都不把终态行改回 `running`，也不复用旧幂等键。

## 8. 模型调用的事务边界

6D-3A 和 6D-3B 不调用模型，也不实现节点恢复。以后的模型接入和节点执行使用短事务。正常的第一次执行是三段：

1. 短事务：按第 10 节的锁顺序锁住实例和节点，把节点写成 `running`，提交并释放锁。
2. 事务外：调用模型或执行节点工作。这段时间不持有数据库事务，也不持有行锁。
3. 短事务：重新锁住该节点。只有它仍是 `running`，才写入成果、审核记录和终态，然后提交。若它已经是终态，拒绝这次落库，不覆盖终态，也不把该行改回 `running`。

不允许在等待模型响应时持有 `SELECT FOR UPDATE` 或未提交事务。

### 8.1 超时和中断后的恢复

本节只处理旧行仍为 `running` 的超时或中断。旧行已经是 `failed`、`cancelled` 或 `succeeded` 时，显式重试不进入下面的状态检查；它只插入新的尝试行，并保留旧行。

`uq_workflow_step_runs_one_active` 不允许同一实例的同一步骤同时存在两条 `pending` 或 `running`。因此不能让旧行保持 `running`，再另插一条活动尝试。那样插入必然被活动唯一索引拒绝。

下面第 1 步到第 7 步是同一个短事务。插入新记录失败时，整个事务回滚，不能留下旧记录已经终态化、却没有新尝试的半完成状态。

1. 开启短事务。
2. 按第 10 节的锁顺序先锁定实例，再锁定需要恢复的旧节点执行记录，使用 `SELECT FOR UPDATE`。不先锁节点再回头锁实例或项目。
3. 检查旧执行记录的当前状态，防止并发恢复。只有它仍是 `running` 才继续。若已经不是 `running`，回滚并停止，不插入新行。
4. 用条件更新把这条 `running` 记录终态化为 `failed` 或 `cancelled`。更新必须带 `AND status = 'running'`。同一语句写入失败原因 `error_code`、恢复原因 `error_message`、结束时间 `finished_at` 和 `duration_ms`。`error_message` 不写密钥。受影响行数不是 1 则回滚。`running` 行已经有 `started_at`，终态值必须满足第 5.5 节的时间检查，包括 `finished_at >= started_at`。本恢复流程在 `failed` 或 `cancelled` 之后都继续插入新尝试，不能只改旧行就提交。取消整段流程并且不再创建新尝试，不是这条恢复事务；本文还没有定义完整的取消算法，见第 14 节。两种终态都不在活动索引的谓词里。
5. 确认旧记录的 `status` 已经不是 `pending` 或 `running`，因此不再满足 `uq_workflow_step_runs_one_active` 的谓词。
6. 插入新的执行记录。使用新的 `id`、新的 `attempt_number` 和新的 `idempotency_key`。尝试号在实例锁内取该步骤 `max(attempt_number) + 1`。不复用旧行的幂等键。`trigger` 为 `retry`。新行写成 `running`，并写入 `started_at`，提交后它是该步骤唯一的活动尝试。
7. 提交事务。第 4 步到第 6 步之间不提交。新行若违反活动唯一索引、尝试号唯一或幂等键唯一，整笔事务回滚，旧行恢复为原来的 `running`。
8. 事务外执行实际工作。这段时间不持有数据库事务，也不持有行锁。
9. 使用新的短事务保存执行结果。按同样的锁顺序锁住实例和新的节点行。只有新行仍是 `running` 才写入成果和终态。旧行保持第 4 步写下的终态。

同时还要满足：

- 旧执行记录一旦离开 `running`，不能再改回 `running`，也不能改回 `pending`。重试必须新增执行记录。
- 并发恢复由行锁和 `status = 'running'` 条件更新一起挡住。后到的事务等到锁之后会看到旧行已不是 `running`，必须退出，不能再次终态化，也不能再插入一条尝试。
- 原来的工作进程迟到上报时，重新锁住旧行，发现它已不是 `running`，必须拒绝落库。不能覆盖已经写下的终态，不能给旧行补写成果，不能把旧行改回 `running`。
- 6D-3A 只创建活动唯一索引和节点执行列。本节的恢复由以后的执行服务实现，不在 6D-3A 实现。

当前不创建模型供应商表。`ai_invocations` 留到模型接入阶段，只保存提供方名称、模型名、用途、状态、耗时和用量，不保存 API Key。

## 9. Workspace 隔离

七张新表的 `workspace_id` 都是 `NOT NULL`。查询索引以 `workspace_id` 开头。

跨父记录的闭合是：

- 选题必须和项目同工作区：`fk_content_ideas_project_workspace`。
- 实例必须和项目、选题、定义同工作区，并且选题属于该项目：`fk_workflow_instances_idea_project_workspace`。
- 节点执行的实例和步骤必须属于同一个定义版本：两组共用 `workflow_definition_id` 的外键。
- 成果的选题、项目、实例、节点和素材必须能沿复合外键对上。素材外键包含 `project_id`，不能把另一个项目的素材挂到本成果上。
- 父版本必须是同一逻辑成果。
- 审核记录在来源节点非空时，成果、来源实例和来源节点必须落在同一个 `workspace_id` 和同一个 `project_id`：`fk_review_records_version_project_workspace`、`fk_review_records_instance_project_workspace`、`fk_review_records_step_run_instance_workspace`。来源节点为空时没有实例和节点，审核记录的项目仍必须与成果相同。只比较 `workspace_id` 不够。

这些约束阻止数据库里的跨工作区拼接，也阻止审核来源在同一工作区内跨项目。它们不代替未来的登录和授权。

重复存放的 `project_id`、`workflow_definition_id` 不是第二份事实。复合外键迫使它们与父行一致，插入后不可修改。依赖顺序是定义到步骤，选题和定义到实例，实例到节点执行，节点执行到成果，成果到审核。唯一的自引用是 `artifact_versions.parent_version_id`。

## 10. 与现有表的关系

| 现有表 | 关系 |
| --- | --- |
| `workspaces` | 新表的工作区外键目标 |
| `projects` | 选题和实例的容器。项目归档规则不变 |
| `video_tasks` | 6D-3A 不引用。以后用独立关联表表达一个实例的多条成片任务 |
| `task_executions` | 继续只记录成片尝试。角色执行写入 `workflow_step_runs` |
| `assets` | 成果可选附件。先增加 `uq_assets_id_project_workspace`，再由成果表引用。不改素材列、版本和归档语义 |

成片状态机、执行同步、素材路径、素材版本和素材锁顺序都不在 6D-3A 改变。

将来同时写项目和内容行时，锁顺序是项目、选题、工作流实例，然后才是节点执行或成果。不在持有内容行锁之后再锁项目。

## 11. 6D-3A 实施范围

实施：

1. 一条新的 Alembic 迁移，`down_revision` 为 `e6b14c9f2a73`。
2. 按第 12 节的顺序建七张表，并给 `assets` 增加 `uq_assets_id_project_workspace`。
3. SQLAlchemy 模型与迁移一致。
4. 迁移测试确认旧五张表原有约束名称仍在，且新唯一约束和全部新外键存在。测试还要在数据库中执行第 5.3 节的 `prompt_key` 合法与非法样例，并确认同一工作区内跨项目的审核来源被拒绝、来源节点为空时可以插入。
5. 不插入选题、模板或成果种子。

不实施：

- 路由、服务、页面和模型调用。
- `users`、`workspace_members`、`agent_profiles`、`prompt_templates`、供应商配置表、`ai_invocations`。
- `workflow_instance_video_tasks`。
- n8n JSON、Redis、Celery、行级安全和触发器。
- 修改 `a2b4954af564`、`e6b14c9f2a73` 或已有业务表的列。

## 12. Alembic 顺序和风险控制

一条迁移内的对象顺序：

1. `workflow_definitions`
2. `workflow_steps`
3. `content_ideas`
4. `uq_assets_id_project_workspace`
5. `workflow_instances`，含 `uq_workflow_instances_id_project_workspace`
6. `workflow_step_runs`
7. `artifact_versions`，含自引用外键和 `uq_artifact_versions_id_project_workspace`
8. `review_records`

这个顺序没有跨表循环。`assets` 的唯一约束必须早于 `artifact_versions` 的素材外键。`review_records` 的三组外键依赖前两张表上的项目唯一约束，以及 `workflow_step_runs` 已有的 `uq_workflow_step_runs_id_instance_workspace`。

降级按相反顺序删除新表和外键，最后删除 `uq_assets_id_project_workspace`。实现阶段不对已有数据执行降级。

风险控制：

- 新迁移不改历史迁移文件。
- 升级后只读核对旧表的列、检查约束和原有索引名称。
- 用临时数据库验证跨工作区、跨项目、跨定义写入被拒绝，包括审核记录不能引用同一工作区内另一个项目的节点执行。
- 不在迁移中调用模型，不读取 API Key。
- 唯一约束创建失败时整段迁移回滚，不保留半套新表。

## 13. 审查意见处理结果

| 审查项 | 处理 |
| --- | --- |
| 统一七张表和表名 | 采用 `content_ideas`、`workflow_definitions`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records` |
| 不在实例上放单值 `video_task_id` | 选题和实例都没有该列。多个成片任务留到以后的关联表 |
| 成果区分类型、逻辑键、父版本和来源 | `artifact_type`、`artifact_key`、`parent_version_id`、`workflow_instance_id`、`producing_step_run_id` 已列入字段和唯一约束 |
| 同一选题下不同成果各自编号 | 唯一键是 `(workspace_id, content_idea_id, artifact_type, artifact_key, version)` |
| 模板 `slug + version`，已发布不可原地改步骤 | 版本身份由 `uq_workflow_definitions_workspace_slug_version` 和已发布部分唯一索引保证。不可原地修改交给第 5.2 节的 6D-3B 服务，数据库不强制 |
| 节点状态、触发、幂等、活动唯一、重试和回滚 | 第 5.5、6、7、8.1 节给出 PostgreSQL 约束和服务规则。恢复先终态化旧的 `running` 行 |
| 补齐跨工作区、项目和定义的复合外键 | 第 5 节列出每一组列对应关系，并为每个目标建同列唯一约束 |
| `assets` 不能只靠 `id` 主键承接复合外键 | 第 4 节增加 `UNIQUE (id, project_id, workspace_id)`，不改现有数据和已验收行为 |
| 拆开实例、节点、成果和审核记录的状态 | 第 6 节 |
| 审核支持人工、AI 和系统 | `reviewer_kind`、`reviewer_role`、`reviewer_ref`、`source_step_run_id` |
| 模型调用使用短事务领取、事务外调用、短事务落库 | 第 8 节。调用期间不持有行锁。超时恢复见第 8.1 节 |
| 当前不建供应商表 | `ai_invocations` 留到模型接入阶段 |
| 补上 `failed -> cancelled` | 第 1 节按 `archive_task` 的实现写明 |

## 14. 仍未由数据库强制的问题

- 成果内容列在插入后不可变，以及父版本必须是同一逻辑成果的直接前驱。合法的单行 `CHECK` 做不到。6D-3A 不实现、也不假装已经实现这两条。6D-3B 按第 5.6 节的十项验收、事务、选题行锁和条件更新保证。只要求父版本号小于新版本号是不够的，因为那仍允许 v3 指向 v1。
- 已发布工作流定义和步骤不可原地修改。数据库不阻止直接 `UPDATE`。6D-3B 按第 5.2 节拒绝，并配测试。
- 哪一条审核记录可以改变 `artifact_versions.status`，由服务在同一事务和行锁内决定。数据库允许多条审核历史。审核行一旦写入，服务不再改它指向的成果版本。
- 打开 `prompt_key` 时的符号链接不能由 `CHECK` 发现。6D-3B 按第 5.3 节把解析结果限制在 `prompts/` 根目录内。
- 实例何时汇总为 `succeeded` 或 `failed`、取消实例时如何处理仍在活动的子尝试，以及向已归档项目或选题写入新行，数据库都不能跨行保证。本文不把这三件事写成已经有完整算法。它们不增加表或列，执行服务实现前需要单独补规则和测试。
- `README.md` 和 `docs/PROJECT_OVERVIEW.md` 仍有「业务表未创建」的旧句。本次不改那些文件。
- 多审核者的汇总策略、步骤依赖图、登录用户和 `workflow_instance_video_tasks` 都不在 6D-3A。

这些限制不阻止建表。它们阻止把 6D-3A 理解成已经包含接口、恢复服务和模型调用。

## 15. 是否可以进入 6D-3A

可以进入 6D-3A 的数据库实现，范围只限第 11 节。

6D-3A 建立七张表、`assets` 的既定唯一约束、第 5 节的外键和 `CHECK`，包括审核记录的项目闭合、活动唯一索引和 `prompt_key` 检查。它不实现第 8.1 节的恢复服务，也不实现第 5.6 节的成果不可变和版本链验收。进入 6D-3A 不能理解成数据库已经保证成果内容不可变或父版本顺序。

开始写模型之前，仍需要人工确认本文。确认前不生成迁移，不改业务代码。

## 16. 第二轮审查整改

依据是 `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md`。该报告和第一轮报告都保留，不覆盖。

| 任务编号 | 第二轮报告中的对应问题 | 整改 | 正文 |
| --- | --- | --- | --- |
| P0-1 | P0-1，超时恢复与活动唯一索引冲突 | 旧 `running` 行先终态化为 `failed` 或 `cancelled`，再在同一事务插入新尝试。插入失败则整笔回滚。终态行不能回到 `running` | 第 5.5、6、7、8.1 节 |
| P1-1 | P1-2，审核来源可跨项目 | 成果、来源实例和来源节点用三组同列复合外键闭合到同一个 Workspace 和 Project。来源为空时实例和节点列都为空 | 第 5.4、5.6、5.7、9 节 |
| P1-2 | 第 7.2 节和第 9 节 P1-4，不可变与父版本顺序没有验收层 | 6D-3A 只承认数据库实际能保证的约束。6D-3B 用事务、选题行锁和条件更新满足十项验收，并列出测试 | 第 3、5.6、6、14 节 |
| P1-3 | P1-3，`prompt_key` 未限制 `prompts/`，且正则转义不能拦截 `..` | 给出 PostgreSQL 16 可执行的整段 `CHECK`、合法与非法样例。符号链接由服务层在打开文件时拒绝 | 第 5.3、5.5 节 |

七张表的名称和职责不变。不新增第八张表。`assets` 仍只增加 `uq_assets_id_project_workspace`。为审核记录准备的 `uq_workflow_instances_id_project_workspace` 和 `uq_artifact_versions_id_project_workspace` 是这两张新表上的外键目标，不是新表，也不改变已验收业务表。
