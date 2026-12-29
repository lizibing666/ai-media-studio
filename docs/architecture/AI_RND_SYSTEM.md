# AI 研发体系

修订：2026-12-29。本文说明仓库内的自主研发配置。它不改变产品运行架构，也不引入新的业务服务。

## 目标

用户提出产品目标和必要授权。日常拆解、开发、测试、修复、审查准备、PR 更新和台账维护尽量由 Agent 完成。

## 组成

| 部分 | 位置 | 作用 |
| --- | --- | --- |
| 总说明 | `AGENTS.md` | 每次开工先读控制和台账 |
| 规则 | `.cursor/rules/` | 流程、安全、前后端约定 |
| 专业 Agent | `.cursor/agents/` | 项目经理、前端、后端、测试、审查 |
| Skills / Commands | `.cursor/skills/`、`.cursor/commands/` | 可重复执行的研发动作 |
| Hooks | `.cursor/hooks.json` | 拦截危险命令和密钥读取 |
| 脚本 | `scripts/rnd/` | 状态、检查、打包、worktree、暂停恢复 |
| 台账 | `docs/rnd/` | 状态、任务、问题、决策、交付、控制开关 |
| Worktree | `.cursor/worktrees.json` | 隔离安装依赖，不复制 `.env` |
| CI | `.github/workflows/rnd-checks.yml` | 在 GitHub runner 上跑检查 |

`agents/` 仍只存放内容生产职责，不承担编码编排。

## 明确不做

- 不引入 Redis、本地大模型或新的 Agent 框架
- 不自动合并
- 不操作正式库
- 不调用真实付费 API
- 不把开发自测写成独立审查
