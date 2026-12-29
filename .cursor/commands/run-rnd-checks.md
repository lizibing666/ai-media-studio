# 运行研发检查

## 前置条件

- Python 3.12 可用。
- 后端检查需要 `apps/api/.venv`、Docker、ffmpeg 和 ffprobe。
- 准备过闸门时，先提交代码和流程文档改动。

## 步骤

1. 运行 `scripts/rnd/run-checks.sh --all`。局部验证可用 `--rnd`、`--backend` 或 `--frontend`。
2. 读取 `tmp/rnd-logs/latest.json`。
3. 报告每一项结果、失败明细和 `fingerprint`。
4. 需要记录时用 `scripts/rnd/ledger.sh` 写入状态台账。

## 失败处理

- 查看该轮目录的 `failures.txt` 和对应日志，交给对应开发角色修复。
- 缺少环境依赖时如实报告未完成，不要声称测试已通过。
- 修复后重跑。PR 闸门只接受与当前指纹一致的全量通过结果。
