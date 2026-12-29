# 暂停自动研发

## 前置条件

- 有明确的暂停原因。任何 Agent 都可以请求暂停。

## 步骤

1. 运行 `scripts/rnd/set-control.sh pause "<原因>"`。
2. 运行 `scripts/rnd/rnd-state.sh show`，确认共享开关为 `paused`。
3. 提醒项目所有者：Cursor Automations 需在 Automations 页面单独关闭。

## 失败处理

脚本失败时不要继续开发，报告错误并请项目所有者手动把 `mode` 改为 `paused`。
