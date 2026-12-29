# 受控 Resume 测试方案

修订：2026-12-29。本文只是方案，**尚未执行**。执行前必须有项目所有者单独授权。不得把本文写成验收通过。

## 当前前提

- `origin/main`：`0c3a5423f7a544f674578a04c18475cb5af8c40a`
- `origin/rnd-state`：`44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 为 `paused`
- `docs/rnd/LIMITS.json`：`extra_budget_usd` 为 0，`deepseek_real_calls` 为 false，`max_tasks_per_day` 为 1
- 产品任务仍为待授权
- 总控 Automation 未启用
- 未执行 `set-control.sh resume`

## 目标

在费用开关保持关闭、产品任务保持待授权的前提下，验证 resume 之后调度、开发、检查、独立审查、PR 和失败恢复是否按 `docs/rnd/LOOP.md` 工作。本方案不授权产品功能研发，不授权付费 API，不授权启用总控 Automation。

## 禁止

- 未获所有者书面授权前执行 resume
- 修改 `LIMITS.json` 或打开 DeepSeek / 付费调用
- 把产品任务改为已授权或进行中
- 启用总控 Automation
- 开启 Cursor Additional Usage
- force push，或在本地把分支合入 `main`

## 建议步骤

1. 所有者给出 resume 授权说明，范围仅限 RND 验证，不含产品任务。
2. 全新 Cloud Agent 读取 `main` 与 `rnd-state`，确认仍为 paused。
3. 执行 `scripts/rnd/set-control.sh resume --owner-authorization "<所有者说明>"`。确认 `control.mode` 变为 `running`，且没有创建产品任务。
4. 设置 `RND_AGENT_ID` 后执行 `scripts/rnd/dispatch.sh once`。若没有已授权且未开始的 RND 任务，应得到无任务或拒绝，而不是派出产品任务。
5. 如需完整闭环，只使用所有者另行授权的模拟 RND 任务，不使用字幕、配音、出图任务。
6. 检查：`run-checks.sh --all`；独立审查由另一个 Agent 执行；`record-review.sh export --no-push`；开发侧 import。
7. PR 与合并：仅当开关为 `running` 时才允许 `merge-if-ready`。合并必须绑定 `expected_head_sha`。
8. 失败恢复：人为制造一次检查失败或审查 `changes_requested`，确认回到提交与检查步骤，且不消耗错误的任务名额。
9. 测试结束后立即 `scripts/rnd/set-control.sh pause "受控 Resume 测试结束"`，确认 dispatch / boot / merge-if-ready 再次拒绝。
10. 全程记录命令、退出码、`rnd-state` SHA 和 CI。任何一步调用付费 API 或改 LIMITS 即判失败。

## 通过标准

只有上述步骤都有真实命令证据，并且结束时开关回到 `paused`，才能讨论下一阶段。方案本身不是通过。
