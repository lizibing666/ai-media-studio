# 数据设计

状态：设计已通过验收。SQLAlchemy 模型位于 `apps/api/app/models/`。初始迁移 `a2b4954af564` 已在本机数据库执行。五张业务表已创建。`e6b14c9f2a73` 为 `assets` 增加 `status`。P-02 迁移 `c8f2a91d4e70` 为素材增加选题、镜头和 MIME 字段，并为成果类型增加 `shot_image`。P-02 第二批迁移 `d4a91c70e2b8` 增加镜头拆分、镜头、素材需求和镜头素材关联表。P-02 第三批迁移 `e7c2b19a4f31` 增加图片生成任务表，并为素材来源增加 `generate`。P-03 第一批迁移 `f3a81c6d2e90` 增加视频生产任务表。P-03 第二批迁移 `b9d2e4a71c08` 增加配音任务表，并为素材 MIME 增加音频类型。P-03 字幕与成片迁移 `c4a8e21d90b3` 增加字幕轨和成片合成表，并为素材 MIME 增加 `application/x-subrip` 和 `video/mp4`。

本文档是表结构的依据。技术选型仍以 `docs/TECHNICAL_ARCHITECTURE.md` 为准。

## 原则

- 数据库使用 PostgreSQL 16。结构变更只通过 Alembic，访问层使用 SQLAlchemy 2，接口模型使用 Pydantic 2。
- 主键使用 UUID。时间使用 `timestamptz`。
- 业务行都带 `workspace_id`。子表用复合外键同时指向父记录和同一个工作区，避免把 A 工作区的任务挂到 B 工作区的项目上。
- 媒体文件留在 `storage/`。数据库只保存元数据和相对路径。
- API 密钥、口令和会话凭证不入库，也不写入错误信息、提示词摘要或日志字段。
- 状态取值用 `text` 加 `CHECK`，不用 PostgreSQL 原生枚举，避免以后追加状态时锁类型。
- 第一版不建触发器，不启用行级安全策略。状态是否允许变更，由以后的应用服务校验。

## 实体取舍

| 候选 | 结论 | 理由 |
| --- | --- | --- |
| User | 独立表，暂缓 | 当前只有本机一位使用者，没有登录。SaaS 阶段再引入 `users` 与 `workspace_members`。 |
| Workspace | 独立表，首批 | 这是数据隔离边界。即使现在只有一个本地工作室，也先落一行。 |
| Project | 独立表，首批 | 内容项目是视频任务和素材的容器，有自己的草稿、进行中、归档状态。 |
| VideoTask | 独立表，首批 | 一条项目可以有多次成片任务。任务有稳定 UUID 和独立状态机。 |
| TaskExecution | 独立表，首批 | 一次失败或重试是一行新记录。耗时、错误和提示词引用不能覆盖任务本身。 |
| Asset | 独立表，首批 | 对应早期草稿里的 `media_assets`。只保留一条素材表，不再并列第二张文件表。 |
| Agent | 不建表 | 研究、策划、写作、审阅继续放在 `agents/` 目录。视频任务用 `assignee_role` 记录负责工种。这不是 Agent 框架。 |
| PromptTemplate | 不建表 | 提示词正文以 `prompts/` 为来源，并进入 Git。执行记录只保存仓库内相对路径和内容指纹。 |

早期草稿中的研究内容、策划、稿件、审阅、发布任务和模型调用审计仍然保留为后续表，不进入首批迁移。n8n 的执行号记在 `task_executions.external_ref`，首批不单建 `workflow_runs`。

本版已确定的四项选择：

- 成功的视频任务可以重新执行，状态从 `succeeded` 回到 `queued`，并新增执行记录和素材版本。
- 首批不建 `users`。本地初始化只保证一行 `slug = local` 的工作区。
- 工种和提示词继续放在 `agents/` 与 `prompts/`，不建 `agent_profiles` 或 `prompt_templates`。
- 同一任务同时只有一条 `pending` 或 `running` 执行。应用在事务内检查；数据库用部分唯一索引兜底。新建或更新执行记录时，同步更新 `video_tasks.status`，两步处于同一事务。

## 关系

