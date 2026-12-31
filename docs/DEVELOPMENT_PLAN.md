# 开发计划

每个产品阶段结束都停下来做人工验收。验收通过前不开始下一产品阶段。已授权范围内的普通研发任务按 `origin/rnd-state` 中的任务状态和授权推进。`docs/rnd/TASK_LEDGER.md` 是镜像。

## 阶段 0：环境

状态：已完成。

本机已具备 Python 3.12.16、Node.js 22、npm、Git、Docker Desktop、Docker Compose、FFmpeg 和 ffprobe。Docker 虚拟机内存上限为 4GB。

## 项目骨架

状态：已验收，并作为第一次提交保留。

交付目录、Cursor 总规则、项目文档、`.env.example`、`.gitignore` 和 Compose 结构。

## 阶段 1：前后端基础工程

状态：已验收。

交付 FastAPI 健康检查、Alembic 空目录、Vue 3 工作室首页和固定版本的 Compose 镜像。首页使用明确标记的模拟数据。

## 阶段 2：数据与容器首次启动

状态：已完成。

PostgreSQL 与 n8n 已在本机启动。后端已能读取项目根目录 `.env` 并连接数据库。

## 阶段 3：核心业务模型

状态：已验收。

`docs/DATABASE_DESIGN.md` 确定首批表为工作区、项目、视频任务、执行记录和素材。

## 阶段 4A：SQLAlchemy 模型

状态：已验收。

五张首批表的 SQLAlchemy 模型已实现，并用元数据测试核对约束。

## 阶段 4B：初始迁移

状态：已执行。

初始迁移 `a2b4954af564` 已升级到 `head`。五张业务表已创建，没有种子数据，没有执行 `downgrade`。

## 阶段 4：内容流程

状态：未开始。

研究、策划、写作和审阅围绕项目数据形成可追踪记录。提示词放在 `prompts/`，职责说明放在 `agents/`。

## 阶段 5：媒体与自动化

状态：部分完成。P-02 第一批已实现本地图片上传、校验、存储、预览和素材审核。P-02 第二批已实现已审核脚本拆镜头、镜头管理和素材关联。P-02 第三批已实现镜头图片生成任务、校验落盘和自动关联，等待人工验收。真实付费出图尚未执行。P-03 第一批已实现视频生产任务创建、就绪检查、刷新和取消，页面入口 `/productions`。P-03 第二批已实现配音适配层、音频落盘和生产页试听，测试使用本地桩。真实付费配音尚未执行。P-03 字幕与 FFmpeg 成片 MVP 已实现按旁白生成 SRT、按内容选择视觉风格、本地合成 MP4 和质量检查；测试使用本地桩。成片审核、发布和 n8n 流程仍未开始。合同见 `docs/architecture/P-02_IMAGE_ASSET_PLAN.md`、`docs/architecture/P-02_SHOT_BREAKDOWN_PLAN.md`、`docs/architecture/P-02_IMAGE_GENERATION_PLAN.md`、`docs/architecture/P-03_VIDEO_PRODUCTION_PLAN.md`、`docs/architecture/P-03_VOICEOVER_PLAN.md` 和 `docs/architecture/P-03_FILM_MVP_PLAN.md`。零付费验收准备见 `docs/architecture/P-03_FILM_MVP_ACCEPTANCE.md`，该记录不是产品验收通过。

## 阶段 6A：本地工作区初始化

状态：等待验收。

在现有 `workspaces` 表中幂等创建 `slug = local`、名称为「个人工作室」、状态为 `active` 的一行。不新增迁移，不修改表结构。

## 阶段 6B：项目管理 API

状态：等待验收。

提供本机 local 工作区内的项目创建、列表、详情、修改和归档。不新增迁移，不修改表结构。

## 阶段 6C：视频任务管理 API

状态：等待验收。

提供本机 local 工作区内的视频任务创建、列表、详情、修改和归档。归档写入 `cancelled`。不新增迁移，不修改表结构。

