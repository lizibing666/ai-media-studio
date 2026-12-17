# 数据设计

这是目标结构，不是已经创建的数据库。本阶段没有 SQLAlchemy 模型、Alembic 迁移或 SQL 脚本。

## 原则

- 数据库使用 PostgreSQL 16。
- 访问层使用 SQLAlchemy 2，结构变更只通过 Alembic。
- 主键使用 UUID。时间字段使用带时区的时间戳。
- 第一阶段只有一个本地工作室，业务表仍包含 `workspace_id`，便于以后扩展，而不现在实现多租户功能。
- API 密钥不入库。模型调用记录只保存提供方、模型名、用途和结果摘要。

## 目标实体

| 实体 | 作用 | 关键关系 |
| --- | --- | --- |
| `workspaces` | 工作室边界。第一阶段仅准备一条本地记录 | 被其他业务表引用 |
| `projects` | 一条内容生产项目 | 属于一个工作区 |
| `research_notes` | 选题研究材料 | 属于一个项目 |
| `content_plans` | 策划结果：受众、角度和大纲 | 属于一个项目 |
| `scripts` | 稿件版本 | 属于一个项目，可对应一次策划 |
| `reviews` | 审阅意见和结论 | 针对一个稿件版本 |
| `media_assets` | 音频、视频、封面和素材的本地索引 | 属于一个项目，文件位于 `storage/` |
| `publish_jobs` | 发布意图和状态 | 属于一个项目 |
| `workflow_runs` | n8n 执行记录 | 可关联项目 |
| `ai_invocations` | 模型调用审计 | 可关联项目和用途 |

`media_assets` 保存相对路径、媒体类型、时长和校验信息。文件本体留在 `storage/projects`、`storage/audio`、`storage/videos`、`storage/covers` 或 `storage/assets`。

## 以后的迁移顺序

1. `workspaces`
2. `projects`
3. 研究、策划、稿件和审阅
4. 媒体资产
5. 发布任务、工作流记录和模型调用审计

进入阶段 3 之前，表名和字段还可以随验收意见调整。
