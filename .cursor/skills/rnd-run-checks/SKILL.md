---
name: rnd-run-checks
description: 运行研发脚本测试、后端 pytest、前端 Vitest、类型检查和构建，并保留失败日志。
---

# 运行检查

1. 先提交本任务的代码和流程文档改动。
2. 后端需要 `apps/api/.venv`、Docker、ffmpeg 和 ffprobe。缺失时记录未完成，不要假装通过。
3. 后端 pytest 只经隔离库脚本运行。单独重跑一个模块：
   `scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py`
4. 运行 `scripts/rnd/run-checks.sh --all`。
5. 失败时阅读 `tmp/rnd-logs/latest.json` 和该轮 `failures.txt`。修复并提交后先重跑失败项，最终再跑一次 `--all`。
6. 用 `scripts/rnd/ledger.sh` 把结果写入状态台账并提交。开发自测不得写成独立审查。
