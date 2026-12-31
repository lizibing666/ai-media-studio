# AI Media Studio

中文名：AI自媒体工作室。

这是个人工作室使用的本地内容生产系统。第一阶段在 Apple M3 上运行，数据库和 n8n 由 Docker Compose 提供，模型调用国内云端 API。目录和文档已经预留未来多工作区 SaaS，当前不实现多租户。

当前仓库已实现选题、脚本生成与审核、镜头拆分、图片素材上传与生成任务、视频生产任务、按镜头旁白生成配音并落盘，以及 FFmpeg 成片合成：镜头图片推拉动效、ASS 字幕烧录、配音拼接与响度标准化、可选 BGM 自动避让，输出 1080×1920 竖屏 mp4 并作为素材落盘。工作台统计来自真实接口。发布尚未实现。任务 `ready` 只表示镜头图片已齐，`done` 才表示成片合成成功。未配置语音服务时不会用静音文件冒充配音。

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

- `apps/web`：Vue 3 工作室界面，含工作台、选题、镜头、素材、审核和视频生产页
- `apps/api`：FastAPI 业务接口，工作区固定为本机 `local`
- `packages/shared`：以后放置共享约定
- `agents/`：研究、策划、写作、审阅四类职责目录，不是 Agent 框架
- `workflows/n8n`：可提交的工作流定义
- `prompts`：提示词模板
- `storage/`：本地项目、音频、视频、封面和素材，内容不进入 Git
- `infrastructure/docker`：以后放置 Dockerfile 与 Compose 补充文件
- `docs`：项目说明、架构、计划和数据设计
- `scripts/rnd`：研发状态、检查、审查打包、worktree 和暂停恢复脚本
- `docs/rnd`：研发状态、任务、问题、决策、交付和控制开关
- `.cursor`：项目 Rules、研发 Agent、Skills、Commands 和 Hooks

`docker-compose.yml` 在仓库根目录，声明本机 PostgreSQL 16.16 和 n8n 3.6.5。业务表通过 Alembic 迁移创建。

## 开发运行

后端：

```bash
cd apps/api
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查地址是 `http://127.0.0.1:8000/api/v1/health`。

后端测试在仓库根目录经隔离库脚本运行：

```bash
scripts/rnd/run-checks.sh --backend
scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py
```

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
- [研发体系](docs/architecture/AI_RND_SYSTEM.md)
- [自动研发控制](docs/rnd/CONTROL.md)
