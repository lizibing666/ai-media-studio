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
| Web | `apps/web` | 工作室界面 |
| API | `apps/api` | 业务接口、校验、持久化和媒体任务入口 |
| 共享约定 | `packages/shared` | 前后端共用的稳定约定，当前为空 |
| 职责目录 | `agents/research`、`planner`、`writer`、`reviewer` | 存放对应职责的说明和提示，不引入编排框架 |
| 工作流 | `workflows/n8n` | 可版本化的 n8n 流程定义 |
| 提示词 | `prompts` | 可审查的提示词模板 |
| 媒体存储 | `storage/` | 本地项目与音视频产物 |
| 容器定义 | 根目录 `docker-compose.yml` | PostgreSQL 与 n8n |
| 镜像定义 | `infrastructure/docker` | 以后的 Dockerfile，当前为空 |

## 数据与接口

- ORM 使用 SQLAlchemy 2，迁移使用 Alembic，请求和响应使用 Pydantic 2。
- 数据库只有 PostgreSQL。连接串来自 `DATABASE_URL`。
- 表结构以 `docs/DATABASE_DESIGN.md` 为准。该设计尚未建表，也尚未生成迁移。
- 不设置 Redis、消息队列或独立缓存服务。
- 提示词读取只面向本机上的单一本地工作区。进程启动时从服务端配置的绝对路径逐段打开根目录并持有该目录描述符；请求不能改根目录、路径或项目。默认根是仓库 `prompts/`。合同见 `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md` 第 3 节。
- 手动重试在返回响应前提交自己的事务。同一把幂等键回放已有的直接后继；提交结果不确定时不自动再写。隔离级别保持 PostgreSQL 默认的 `READ COMMITTED`。合同见同一计划第 1 节。
- 人工取消与人工恢复见同一计划第 2 节。取消关闭整个实例的活动 attempt；恢复在同一事务里终态化旧 `running` 并插入新 attempt。人工取消与人工恢复已于 2026-12-21 正式验收。执行租约、心跳和回收器已实现，默认关闭；OI-05 在人工验收前保持部分解决。

## AI 适配层

业务代码不直接依赖某一家模型厂商的 SDK。后续在 API 内设置一个适配层，由环境变量选择提供方、基址和模型名：

- `AI_PROVIDER`
- `AI_API_BASE_URL`
- `AI_API_KEY`
- `AI_MODEL`

适配层尚未实现。项目不部署 Ollama，也不在本机加载大模型。

## 容器

根目录 `docker-compose.yml` 声明两个服务：

- `postgres:16.16-alpine3.25`，发布到 `127.0.0.1:5432`，内存限额 512MB，数据卷 `postgres_data`
- `n8nio/n8n:3.6.5`，发布到 `127.0.0.1:5678`，内存限额 1024MB，数据卷 `n8n_data`

版本在 2026-12-17 核对。PostgreSQL 标签来自 Docker Hub `library/postgres`，更新时间 2026-12-16，含 arm64。n8n 3.6.5 是 GitHub `n8n-io/n8n` 的 `stable` 发布（2026-12-16）；3.7.1 仍是预发布，因此没有选用。Docker Hub 上 `n8nio/n8n:3.6.5` 含 arm64。两个服务限额合计 1536MB，低于 Docker Desktop 的 4GB 虚拟机上限。两个服务已在本机运行。数据模型设计阶段不重启容器，也不清理数据卷。

## 明确不做

- 不修改系统 Python 和系统级软链接
- 不引入 Redis、Ollama、Celery 或未经确认的 Agent 框架
- 不把真实密钥、音视频和封面放进 Git
- 不在应用代码不存在时编写假装可用的接口
