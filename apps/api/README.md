# API

开发解释器必须是 `/opt/homebrew/bin/python3.12`。虚拟环境位于 `apps/api/.venv`，不要使用系统 Python 3.9.6。

## 安装与测试

```bash
cd apps/api
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

后端测试必须通过隔离库脚本运行，需要 Docker、FFmpeg 和 ffprobe。多个测试模块直接使用默认数据库配置，直接运行 pytest 可能连到本机工作室数据库。在仓库根目录执行：

```bash
# 全量
scripts/rnd/run-checks.sh --backend
# 单个测试模块
scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py
```

## 开发运行

在 `apps/api` 目录执行：

```bash
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查：`GET http://127.0.0.1:8000/api/v1/health`

健康检查、项目和视频任务接口都在 `/api/v1` 下，并且只使用本机 `local` 工作区。初始迁移 `a2b4954af564` 已在本机数据库执行。

视频任务创建和列表：`POST`、`GET /api/v1/projects/{project_id}/tasks`。详情和修改：`GET`、`PATCH /api/v1/tasks/{task_id}`。归档：`POST /api/v1/tasks/{task_id}/archive`，状态写入 `cancelled`。

任务执行记录：`POST`、`GET /api/v1/tasks/{task_id}/executions`，`GET /api/v1/executions/{execution_id}`，`POST /api/v1/executions/{execution_id}/transition`。这里只登记执行过程和状态，不调用模型或 n8n。

素材元数据：`POST`、`GET /api/v1/projects/{project_id}/assets`，`GET /api/v1/tasks/{task_id}/assets`，`GET`、`PATCH /api/v1/assets/{asset_id}`，`POST /api/v1/assets/{asset_id}/archive`，`POST`、`DELETE /api/v1/assets/{asset_id}/task`。这里只登记已有表中的元数据，不上传、不读取、不删除文件。存储根由服务端固定为项目目录下的 `storage/`。

视频生产任务：`GET /api/v1/content-ideas/{idea_id}/video-production-readiness`，`POST /api/v1/content-ideas/{idea_id}/video-productions`，`GET /api/v1/projects/{project_id}/video-productions`，`GET /api/v1/video-productions/{job_id}`，`POST /api/v1/video-productions/{job_id}/refresh`，`POST /api/v1/video-productions/{job_id}/cancel`。`ready` 只表示必填镜头图片已通过，不表示已经生成视频。

配音：`GET /api/v1/ai/voice-status`，`POST`、`GET /api/v1/shots/{shot_id}/voice-generations`，`GET /api/v1/voice-generations/{task_id}`，`POST /api/v1/voice-generations/{task_id}/retry`，`GET`、`POST /api/v1/video-productions/{job_id}/voiceovers`。未配置时返回 503，不写静音文件。配音完成不等于成片成功。

字幕与成片：`GET`、`POST /api/v1/video-productions/{job_id}/subtitles`，`GET`、`POST /api/v1/video-productions/{job_id}/compose`，`POST /api/v1/video-productions/{job_id}/assemble`。合成需要已通过镜头图片和当前旁白配音。本地质量检查通过不等于产品验收。零付费验收测试见 `tests/test_film_acceptance.py`，说明见 `docs/architecture/P-03_FILM_MVP_ACCEPTANCE.md`。

初始化本地工作区，命令可以重复执行。它会写入本机配置的数据库，由项目所有者在本机执行；Agent 只在隔离测试库中使用：

```bash
.venv/bin/python -m app.cli.init_workspace
```
