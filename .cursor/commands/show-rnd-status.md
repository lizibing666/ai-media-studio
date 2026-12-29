# 查看研发状态

## 前置条件

- 在仓库 checkout 中，且 Python 3.12 可用。

## 步骤

1. 运行 `scripts/rnd/status.sh`。
2. 用 `gh pr list --state open` 列出 Open PR。
3. 用简体中文汇总分支、控制开关、任务分布、最近检查、审查记录、Open PR 和下一项任务。

## 失败处理

无法取得的信息写明原因。不要读取 `.env`，不要改业务代码。