一个工作区包含多个项目。一个项目包含多个视频任务，也可以直接挂尚未归属任务的素材。一个视频任务有多次执行，每次执行从 1 开始编号。执行成功或人工上传后产生素材版本。素材必须属于项目；归属某次执行时，也必须属于该执行对应的任务和同一个工作区。

```mermaid
erDiagram
  workspaces ||--o{ projects : contains
  workspaces ||--o{ video_tasks : scopes
  workspaces ||--o{ task_executions : scopes
  workspaces ||--o{ assets : scopes
  projects ||--o{ video_tasks : has
  projects ||--o{ assets : owns
  video_tasks ||--o{ task_executions : attempts
  video_tasks ||--o{ assets : outputs
  task_executions ||--o{ assets : outputs
```

暂缓表与首批表的关系如下。验收前不创建右图中的表。

```mermaid
erDiagram
  users ||--o{ workspace_members : joins
  workspaces ||--o{ workspace_members : admits
  projects ||--o{ research_notes : collects
  projects ||--o{ content_plans : plans
  projects ||--o{ scripts : drafts
  scripts ||--o{ reviews : reviews
  projects ||--o{ publish_jobs : publishes
  task_executions ||--o{ ai_invocations : audits
```

## 首批表

公共约定：

- `id uuid` 主键。应用侧生成 UUID v4；列默认值使用 PostgreSQL 16 自带的 `gen_random_uuid()`，不额外安装扩展。
- 父表增加 `unique (id, workspace_id)`，供子表复合外键使用。`workspaces.id` 本身就是工作区标识。
- `created_at`、`updated_at` 均为 `timestamptz not null`，默认 `now()`。写入通过 ORM 维护 `updated_at`。
- 删除使用状态，不使用 `deleted_at`。首批没有物理删除接口。
- 路径只保存相对 `storage/` 的 POSIX 路径，例如 `videos/<workspace_id>/<project_id>/<task_id>/master-v1.mp4`。读写文件前必须先规范化路径，并确认最终路径仍在 `storage/` 根目录之内。

### workspaces

本地工作室边界。首批只准备一行。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 主键 | 工作区标识 |
| slug | text | 非空，全局唯一 | 稳定短名。本地种子值为 `local` |
| name | text | 非空 | 显示名。本地种子值为「个人工作室」 |
| status | text | 非空，`active` 或 `archived` | 工作区是否仍使用 |
| created_at | timestamptz | 非空 | 创建时间 |
| updated_at | timestamptz | 非空 | 更新时间 |

索引：`unique (slug)`。

### projects

一条内容生产项目。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 主键 | 项目标识 |
| workspace_id | uuid | 非空，外键到 `workspaces.id` | 所属工作区 |
| slug | text | 非空 | 工作区内短名，小写字母、数字和连字符 |
| title | text | 非空 | 项目标题 |
| summary | text | 可空 | 简短说明 |
| status | text | 非空 | `draft`、`active`、`archived` |
| created_at | timestamptz | 非空 | 创建时间 |
| updated_at | timestamptz | 非空 | 更新时间 |

约束与索引：

- `unique (id, workspace_id)`
- `unique (workspace_id, slug)`
- 索引 `(workspace_id, created_at desc)`

### video_tasks

项目下的一条视频任务。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 主键 | 任务的稳定标识，重试不更换 |
| workspace_id | uuid | 非空 | 所属工作区，必须与项目一致 |
| project_id | uuid | 非空 | 所属项目 |
| title | text | 非空 | 任务标题 |
| assignee_role | text | 非空，默认 `media` | `media`、`research`、`planner`、`writer`、`reviewer` 之一。只表示负责工种 |
| status | text | 非空 | 见视频任务状态机 |
| status_changed_at | timestamptz | 非空 | 最近一次状态变化时间 |
| created_at | timestamptz | 非空 | 创建时间 |
| updated_at | timestamptz | 非空 | 更新时间 |

约束与索引：

- 外键 `(project_id, workspace_id)` 指向 `projects(id, workspace_id)`
- `unique (id, workspace_id)`
- `unique (id, project_id, workspace_id)`，供素材同时指向任务、项目和工作区
- 索引 `(workspace_id, status)`
- 索引 `(project_id, created_at desc)`

### task_executions

