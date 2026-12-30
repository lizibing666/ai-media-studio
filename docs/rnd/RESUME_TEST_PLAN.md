# 受控 Resume 真实运行测试方案

修订：2026-12-30。本文只是方案，**尚未执行**。执行前必须有项目所有者单独授权。不得把本文写成验收通过。不得把本地模拟写成真实验收通过。

PR #12（https://github.com/lizibing666/ai-media-studio/pull/12 ，分支 `cursor/paused-merge-ledger-87b9`，HEAD `12a2ff0f17f525daea3416ba75e9c9a8acac115f`）上已有一份 `docs/rnd/RESUME_TEST_PLAN.md`。**PR #12 尚未合入 `main`。** 本文件把该方案并入当前分支，并补上任务范围、次数上限、停止条件和回滚方案。不以 PR #12 分支为开发基线。

## 当前前提

- `origin/main`：`0c3a5423f7a544f674578a04c18475cb5af8c40a`
- `origin/rnd-state`：`44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 为 `paused`
- `docs/rnd/LIMITS.json`：`extra_budget_usd` 为 0，`deepseek_real_calls` 为 false，`max_tasks_per_day` 为 1，`max_retries` 为 3
- 产品任务仍为待授权
- 总控 Automation 草稿未启用
- 未执行 `set-control.sh resume`
- 共享状态中 RND-VERIFY 仍为待审查，不得标为已完成
- Codex 与 DeepSeek 审查调用暂停

## 目标

在费用开关保持关闭、产品任务保持待授权的前提下，验证 resume 之后调度、开发、检查、独立审查、整改复审、PR 和失败恢复是否按 `docs/rnd/LOOP.md` 工作。本方案不授权产品功能研发，不授权付费 API，不授权启用总控 Automation，不授权 Additional Usage。

## 基础设施测试任务（未写入共享状态）

下列任务只写在本方案中。**尚未**写入 `origin/rnd-state`，也**尚未**授权执行。paused 下不得把该任务写入共享状态。

| 编号 | 任务 | 范围 |
| --- | --- | --- |
| RND-LOOP-SMOKE | 无人值守闭环基础设施冒烟 | 只验证 `cloud-bootstrap.sh`、`dispatch-plan.sh`、`dispatch.sh once`、检查失败恢复、Cursor 独立审查分离、`pr-pipeline.sh create-or-update`、paused 回滚。不改产品代码，不开发字幕、配音、出图、成片、发布或 n8n |

执行窗口内最多 **1** 个真实任务，即本任务。不得并行产品任务。

## 任务范围

允许：

- 只验证研发闭环脚本与台账，不改产品功能
- 所有者授权 resume 之后，最多执行上表中的 1 个真实任务 RND-LOOP-SMOKE；若未授权该任务，则只验证 `dispatch` / `dispatch-plan` 返回无任务或拒绝
- 独立审查走 Cursor 独立审查路径，见 `docs/rnd/CODEX_REVIEW.md`

费用限制保持不变：`docs/rnd/LIMITS.json` 不改，`extra_budget_usd=0`，`deepseek_real_calls=false`，`max_tasks_per_day=1`，`max_retries=3`。

不允许：

- 字幕、配音、出图、成片、发布、n8n 等产品任务
- 把产品任务改为已授权或进行中
- 把 RND-VERIFY 标为已完成，除非所有者另行验收
- 调用 Codex、DeepSeek 或真实付费 API

## 次数上限

- 真实 resume：**最多 1 次**。失败或中止后不得自行再次 resume。
- 真实 `dispatch.sh once`：resume 窗口内最多 **3** 次。
- 完整闭环任务：**最多 1** 个真实任务，且只能是 RND-LOOP-SMOKE。`max_tasks_per_day` 保持 1。
- 失败恢复演练：**最多 1** 次检查失败或审查 `changes_requested`。
- 独立审查与复审：同一任务最多 **2** 轮（初审 + 一次复审）。
- 超出任一上限立即停止，并执行回滚。

## 停止条件

出现任一情况立即停止，不再继续闭环：

1. 所有者撤回授权，或授权范围被超出。
2. 任何一步调用付费 API、DeepSeek、Codex，或修改 `LIMITS.json`。
3. 产品任务被选中、改成已授权或进行中。
4. 总控 Automation 被创建或启用。
5. Additional Usage 被打开。
6. `origin/rnd-state` 出现非本测试预期的写入，或 force push。
7. 检查连续失败且达到 `max_retries`。
8. 独立审查 `rejected`，或复审仍不通过。
9. `dispatch` 派出产品任务，或日上限行为与 LOOP 不符。
10. 测试窗口结束，或达到次数上限。
11. 无法把开关恢复为 `paused`。

停止后必须执行回滚，并记录命令、退出码和 `rnd-state` SHA。

## 回滚方案

1. 立即执行 `scripts/rnd/set-control.sh pause "受控 Resume 测试结束或中止"`。
2. 确认 `scripts/rnd/rnd-state.sh show` 中 `control.mode` 为 `paused`。
3. 确认 `bootstrap-from-git.sh`、`dispatch-plan.sh`、`dispatch.sh once`、`progress.sh boot`、`next-task.sh` 再次退出码 3，`merge-if-ready` 拒绝合并。
4. 不把测试分支合入 `main`。未完成的测试 PR 保持打开或由所有者决定关闭，不自动合并。
5. 不 force push，不改写 `rnd-state` 历史。若共享状态被误写，停止并报告所有者，不自行覆盖。
6. 保持 `LIMITS.json`、产品任务授权和 Automation 开关不变。
7. 回滚完成后，RND-VERIFY 仍不得标为已完成，除非所有者另行验收。

## 禁止

- 未获所有者书面授权前执行 resume
- 修改 `LIMITS.json` 或打开 DeepSeek / Codex / 付费调用
- 把产品任务改为已授权或进行中
- 启用总控 Automation
- 开启 Cursor Additional Usage
- force push，或在本地把分支合入 `main`
- 把本方案或本地模拟写成验收通过

## 建议步骤

1. 所有者给出 resume 授权说明，范围仅限 RND 验证，不含产品任务。
2. 全新 Cloud Agent 读取 `main` 与 `rnd-state`，确认仍为 paused。
3. 执行 `scripts/rnd/set-control.sh resume --owner-authorization "<所有者说明>"`。确认 `control.mode` 变为 `running`，且没有创建产品任务。
4. 设置 `RND_AGENT_ID` 后先执行 `scripts/rnd/dispatch-plan.sh`，再执行 `scripts/rnd/dispatch.sh once`。若没有已授权且未开始的 RND 任务，应得到无任务或拒绝，而不是派出产品任务。`dispatch-plan.sh` 不得创建 Cloud Agent。
5. 如需完整闭环，只执行所有者另行授权的 RND-LOOP-SMOKE，不使用字幕、配音、出图任务。该任务在授权前不得写入 `origin/rnd-state`。
6. 检查：`run-checks.sh --all`。独立审查由另一个 Cloud Agent 在独立上下文中执行，不得只复述开发结论。审查者 `record-review.sh export --no-push`；开发侧 import。不通过则开发整改，再独立复审。
7. PR 与合并：仅当开关为 `running` 时才允许 `pr-pipeline.sh create-or-update` 与 `merge-if-ready`。合并必须绑定 `expected_head_sha`。本方案默认不合并到 `main`，除非所有者对应该测试 PR 另有书面指示。
8. 失败恢复：人为制造一次检查失败或审查 `changes_requested`，确认回到提交与检查步骤，且不消耗错误的任务名额。租约未过期时不得被其他 Agent 抢走。达到 `max_retries` 必须停止。
9. 测试结束后立即按回滚方案 pause，确认 `bootstrap-from-git.sh`、`dispatch-plan.sh`、`dispatch.sh once`、`progress.sh boot`、`agent-handoff.sh plan` 与 `merge-if-ready` 再次拒绝。
10. 全程记录命令、退出码、`rnd-state` SHA 和 CI。任何一步调用付费 API 或改 LIMITS 即判失败。

## 通过标准

只有上述步骤都有真实命令证据，次数未超上限，结束时开关回到 `paused`，才能讨论下一阶段。方案本身不是通过。本地临时仓库模拟不是真实验收通过。
