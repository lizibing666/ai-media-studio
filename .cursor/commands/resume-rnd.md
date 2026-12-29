# 恢复自动研发

## 前置条件

- 项目所有者在当前对话中明确要求恢复，并给出授权说明。
- 授权说明要包含授权人和授权范围。脚本无法验证真人身份，调用方必须如实填写。

## 步骤

1. 确认所有者的恢复要求。
2. 运行 `scripts/rnd/set-control.sh resume --owner-authorization "<所有者、时间和授权范围>"`。
3. 读取 `docs/rnd/CONTROL.md`，确认 `mode: running`。
4. 提醒：恢复后仍只能执行已授权任务。合并仅允许在闸门与 CI 通过后使用 `scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>`（或平台 PR 工具），不得绕过审查与检查。

## 失败处理

- 缺少所有者授权：不执行，保持 paused 并说明原因。
- 退出码 2：补齐所有者给出的原文授权说明，不得编造。