视频任务的一次尝试。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 主键 | 执行记录标识 |
| workspace_id | uuid | 非空 | 所属工作区 |
| video_task_id | uuid | 非空 | 所属任务 |
| attempt_number | integer | 非空，大于 0 | 同一任务内从 1 递增 |
| status | text | 非空 | `pending`、`running`、`succeeded`、`failed`、`cancelled` |
| trigger | text | 非空 | `manual`、`n8n`、`retry` |
| started_at | timestamptz | 可空 | 实际开始时间。`pending` 必须为空 |
| finished_at | timestamptz | 可空 | 进入终态的时间。`pending` 与 `running` 必须为空 |
| duration_ms | bigint | 可空 | 耗时毫秒。有值时必须大于等于 0 |
| error_code | text | 可空 | 短错误码 |
| error_message | text | 可空 | 失败说明。禁止写入密钥、连接串和完整提示词 |
| prompt_key | text | 可空 | `prompts/` 下的相对路径 |
| prompt_sha256 | char(64) | 可空 | 所用提示词文件的 SHA-256 |
| external_ref | text | 可空 | 外部运行号，例如 n8n 执行号 |
| created_at | timestamptz | 非空 | 创建时间 |
| updated_at | timestamptz | 非空 | 更新时间 |

约束与索引：

- 外键 `(video_task_id, workspace_id)` 指向 `video_tasks(id, workspace_id)`
- `unique (video_task_id, attempt_number)`
- `unique (id, video_task_id, workspace_id)`，供素材复合外键使用
- 部分唯一索引 `(workspace_id, video_task_id) WHERE status IN ('pending', 'running')`，保证同一工作区的同一任务最多一条活动执行
- 索引 `(workspace_id, status, started_at desc)`
- 状态取值检查：`status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')`
- 时间形状由下面的 `CHECK` 保证

