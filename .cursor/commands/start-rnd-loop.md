# 启动自主研发闭环

按 `docs/rnd/LOOP.md` 推进一项已授权任务。

## 前置条件

- 共享开关为 `running`（`scripts/rnd/rnd-state.sh show`）。
- 当前环境有 Python 3.12、Docker、ffmpeg 和 ffprobe。
- 工作区干净。

## 步骤

完整步骤见 `docs/rnd/LOOP.md`。合并前先运行 `scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>`，平台合并绑定输出的 `expected_head_sha`。

## 失败处理

- 控制开关暂停或没有可执行任务：停止并报告原因。
- 检查失败：依据 `tmp/rnd-logs/latest.json` 修复后重跑全量。
- 审查未通过：开发整改后重新送审，由独立审查 Agent 复审。
- PR 闸门拒绝：按输出逐项处理，不绕过闸门。
- 不自行宣布独立审查通过。
