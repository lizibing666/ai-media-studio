# 技术架构

本文档是技术选型的唯一依据。其他文档与此冲突时，以本文档为准，并同时修正冲突文档。

## 运行环境

- Apple M3，16GB 统一内存，macOS 14，arm64
- Python 3.12.16：`/opt/homebrew/bin/python3.12`
- Node.js 22.18.0，npm 10.9.3
- Docker Desktop 29.10.2，Docker Compose 5.8.1
- Docker Desktop 虚拟机内存上限 4GB
- FFmpeg 与 ffprobe 已安装在 `~/.local/bin`

macOS 自带 Python 3.9.6 只保留给系统，项目不使用、不修改。

### Cursor Cloud Agents（Ubuntu）

Mac 关机后，自主研发在 **Cursor Cloud Agents** 上继续。仓库用 `.cursor/environment.json` 声明云端环境，与 macOS 本机并行，不替代本机 `.env` 和产品库。

| 阶段 | 配置 | 作用 |
| --- | --- | --- |
| 安装 | `install` | `scripts/rnd/cloud-bootstrap.sh`：安装 `python3.12-venv`、`ffmpeg`、`docker.io`、`acl`，配置 Docker 组与 socket ACL，并运行 `setup-worktree.sh`。不复制 `.env`，不迁移正式 PostgreSQL |

后端 pytest **必须**经 `scripts/rnd/run-checks.sh --backend` 或 `scripts/rnd/with-isolated-test-db.sh`：脚本在随机本机高端口拉起一次性 `postgres:16.16-alpine3.25` 容器，执行 `alembic upgrade head` 与 `app.cli.init_workspace`，再跑测试，退出时删除容器。不在 `install` 里启动长期数据库。

任务说明镜像在 Git 中的 `docs/rnd/TASK_LEDGER.md`。权威控制开关、任务状态与授权、活动任务、租约和审查结论在 orphan 分支 `rnd-state`（只含 `state.json`），由脚本普通推送更新。远程分支尚不存在时读取合成为 `paused`；`set-control.sh init-paused` 可在授权下创建并保持 `paused`，`resume` 是设为 `running` 的路径。`tmp/rnd-state/`、`tmp/rnd-logs/` 在 Agent 重启后可能为空，开工前运行 `scripts/rnd/bootstrap-from-git.sh`。细则见 `docs/rnd/CLOUD_AGENT.md` 与 `docs/rnd/LOOP.md`。

云端独立审查默认走 Cursor 独立审查 Agent，流程见 `docs/rnd/CODEX_REVIEW.md` 与 `docs/rnd/LOOP.md`。开发 Agent 与审查 Agent 必须分离；审查 Agent 使用独立上下文，自行核对仓库、指纹和日志，不能只复述开发结论。审查不通过时由开发整改，再由独立审查复审。Codex 与 DeepSeek 审查调用当前暂停：`invoke-ai-review.sh` 保持默认关闭，不作为本阶段审查路径。受控 Resume 真实运行测试方案见 `docs/rnd/RESUME_TEST_PLAN.md`，方案尚未执行。总控 Automation 的触发器、权限、仓库和 Prompt 核对见 `docs/rnd/AUTOMATIONS.md`；草稿未启用。

总控派发计划由 `scripts/rnd/dispatch-plan.sh` 输出。它只读共享状态，给出开发 Agent 与独立审查 Agent 的分离步骤、审查失败后的整改复审、以及下一步命令。`running` 时 `spawn` 合同至少包含 `role`、`must_separate_from`、`checkout`、`prompt`、`collect_command`、`forbidden`。`paused` 时退出码 3 并 `refuse`，`spawn.role` 为 `none`。该脚本不创建 Cloud Agent，不调用 `resume`，不写 `rnd-state`。实际派工仍走 `dispatch.sh once`；创建或更新 PR 走已有的 `pr-pipeline.sh create-or-update`。`paused` 时总控不把 `bootstrap-from-git.sh` 或 `progress.sh boot` 的退出码 3 当成成功，改跑独立只读巡检 `scripts/rnd/inspect.sh`。该脚本不执行 boot 或 bootstrap，直接读取开关、活动任务、开放 PR、CI 和遗留任务，并报告调度入口的预期拒绝规则。

生命周期登记与结果回收由 `scripts/rnd/agent-handoff.sh` 衔接。总控按 `spawn` 合同在平台侧创建 Cloud Agent 后，用 `record-spawn` 登记角色与 Agent ID，用 `collect` 回收结构化结果，用 `next` 给出下一步：开发完成进入独立审查，审查失败进入开发整改再独立复审，审查通过进入已有的 `pr-pipeline.sh create-or-update`、`monitor-ci`、`merge-if-ready`（默认 dry-run，绑定 `expected_head_sha`），合并完成提示台账结清与下一次 dispatch。`heartbeat` 仅租约持有者可续租；`timeout-recover` 在租约过期后标记可续跑或在超过 `max_retries` 时 blocked。仓库脚本不能调用 Cursor 平台 CreateAgent，本衔接层不假装已经创建了 Cloud Agent。`paused` 时 `plan`/`next` 退出码 3，写入类子命令拒绝且不写共享状态。

