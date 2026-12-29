---
name: rnd-run-checks
description: 运行研发脚本测试、后端 pytest、前端 Vitest、类型检查和构建，并保留失败日志。
---

# 运行检查

1. 确认不连接工作室数据库，不调用真实付费 API。
2. 后端需要 `apps/api/.venv`、Docker、ffmpeg 和 ffprobe。缺失时记录未完成，不要假装通过。
3. 运行 `scripts/rnd/run-checks.sh --all`。
4. 失败时阅读 `tmp/rnd-logs/latest.json` 和该轮 `failures.txt`，定位后修复。
5. 修复后先重跑失败项，最终再跑一次 `--all`。
6. 用 `scripts/rnd/ledger.sh` 把结果写入问题台账或交付报告。开发自测不得写成独立审查。
