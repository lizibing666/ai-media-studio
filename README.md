# AI Media Studio

中文名：AI自媒体工作室。

这是个人工作室使用的本地内容生产系统。第一阶段在 Apple M3 上运行，数据库和 n8n 由 Docker Compose 提供，模型调用国内云端 API。目录和文档已经预留未来多工作区 SaaS，当前不实现多租户。

当前仓库包含项目骨架、FastAPI 健康检查、Vue 工作室首页、已验收的数据模型设计、五张业务表的 SQLAlchemy 模型，以及已在本机数据库执行的 Alembic 初始迁移。首页数字是模拟数据。没有业务接口或模型调用。五张业务表已创建，没有业务数据。

## 技术栈

| 层 | 选择 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite，位于 `apps/web` |
| 后端 | Python 3.12.16、FastAPI，位于 `apps/api` |
| 数据 | SQLAlchemy 2、Alembic、Pydantic 2、PostgreSQL |
| 自动化 | n8n |
| 视频 | FFmpeg、ffprobe |
| 运行 | Docker Compose |

后端解释器固定为 `/opt/homebrew/bin/python3.12`。不要使用 macOS 自带的 Python 3.9.6。

## 目录

- `apps/web`：Vue 3 工作室首页，数据标记为模拟
- `apps/api`：FastAPI 健康检查，业务接口尚未建立
- `packages/shared`：以后放置共享约定
- `agents/`：研究、策划、写作、审阅四类职责目录，不是 Agent 框架
- `workflows/n8n`：可提交的工作流定义
- `prompts`：提示词模板
- `storage/`：本地项目、音频、视频、封面和素材，内容不进入 Git
- `infrastructure/docker`：以后放置 Dockerfile 与 Compose 补充文件
- `docs`：项目说明、架构、计划和数据设计
- `scripts`：以后放置开发脚本

`docker-compose.yml` 在仓库根目录，声明本机 PostgreSQL 16.16 和 n8n 3.6.5。业务表仍未创建。

## 开发运行

后端：

```bash
cd apps/api
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查地址是 `http://127.0.0.1:8000/api/v1/health`。

前端：

```bash
cd apps/web
npm run dev
```

页面地址是 `http://127.0.0.1:5173/`。

## 本地配置

复制环境变量模板后再填写，`.env` 不会被提交：

```bash
cp .env.example .env
```

## 文档

- [项目概述](docs/PROJECT_OVERVIEW.md)
- [技术架构](docs/TECHNICAL_ARCHITECTURE.md)
- [开发计划](docs/DEVELOPMENT_PLAN.md)
- [数据设计](docs/DATABASE_DESIGN.md)