```sql
CHECK (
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

各状态对应的时间规则：

| 状态 | started_at | finished_at | duration_ms |
| --- | --- | --- | --- |
| pending | 空 | 空 | 空 |
| running | 非空 | 空 | 空 |
| succeeded、failed | 非空 | 非空 | 非空 |
| cancelled，且从未启动 | 空 | 非空 | 空 |
| cancelled，且已经启动 | 非空 | 非空 | 非空 |

`CHECK` 只看写入后的这一行，看不到修改前的状态，因此不能单独阻止终态被改回 `running`。`succeeded`、`failed`、`cancelled` 不得再变为 `pending` 或 `running`。应用在同一事务内拒绝这种更新；重试一律插入新的执行行。

创建执行记录、把已有执行改成活动或终态，以及更新 `video_tasks.status`，必须在同一个事务里提交。应用先检查该任务没有另一条 `pending` 或 `running` 记录，部分唯一索引负责挡住并发写入。

重试不修改失败行。应用新建下一号执行，并把任务状态改回 `queued`。

### assets

素材和产物的元数据。文件字节留在 `storage/projects`、`storage/audio`、`storage/videos`、`storage/covers`、`storage/assets`。

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | uuid | 主键 | 素材标识 |
| workspace_id | uuid | 非空 | 所属工作区 |
| project_id | uuid | 非空 | 所属项目 |
| video_task_id | uuid | 可空 | 由该任务产出时填写 |
| task_execution_id | uuid | 可空 | 由该次执行产出时填写 |
| kind | text | 非空 | `project_file`、`audio`、`video`、`cover`、`material` |
| logical_name | text | 非空 | 同一任务内的逻辑名，如 `master`、`cover` |
| version | integer | 非空，大于等于 1 | 该逻辑名的版本 |
| storage_path | text | 非空 | 相对 `storage/` 的路径。入库字符串不得为绝对路径，不得包含 `..` 或反斜杠 |
| byte_size | bigint | 非空，大于等于 0 | 写入前先读取文件大小 |
| format | text | 非空 | 容器或扩展名，如 `mp4`、`wav`、`png` |
| origin | text | 非空 | `upload`、`ffmpeg`、`manual`、`import`、`generate` |
| status | text | 非空，默认 `active` | `active` 或 `archived`。已有行迁移后为 `active` |
| checksum_sha256 | char(64) | 可空 | 文件指纹 |
| duration_ms | bigint | 可空，大于等于 0 | 音视频时长，由以后的 ffprobe 流程填写 |
| content_idea_id | uuid | 可空 | 关联选题。有值时必须属于同一项目和工作区 |
| shot_key | text | 可空 | 镜头键，如 `shot-01`。只允许字母、数字、点、下划线和短横线 |
| mime_type | text | 可空 | 文件 MIME。图片上传后填写。配音成功后填写 `audio/mpeg` 或 `audio/wav` |
| created_at | timestamptz | 非空 | 创建时间 |
| updated_at | timestamptz | 非空 | 更新时间 |

允许三种归属：

- 项目级素材：`video_task_id` 与 `task_execution_id` 都为空。
- 任务级素材：`video_task_id` 有值，`task_execution_id` 为空。
- 执行产物：`task_execution_id` 与 `video_task_id` 都有值，并且指向该任务下的那条执行记录。

`task_execution_id` 有值时，`video_task_id` 必须有值。项目、任务和执行记录都通过带 `workspace_id` 的复合外键约束，因此不能跨工作区拼接。任务级和执行产物还要指向本行 `project_id` 上的那条任务，避免同一工作区内挂错项目。

约束与索引：

- 外键 `(project_id, workspace_id)` 指向 `projects(id, workspace_id)`
- `content_idea_id` 有值时，外键 `(content_idea_id, project_id, workspace_id)` 指向 `content_ideas(id, project_id, workspace_id)`
- `video_task_id` 有值时，外键 `(video_task_id, project_id, workspace_id)` 指向 `video_tasks(id, project_id, workspace_id)`
- `task_execution_id` 有值时，外键 `(task_execution_id, video_task_id, workspace_id)` 指向 `task_executions(id, video_task_id, workspace_id)`
- 以上两处使用 PostgreSQL 默认的 `MATCH SIMPLE`。任一引用列为空时不检查该外键，项目级素材和未关联执行的任务素材因此可以写入。不能改成 `MATCH FULL`，否则会要求任务和外键列同时为空或同时有值，这两种素材会被拒绝。
- 检查约束：`status IN ('active', 'archived')`，约束名 `ck_assets_status`
- 检查约束：`task_execution_id IS NULL OR video_task_id IS NOT NULL`
- 检查约束：`storage_path` 非空，不以 `/` 开头，不包含 `..` 路径段，不包含反斜杠
- `unique (workspace_id, storage_path)`
- 部分唯一索引：任务产物为 `(video_task_id, kind, logical_name, version)`，其中 `video_task_id IS NOT NULL`
- 部分唯一索引：项目级素材为 `(project_id, kind, logical_name, version)`，其中 `video_task_id IS NULL`
- 索引 `(workspace_id, project_id, created_at desc)`

文件读写不信任库里的字符串本身。打开或写入前，应用把 `storage/` 根目录与 `storage_path` 做规范化；若结果仍含 `..`、变成绝对路径逃逸，或规范化后的真实路径不在 `storage/` 根目录内，则拒绝访问。符号链接也按规范化后的最终路径判断。

## 镜头拆分

P-02 第二批增加四张表。迁移 `d4a91c70e2b8` 可回滚，降级按相反顺序删表，不清理既有验收数据。

| 表 | 作用 |
| --- | --- |
| `shot_breakdowns` | 一份已通过脚本对应一次当前拆镜头结果。`unique (workspace_id, script_artifact_id)` |
| `script_shots` | 镜头序号、旁白、画面、场景、时长、景别、提示词、是否人工改过 |
| `shot_material_requirements` | 每个镜头一份图片素材需求 |
| `shot_asset_links` | 镜头与已有素材的关联。同一素材同时只能挂一个镜头 |

素材需求状态不入库，按关联素材和审核结果计算：`missing`、`linked`、`submitted`、`accepted`、`rejected`。关联时素材必须属于同一工作区和项目，选题为空或与镜头一致。正式关联以 `shot_asset_links` 为准，同时回写 `assets.content_idea_id` 和 `assets.shot_key`，兼容第一批字段。

## 图片生成任务

P-02 第三批增加 `image_generation_tasks`。迁移 `e7c2b19a4f31` 可回滚。降级删除该表，并把 `origin=generate` 的素材改回 `upload` 后恢复原来源约束。不清空验收数据。

| 字段 | 说明 |
| --- | --- |
| shot_id | 所属镜头。同一镜头同时只允许一条 `queued` 或 `running` |
| status | `queued`、`running`、`succeeded`、`failed` |
| prompt | 提交给供应商的提示词快照 |
| provider / model | 当时使用的提供方和模型名。不保存密钥 |
| image_count | 固定为 1 |
| provider_result_url | 供应商图片地址。只留在服务端，不返回给页面 |
| asset_id | 成功落盘并入库后的素材 |
| retry_count | 人工重试次数，最多 3 |
| provider_call_count | 实际调用供应商次数 |

密钥、基址和图片字节不入库。Base64 结果在落盘完成前暂存在 `storage/`。

## 视频生产任务

P-03 第一批增加 `video_production_jobs`。迁移 `f3a81c6d2e90` 可回滚。降级只删除该表，不清理验收数据，也不改 `video_tasks` 状态机。

| 字段 | 说明 |
| --- | --- |
| content_idea_id | 所属选题。同一选题同时只允许一条 `blocked` 或 `ready` |
| video_task_id | 同步创建的视频任务，创建时保持 `draft` |
| script_artifact_id | 创建时采用的已通过脚本 |
| breakdown_id | 该脚本当前拆镜头结果 |
| status | `blocked`、`ready`、`cancelled` |
| shot_count / required_shot_count / accepted_shot_count | 创建或刷新时的镜头图片快照 |

`ready` 只表示必填镜头图片已审核通过。配音完成也不等于成片成功。字幕和成片另表登记。

## 配音任务

P-03 第二批增加 `voice_generation_tasks`。迁移 `b9d2e4a71c08` 可回滚。降级删除该表，并把音频 MIME 约束恢复为仅图片。不清空验收数据。

| 字段 | 说明 |
| --- | --- |
| shot_id | 所属镜头。同一镜头同时只允许一条 `queued` 或 `running` |
| production_job_id | 可空。从生产任务发起时填写。查找、列表和批量生成按该字段区分新旧生产任务 |
| status | `queued`、`running`、`succeeded`、`failed` |
| narration | 提交给供应商的旁白快照。复用成功音频时必须与当前镜头旁白一致 |
| speaker | 当时使用的音色。不保存密钥 |
| provider / model | 当时使用的提供方和资源 ID。不保存密钥 |
| asset_id | 成功落盘并入库后的音频素材 |
| retry_count | 人工重试次数，最多 3 |
| provider_call_count | 实际调用供应商次数 |

密钥、基址和音频字节不入库。供应商音频在落盘完成前暂存在 `storage/`。只有校验通过的 hold 才能只保存重试；无效 hold 删除后可以重新合成。落库为 `queued` 的任务必须能被再次拉起。未配置时不写静音文件。已取消的生产任务不能继续生成或重试配音。取消后新建的生产任务使用自己的配音任务，不复用旧任务的失败、排队或取消状态。同一镜头若已有可用成功音频，且旁白仍与当前镜头一致，新任务只复用该音频，不二次调用供应商。旁白变更后旧音频不再视为当前成功配音。未绑定 `production_job_id` 的历史任务仍按原取消规则处理：该拆镜头下生产任务全部取消时拒绝继续生成。

## 字幕轨

P-03 字幕批次增加 `subtitle_tracks`。迁移 `c4a8e21d90b3` 可回滚。每个生产任务最多一条字幕轨。字幕正文来自镜头旁白，不调用额外付费接口。

| 字段 | 说明 |
| --- | --- |
| production_job_id | 所属生产任务 |
| asset_id | 落盘后的 SRT 素材 |
| status | `ready`、`failed` |
| language | 当前固定 `zh-CN` |
| cue_count | 字幕条数 |
| body | SRT 正文 |

## 成片合成

同一迁移增加 `video_compose_jobs`。每个生产任务最多一条合成记录。本地质量检查通过不等于产品验收。

| 字段 | 说明 |
| --- | --- |
| production_job_id | 所属生产任务 |
| visual_style | `documentary_motion`、`tech_3d`、`character_2d3d` |
| status | `queued`、`running`、`succeeded`、`failed` |
| qc_status | `pending`、`passed`、`failed` |
| qc_report | 本地 ffprobe 检查结果，不含密钥 |
| subtitle_track_id | 使用的字幕轨 |
| output_asset_id | 成片 MP4 素材 |
| duration_ms | 成片时长 |

## 状态机

项目状态只描述内容容器：

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> active
  active --> archived
  draft --> archived
  archived --> active
```

