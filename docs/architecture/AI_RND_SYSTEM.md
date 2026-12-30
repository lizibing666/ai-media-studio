# AI 研发体系

修订：2026-12-30。本文说明仓库内的自主研发配置。它不改变产品运行架构，也不引入新的业务服务。

## 目标

用户提出产品目标和必要授权。日常拆解、开发、测试、修复、审查准备、PR 更新和台账维护尽量由 Agent 完成。

## 组成

| 部分 | 位置 | 作用 |
| --- | --- | --- |
| 总说明 | `AGENTS.md` | 每次开工先读控制和台账 |
| 规则 | `.cursor/rules/` | 流程、安全、前后端约定 |
| 专业 Agent | `.cursor/agents/` | 项目经理、前端、后端、测试、审查 |
| Skills / Commands | `.cursor/skills/`、`.cursor/commands/` | 可重复执行的研发动作。两者名称不重复 |
| Hooks | `.cursor/hooks.json` | 辅助拦截危险 Shell 命令和凭据读取 |
| 脚本 | `scripts/rnd/` | 状态、检查、打包、审查闸门、台账、worktree、暂停恢复、总控派发计划、paused 只读巡检 |
| 脚本实现与测试 | `scripts/rnd/lib/`、`scripts/rnd/tests/` | Python 3.12 标准库实现和回归测试 |
| 台账 | `docs/rnd/` | 状态、任务、问题、决策、交付、控制开关、worktree 规则、独立审查流程、受控 Resume 方案、Automation 核对 |
| Worktree | `.cursor/worktrees.json` | 隔离安装依赖，不复制 `.env` |
| Cloud 环境 | `.cursor/environment.json` | 仅 `install`：`scripts/rnd/cloud-bootstrap.sh`，见 `docs/rnd/CLOUD_AGENT.md` |
| 共享调度状态 | orphan 分支 `rnd-state` | 开关、任务状态与授权、活动任务、租约、重试、日计数、审查结论；普通推送，禁止 force push。远程首次创建：`set-control.sh init-paused`（`paused`）或 `resume`（`running`），均需所有者授权说明 |
| CI | `.github/workflows/rnd-checks.yml` | rnd、backend、frontend 三个检查任务 |
| 运行产物 | `tmp/rnd-logs/`、`tmp/rnd-state/`、`tmp/review-packages/` | 检查日志、审查记录和审查包，不进入 Git |

`agents/` 仍只存放内容生产职责，不承担编码编排。

## Hooks

- 官方文档说明 Cloud Agents 支持 `beforeShellExecution`、`beforeReadFile` 和 `stop`。项目 Hook 从项目根目录运行，命令路径写成 `.cursor/hooks/...`。Cloud Agent 早期的只读探索轮次不运行 Hook，环境可写后才开始。
- 本仓库配置了 `beforeShellExecution` 和 `beforeReadFile`，均为 `failClosed`。判定逻辑在 `scripts/rnd/lib/hook_policy.py`，使用 Python 3.12。输入无效时拒绝。
- Shell 判定按 `;`、`&&`、`||`、`|`、换行和子命令拆分，并递归检查 `bash -c`、命令替换和常见包装命令。
- 直接运行 `pytest` 被拒绝，只有经 `scripts/rnd/with-isolated-test-db.sh` 包裹的调用放行。CI 通过 `scripts/rnd/run-checks.sh --backend` 使用同一隔离路径。
- 分支同步允许 `git pull --ff-only`、`git merge --ff-only`，以及在功能分支上 `git merge origin/main`。禁止合并进 `main`、`git rebase` 和 force push。
- 未配置 `stop` Hook。它只能追加后续消息，自动续跑可能突破 `paused`。
- 两轮审查的 Cloud Agent 会话都没有触发 Hook，整改会话中两个 Hook 实际生效。因此 Hooks 是辅助防护，不能保证每个会话都已加载。
- Hook 看不到动态拼接的命令、已启动程序内部的操作和非 Shell 工具。

## 闭环闸门

统一顺序见 `docs/rnd/LOOP.md`。独立审查细则见 `docs/rnd/CODEX_REVIEW.md`。