## 阶段 6D-1：任务执行记录 API

状态：等待验收。

登记、查询和流转任务执行记录，并在同一事务中同步任务状态。不调用模型或 n8n，不创建素材，不修改表结构。

## 阶段 6D-2A：素材状态与归档锁

状态：等待验收。

为 `assets` 增加 `status`，取值为 `active` 或 `archived`，默认 `active`。项目归档先锁定项目行；任务归档先锁定项目行，再锁定任务行。不提供素材登记、上传或关联接口。

## 阶段 6D-2B：素材管理 API

状态：等待验收。

登记、查询、修改、归档和关联素材元数据。版本在项目行锁内分配，写操作锁定顺序为项目、任务、素材。不读取、创建或删除文件，不调用模型或 n8n，不新增迁移。

## 阶段 6D-2C：素材并发与安全验收

状态：等待验收。

复核素材创建、关联和归档的并发结果、路径校验和事务回滚。不新增接口，不修改表结构。

## 阶段 6D-4：工作流可靠性与安全加固

合同见 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`，未关闭事项见 `docs/architecture/6D-3_OPEN_ITEMS.md`。

- 6D-4A 重试幂等与执行回归：已正式验收。
- 6D-4C 提示词根与读取接口：已正式验收。
- 6D-4B 人工取消与人工恢复：已正式验收（2026-12-21）。依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md`，实施记录见 `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md`。
- OI-51、OI-52、OI-53（非法 UTF-8 请求体、取消 409 文案、提交冲突文案）：已正式验收关闭（2026-12-21）。依据 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW_R2.md`，记录见 `docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md`。
- 自动超时、租约、心跳和 worker 失联：已实现迁移 `b7e4c1a90d25`、清理锁、凭证、心跳、回收器和控制台接入。工作室库已升级。本地独立实现审查通过，整改已复测。等待人工验收，OI-05 保持部分解决，不关闭。
- 真实模型接入：P-01 已实现适配层和脚本草稿生成。2026-12-22 已完成一次真实 DeepSeek 生成验收，脚本已人工审核通过。P-02 第一批已实现图片上传和审核。P-02 第二批已实现已审核脚本拆镜头、镜头管理和素材需求关联。P-02 第三批已实现图片生成任务和镜头页入口，真实付费出图尚未验收。

## 阶段 6：模型接入

状态：部分完成。P-01 已实现统一适配层和「选题 → 脚本草稿」接口与选题中心入口。DeepSeek 请求默认关闭思考模式。2026-12-22 已完成一次真实 DeepSeek 脚本生成，脚本已人工审核通过。P-02 第一批已实现图片上传、存储、预览和审核。P-02 第二批已实现已审核脚本拆镜头、镜头管理、素材需求清单和素材关联。P-02 第三批已实现图片生成适配层、任务表和镜头页生成入口，测试使用本地桩。P-03 第一批已实现视频生产任务链路，页面入口 `/productions`。P-03 第二批已实现配音适配层和音频落盘，测试使用本地桩。合同见 `docs/architecture/P-02_SHOT_BREAKDOWN_PLAN.md`、`docs/architecture/P-02_IMAGE_GENERATION_PLAN.md`、`docs/architecture/P-03_VIDEO_PRODUCTION_PLAN.md` 和 `docs/architecture/P-03_VOICEOVER_PLAN.md`。真实付费出图、真实付费配音、字幕、FFmpeg 成片、n8n 编排和发布仍未开始。密钥继续只存在于本地 `.env`。合同见 `docs/architecture/P-01_SCRIPT_GENERATION_PLAN.md`、`docs/architecture/P-01_REAL_GENERATION_ACCEPTANCE.md` 和 `docs/architecture/P-02_IMAGE_ASSET_PLAN.md`。

## 验收标准

- 文档中的技术选型一致
- 未实现的功能不被写成已完成
- Git 不包含 `.env`、虚拟环境和真实媒体文件
- 新增服务不突破 4GB 的 Docker 内存预算