视频任务状态：

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> queued
  draft --> cancelled
  queued --> running
  queued --> cancelled
  running --> succeeded
  running --> failed
  running --> cancelled
  failed --> queued: 重试
  failed --> cancelled
  succeeded --> queued: 重新执行
```

`cancelled` 没有出边。`succeeded` 可以重新执行，重新执行生成新的执行记录和新的素材版本，不覆盖旧版本。

允许的任务迁移：

| 当前 | 可以变为 |
| --- | --- |
| draft | queued、cancelled |
| queued | running、cancelled |
| running | succeeded、failed、cancelled |
| failed | queued、cancelled |
| succeeded | queued |
| cancelled | 无 |

执行记录跟随任务，不单独表达业务重试：

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> running
  pending --> cancelled
  running --> succeeded
  running --> failed
  running --> cancelled
```

`succeeded`、`failed`、`cancelled` 是执行行的终态，没有回到 `pending` 或 `running` 的边。时间字段必须符合 `task_executions` 的 `CHECK`。同一任务的活动执行同时只保留一条，由应用事务和部分唯一索引一起保证。

## SaaS 预留

隔离方式是共享库、共享 `public` 模式、行上的 `workspace_id`。不为每个工作室单独建 schema 或数据库。

首批已经固定的扩展点：