- `scripts/rnd/run-checks.sh` 把最新结果写入 `tmp/rnd-logs/latest.json`，包含各项状态、失败明细和代码树指纹。测试进程用默认值覆盖可能来自 `.env` 的 AI、IMAGE、TTS、WORKFLOW 等配置。
- 独立审查由另一个 Cursor Cloud Agent 执行，使用独立上下文。审查者自行检出被审提交、复算指纹、阅读 diff 和日志，不能只复述开发结论。开发者不能审查自己的改动。结论为 `changes_requested` 或 `rejected` 时，开发整改后重新送审，再由独立审查复审。
- Codex 与 DeepSeek 审查调用当前暂停。`scripts/rnd/invoke-ai-review.sh` 保持默认关闭；本阶段不把它们当作审查路径。
- `scripts/rnd/record-review.sh` 记录开发者、审查者、结论、HEAD 和指纹。审查者为空或与开发者相同时拒绝。`export` 生成可携带的结论文件，`import` 从被审提交复算指纹后导入。四份状态台账不计入树哈希；任务状态列和授权列也不进入指纹。
- `paused` 时 `progress.sh boot` 与 `dispatch-plan.sh` 退出码 3，`action` 为 `refuse`。这不是只读成功。总控在 `paused` 时改跑 `scripts/rnd/inspect.sh` 做独立只读巡检并生成状态报告。`inspect.sh` 不执行 boot 或 bootstrap，不把它们的退出码 3 伪装成成功。
- `scripts/rnd/dispatch-plan.sh` 在 `running` 时只输出总控可执行计划：开发 Agent 与独立审查 Agent 分离、审查失败整改复审、下一步命令，以及机器可读 `spawn` 合同（`role`、`must_separate_from`、`checkout`、`prompt`、`collect_command`、`forbidden`）。它不创建 Cloud Agent，不 `resume`，不写共享状态。实际派工仍走 `dispatch.sh once`。
- `scripts/rnd/agent-handoff.sh` 是总控可执行的衔接层：`plan` 只读给出下一步 spawn/collect/sync；`record-spawn` 登记角色 Agent；`collect` 回收 head、branch、pr、conclusion、ci、error；`next` 按回收结果给出独立审查、整改复审、PR/CI/合并或台账结清；`heartbeat` 续租；`timeout-recover` 处理过期租约。审查者 ID 不得等于开发者 ID。开发者结果不得自行宣布独立审查通过。仓库脚本不能调用 Cursor 平台 CreateAgent。`paused` 时拒绝推进，不写共享状态。
- 受控 Resume 真实运行测试方案在 `docs/rnd/RESUME_TEST_PLAN.md`，尚未执行。总控 Automation 草稿未启用，核对记录在 `docs/rnd/AUTOMATIONS.md`。
- `scripts/rnd/prepare-pr.sh` 只在工作区干净、全量检查通过、审查通过且指纹一致时给出创建或更新计划，并拒绝与其他分支同任务 Open PR 重复。它不直接创建 PR。
- `scripts/rnd/pr-pipeline.sh create-or-update` 已实现创建或更新 PR。`paused` 时拒绝。
- `scripts/rnd/ledger.sh` 维护台账，`scripts/rnd/next-task.sh` 只选择已授权的可执行任务。
- 身份和授权说明都由调用方自报，无法做密码学证明。闸门是流程约束。

## 验证状态

| 状态 | 内容 |
| --- | --- |
| 已验证 | 研发脚本与 Hook 脚本的回归测试；整改会话中 Shell 和读取 Hook 的实际拦截；审查包过滤和密钥扫描；隔离库检查；worktree 脚本创建和安装 |
| 仅配置，未在宿主中验证 | `.cursor/agents/`、`.cursor/skills/`、`.cursor/commands/` 的宿主加载；`.cursor/worktrees.json` 由 Agents Window 自动执行；macOS 上的实际运行；`stop` Hook 的执行情况（未配置） |
| 已验证（Linux Cloud） | `cloud-bootstrap.sh` 幂等；`pr-pipeline` 单测；DeepSeek 桩；`rnd-state` 恢复；Hook 拦截 `gh pr merge` |
| 部分实现 | `pr-pipeline.sh` 创建/更新 PR、CI 监控、闸门后 `merge-if-ready`（输出 `expected_head_sha`）；`dispatch.sh`；`dispatch-plan.sh` 只输出计划与 spawn 合同、不创建 Cloud Agent；`agent-handoff.sh` 登记生命周期、回收结果、给出下一步，不创建 Cloud Agent；`inspect.sh` 在 paused 时只读巡检并输出状态报告；`invoke-ai-review.sh run`（预算>0 + 桩） |
| 未实现 | Dashboard 自动绑定 `environment.json`；Automations 改写；macOS 云主机 Docker（见 internal macos-cloud-verify）；非 Shell 工具拦截；受控 Resume 真实运行；总控 Automation 创建与启用；由脚本真正创建 Cloud Agent |

## 明确不做

- 不引入 Redis、本地大模型或新的 Agent 框架
- 不在闸门未通过时合并；自动合并条件见 D-18 与 `docs/rnd/LOOP.md`
- 不操作正式库
- 不调用真实付费 API
- 不把开发自测写成独立审查
- 不在本阶段调用 Codex 或 DeepSeek 审查
- 不把受控 Resume 方案写成已执行或验收通过
- 不启用总控 Automation
