# API

开发解释器必须是 `/opt/homebrew/bin/python3.12`。虚拟环境位于 `apps/api/.venv`，不要使用系统 Python 3.9.6。

## 安装与测试

```bash
cd apps/api
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
```

## 开发运行

在 `apps/api` 目录执行：

```bash
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查：`GET http://127.0.0.1:8000/api/v1/health`

健康检查和项目管理接口都在 `/api/v1` 下。项目接口只使用本机 `local` 工作区。初始迁移 `a2b4954af564` 已在本机数据库执行。

初始化本地工作区，命令可以重复执行：

```bash
.venv/bin/python -m app.cli.init_workspace
```