## 组件

```text
apps/web (Vue 3 + TypeScript + Vite)
        |
        | HTTP
        v
apps/api (FastAPI + Pydantic 2 + SQLAlchemy 2)
        |
        +--> PostgreSQL 16
        +--> AI 适配层 --> 国内云端模型 API
        +--> FFmpeg / ffprobe
        |
n8n --> 调用本机 API 或接收工作流结果
```

| 组件 | 位置 | 职责 |
| --- | --- | --- |
| Web | `apps/web` | 工作室界面；蓝黑科技设计规范与外壳见 `docs/architecture/UI-01_DESIGN_SYSTEM.md`；工作台首页口径见 `docs/architecture/UI-02_WORKBENCH.md` |
| API | `apps/api` | 业务接口、校验、持久化和媒体任务入口 |
| 共享约定 | `packages/shared` | 前后端共用的稳定约定，当前为空 |
| 职责目录 | `agents/research`、`planner`、`writer`、`reviewer` | 存放对应职责的说明和提示，不引入编排框架 |
| 工作流 | `workflows/n8n` | 可版本化的 n8n 流程定义 |
| 提示词 | `prompts` | 可审查的提示词模板 |
| 媒体存储 | `storage/` | 本地项目与音视频产物。P-02 图片文件写入 `storage/assets/`，经鉴权接口读取，不把该目录挂成公开静态树。配音试听写入 `storage/auditions/`，不进 Git |
| 容器定义 | 根目录 `docker-compose.yml` | PostgreSQL 与 n8n |
| 镜像定义 | `infrastructure/docker` | 以后的 Dockerfile，当前为空 |
| 研发配置 | `.cursor/`、`AGENTS.md`、`scripts/rnd/`、`docs/rnd/` | 项目 Rules、研发 Agent、检查脚本和台账。`scripts/rnd/lib/` 是研发脚本共用的 Python 3.12 标准库实现，`scripts/rnd/tests/` 是研发脚本回归测试。`scripts/rnd/dispatch-plan.sh` 只输出总控派发计划，不创建 Cloud Agent。`scripts/rnd/agent-handoff.sh` 登记 Agent 生命周期、回收结果并给出下一步，同样不创建 Cloud Agent。`scripts/rnd/inspect.sh` 输出独立只读巡检报告，不执行 boot、bootstrap 或调度写入。不引入新的业务服务、依赖或 Agent 框架。合同见 `docs/architecture/AI_RND_SYSTEM.md` |

## 数据与接口