- 每张业务表都有 `workspace_id`，查询条件从工作区开始。
- 复合外键保证项目、任务、执行和素材不能跨工作区拼接。
- 列表索引以 `workspace_id` 开头。
- 文件路径带工作区标识，同一磁盘上的工作室目录彼此分开。

暂缓到出现登录和多工作室之后：

- `users`：`id`、`email`、`display_name`、`status`、时间戳。邮箱按小写比较并全局唯一。密码哈希、刷新令牌和 API 密钥仍不放进这张表，认证方案另计。
- `workspace_members`：`(workspace_id, user_id)` 主键，角色先保留 `owner` 与 `member`。
- 行级安全策略。当前只有本机数据库角色，启用策略没有对应的应用身份。
- 计费、邀请和工作室切换界面。

## 首批与暂缓

验收通过后的第一次迁移只创建：

1. `workspaces`
2. `projects`
3. `video_tasks`
4. `task_executions`
5. `assets`

暂缓，等对应产品阶段再设计字段细节并迁移：

| 表 | 何时再考虑 |
| --- | --- |
| `users`、`workspace_members` | 出现登录和多工作室 |
| `research_notes`、`content_plans`、`scripts`、`reviews` | 内容流程阶段 |
| `publish_jobs` | 发布流程阶段 |
| `ai_invocations` | 模型适配层阶段。只记录提供方、模型名、用途、用量和结果摘要 |
| `agent_profiles` | 只有当工作区需要覆盖 `agents/` 里的默认工种说明时 |
| `prompt_templates` | 只有当提示词改为界面编辑、不再以 `prompts/` 为来源时 |
| `workflow_runs` | 只有当 n8n 运行无法再用 `external_ref` 表达时 |

`ai_invocations` 将来可以关联 `task_executions`。该表没有密钥列。

## 迁移与初始化策略

初始迁移是 `apps/api/alembic/versions/a2b4954af564_create_core_business_tables.py`。该修订已执行到 `head`，没有写入种子数据。

验收通过并开始实现时：

1. 先写 SQLAlchemy 模型，再生成一条 Alembic 迁移。顺序按外键依赖：工作区、项目、视频任务、执行记录、素材。
2. 迁移只建表、检查约束、外键和索引。不插入业务项目、任务或素材。
3. 本地工作区用单独的幂等初始化：若不存在 `slug = local` 的行，则插入名称「个人工作室」、状态 `active` 的一行。已有行的名称和状态保持不变。初始化不读取、不写入 API 密钥。
4. 降级按相反顺序删除这五张表。降级只适用于还没有需要保留的数据的开发库。实现阶段不得对现有数据卷执行 `docker compose down -v`。
5. 不在这次设计之后自动执行 `alembic upgrade`。

模型调用、FFmpeg 处理和 n8n 工作流仍按后续阶段接入。它们可以读写上述表，但不改变「文件不入库、密钥不入库」。
