# 开发计划

每个阶段结束都停下来做人工验收。验收通过前不开始下一阶段。

## 阶段 0：环境

状态：已完成。

本机已具备 Python 3.12.16、Node.js 22、npm、Git、Docker Desktop、Docker Compose、FFmpeg 和 ffprobe。Docker 虚拟机内存上限为 4GB。

## 阶段 1：项目骨架

状态：进行中，等待本次验收。

交付目录、Cursor 总规则、项目文档、`.env.example`、`.gitignore` 和未启动的 Compose 结构。不安装依赖，不创建应用代码。

## 阶段 2：应用外壳

状态：未开始。

计划内容：

- 用 `/opt/homebrew/bin/python3.12` 创建 `apps/api` 虚拟环境
- 建立 FastAPI 空应用、健康检查和 Alembic 初始化
- 建立 Vue 3 + TypeScript + Vite 空应用
- 首次启动 PostgreSQL 与 n8n，并确认只监听本机

## 阶段 3：工作室数据

状态：未开始。

按 `docs/DATABASE_DESIGN.md` 建立迁移。先落地工作区、项目和媒体资产，并保持单工作室用法。

## 阶段 4：内容流程

状态：未开始。

研究、策划、写作和审阅围绕项目数据形成可追踪记录。提示词放在 `prompts/`，职责说明放在 `agents/`。

## 阶段 5：媒体与自动化

状态：未开始。

API 通过 FFmpeg 和 ffprobe 处理 `storage/` 中的文件。n8n 流程定义放在 `workflows/n8n`，由本机 n8n 导入运行。

## 阶段 6：模型接入

状态：未开始。

实现统一适配层，并接入选定的国内云端模型 API。密钥继续只存在于本地 `.env`。

## 验收标准

- 文档中的技术选型一致
- 未实现的功能不被写成已完成
- Git 不包含 `.env`、虚拟环境和真实媒体文件
- 新增服务不突破 4GB 的 Docker 内存预算