- ORM 使用 SQLAlchemy 2，迁移使用 Alembic，请求和响应使用 Pydantic 2。
- 数据库只有 PostgreSQL。连接串来自 `DATABASE_URL`。
- 表结构以 `docs/DATABASE_DESIGN.md` 为准。迁移按 Alembic 链执行，当前 head 为 `c4a8e21d90b3`。
- 不设置 Redis、消息队列或独立缓存服务。
- 提示词读取只面向本机上的单一本地工作区。进程启动时从服务端配置的绝对路径逐段打开根目录并持有该目录描述符；请求不能改根目录、路径或项目。默认根是仓库 `prompts/`。合同见 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` 第 3 节。
- 手动重试在返回响应前提交自己的事务。同一把幂等键回放已有的直接后继；提交结果不确定时不自动再写。隔离级别保持 PostgreSQL 默认的 `READ COMMITTED`。合同见同一计划第 1 节。
- 人工取消与人工恢复见同一计划第 2 节。取消关闭整个实例的活动 attempt；恢复在同一事务里终态化旧 `running` 并插入新 attempt。人工取消与人工恢复已于 2026-12-21 正式验收。执行租约、心跳和回收器已实现，默认关闭；OI-05 在人工验收前保持部分解决。

## AI 适配层

业务代码不直接依赖某一家模型厂商的 SDK。API 内的适配层由环境变量选择提供方、基址和模型名：

- `AI_PROVIDER`
- `AI_API_BASE_URL`
- `AI_API_KEY`
- `AI_MODEL`
- `AI_DEEPSEEK_THINKING`：仅当 `AI_PROVIDER=deepseek` 时生效，默认 `disabled`，允许 `disabled` 或 `enabled`

适配层不使用供应商 SDK。它用标准库向 OpenAI 兼容的 `POST {AI_API_BASE_URL}/chat/completions` 发送 JSON：`model`、`temperature=0.4`、system/user 两条 messages。只有 DeepSeek 请求额外发送官方参数 `thinking.type`。其他 provider 即使设置了 `AI_DEEPSEEK_THINKING` 也不会收到该字段。占位配置或非法思考模式取值视为未配置，返回 503，不写成果。HTTPS 基址可用；HTTP 只允许 `127.0.0.1` 或 `localhost`，供隔离测试桩使用。超时 60 秒，失败不自动重试。密钥不进入响应、错误信息和日志。

P-01 用该适配层从选题生成脚本草稿：`POST /api/v1/content-ideas/{idea_id}/scripts/generate`。正文来自模型返回，保存为 `artifact_type=script`、`artifact_key=generated-script`、`status=draft`。提交和人工审核仍走既有成果接口。`GET /api/v1/ai/status` 只报告是否已配置、提供方和模型名。提示词是 `prompts/writer/script.md`。本批不建 `ai_invocations`，不新增迁移。2026-12-22 已用本机 DeepSeek 配置完成一次真实生成验收，记录见 `docs/architecture/P-01_REAL_GENERATION_ACCEPTANCE.md`。

图片生成与文本模型分开配置，避免把 chat completions 当成出图接口：

- `IMAGE_PROVIDER`
- `IMAGE_API_BASE_URL`
- `IMAGE_API_KEY`
- `IMAGE_MODEL`

`GET /api/v1/ai/image-status` 只报告是否已配置、提供方和模型名，不返回密钥和基址。P-02 第三批通过独立图片适配层调用火山方舟 `POST {IMAGE_API_BASE_URL}/images/generations`。本阶段代码和测试只用本地桩，不调用真实付费 API，也不用占位图冒充生成结果。人工上传和手动关联继续保留。合同见 `docs/architecture/P-02_IMAGE_GENERATION_PLAN.md`。

项目不部署 Ollama，也不在本机加载大模型。

## 本地图片上传

P-02 增加 `python-multipart`，供 FastAPI 接收 multipart 上传。上传只接受 PNG、JPEG、WebP、GIF，核对扩展名、Content-Type 和文件魔数，单文件不超过 8 MiB。文件落在 `storage/assets/{workspace_id}/{project_id}/{asset_id}.{ext}`，数据库只保存元数据。读取接口在打开前重新校验路径。图片审核复用 `artifact_versions` 与 `review_records`，新增成果类型 `shot_image`。迁移 `c8f2a91d4e70` 可回滚，不清空既有数据。

## 脚本拆镜头

P-02 第二批只对 `accepted` 脚本拆镜头。文本模型继续走既有 `AI_*` 适配层，提示词是 `prompts/director/shot-breakdown.md`。模型输出必须是 JSON，经 Pydantic 校验后才写入 `shot_breakdowns`、`script_shots` 和 `shot_material_requirements`。超时、空内容和格式错误不写镜头。重复提交返回已有结果。存在人工修改或已关联素材时，重新拆分必须 `confirm_replace=true`。镜头可编辑、调序、增删。素材关联复用第一批上传文件，并校验项目、脚本、镜头归属。迁移 `d4a91c70e2b8` 可回滚。本批不调用真实出图 API，不进入 FFmpeg。页面入口是 `/shots`。

## 镜头图片生成

P-02 第三批把镜头图片需求接到独立图片任务。每个任务默认生成 1 张。状态只有 `queued`、`running`、`succeeded`、`failed`。重复点击复用活动任务或已成功任务。下载或落盘失败保留供应商结果，重试只回收该结果。超时且结果不明时，未确认不得再次调用供应商。成功后写入 `origin=generate` 的素材并关联镜头，不自动提交审核，不进入 FFmpeg。迁移 `e7c2b19a4f31` 可回滚。

## 视频生产任务

P-03 第一批在已通过脚本和拆镜头之后建立最小生产任务。新表 `video_production_jobs` 绑定选题、已通过脚本、当前拆镜头结果和一条 `draft` 状态的 `video_tasks`。状态只有 `blocked`、`ready`、`cancelled`。`ready` 只表示每个必填镜头都有已通过图片，不是配音完成，也不是成片成功。同一选题同时只保留一条未取消任务。页面入口是 `/productions`。迁移 `f3a81c6d2e90` 可回滚。合同见 `docs/architecture/P-03_VIDEO_PRODUCTION_PLAN.md`。

语音合成与文本、图片分开配置：

- `TTS_PROVIDER`
- `TTS_API_BASE_URL`
- `TTS_API_KEY`
- `TTS_MODEL`
- `TTS_SPEAKER`

`GET /api/v1/ai/voice-status` 只报告是否已配置、提供方、模型名和音色，不返回密钥和基址。系统设置页只读展示该状态，不提供密钥填写。P-03 第二批通过独立语音适配层调用火山引擎 `POST {TTS_API_BASE_URL}/api/v3/tts/unidirectional`。本机零付费路径使用 `TTS_PROVIDER=macos-say`：在 macOS 上调用系统 `say` 生成真实语音，再用本机 FFmpeg 转成 MP3。该路径不需要密钥，不调用云端接口，也不引入本地大模型。`local-stub` 仍只用于测试。成功后把 MP3 写入 `storage/audio/`，并登记 `kind=audio` 的素材。未配置时返回 503，不用静音文件、提示音或测试桩冒充配音。本批没有后台工人，落库为 `queued` 的任务必须能被再次 start 或 retry 拉起。只有校验通过的 hold 才能只保存重试；无效音频删除 hold 后可以重新合成。已取消的生产任务不能再通过生成或重试调用供应商。取消后新建的生产任务按自己的 `production_job_id` 重新配音，不复用旧任务的失败、排队或取消记录；已有可用成功音频且旁白仍与当前镜头一致时只复用、不二次调用供应商。镜头旁白变更后，旧旁白音频不再视为当前成功配音，未确认不得重新调用供应商，确认后才生成新旁白音频。历史任务和素材保留。云端付费配音验收仍需产品负责人单独授权。本机系统语音成片不等于云端 TTS 验收，配音完成不等于成片成功。合同见 `docs/architecture/P-03_VOICEOVER_PLAN.md`。

多供应商试听与导演选音是独立能力，不改成片 `TTS_*` 配音路径。试听配置使用 `TTS_ALIYUN_*`、`TTS_VOLCENGINE_*`、`TTS_ELEVENLABS_*`。合成前必须确认免费额度且超额不会后付费；无法确认则跳过该供应商。火山引擎试听默认展示官方确认的小天 3.0 音色，但当前适配层使用 `seed-tts-2.0`，且官方文档写明免费余量用尽后自动后付费，因此本批停止真实合成。试听文件写入 `storage/auditions/`，不覆盖 `storage/audio/` 和成片。ElevenLabs 仅用于本批内部非商业试听对比，仍走统一适配层，不引入 SDK。合同见 `docs/architecture/P-03_TTS_AUDITION_PLAN.md`。页面入口 `/voice-auditions`。

## 字幕与 FFmpeg 成片

P-03 字幕与成片 MVP 在镜头图片已通过且每个镜头有当前旁白配音后，按镜头旁白生成 SRT，写入 `storage/projects/`，再按镜头画面描述选择 `documentary_motion`、`tech_3d` 或 `character_2d3d`，用本机 FFmpeg 把静帧做成对应运镜并拼接。优先把字幕烧进画面；若本机 FFmpeg 不能烧字幕，则封装 `mov_text` 字幕轨。成片写入 `storage/videos/`，并用 ffprobe 检查视频流、音频流、时长和字幕文件。`POST /api/v1/video-productions/{job_id}/assemble` 串联字幕和合成。任务 `ready`、配音完成或本地质量检查通过都不等于产品验收。迁移 `c4a8e21d90b3` 可回滚。合同见 `docs/architecture/P-03_FILM_MVP_PLAN.md`。零付费验收准备见 `docs/architecture/P-03_FILM_MVP_ACCEPTANCE.md`。

## 容器

根目录 `docker-compose.yml` 声明两个服务：

- `postgres:16.16-alpine3.25`，发布到 `127.0.0.1:5432`，内存限额 512MB，数据卷 `postgres_data`
- `n8nio/n8n:3.6.5`，发布到 `127.0.0.1:5678`，内存限额 1024MB，数据卷 `n8n_data`

版本在 2026-12-17 核对。PostgreSQL 标签来自 Docker Hub `library/postgres`，更新时间 2026-12-16，含 arm64。n8n 3.6.5 是 GitHub `n8n-io/n8n` 的 `stable` 发布（2026-12-16）；3.7.1 仍是预发布，因此没有选用。Docker Hub 上 `n8nio/n8n:3.6.5` 含 arm64。两个服务限额合计 1536MB，低于 Docker Desktop 的 4GB 虚拟机上限。两个服务已在本机运行。数据模型设计阶段不重启容器，也不清理数据卷。

## 明确不做

- 不修改系统 Python 和系统级软链接
- 不引入 Redis、Ollama、Celery 或未经确认的 Agent 框架
- 不把 `.cursor/agents/` 研发角色和 `agents/` 内容生产职责混用
- 不把真实密钥、音视频和封面放进 Git
- 不在应用代码不存在时编写假装可用的接口
