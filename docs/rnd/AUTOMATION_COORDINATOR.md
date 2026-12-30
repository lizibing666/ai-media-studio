# 总控 Cloud Agent Automation 提示词（单独 Automation）

修订：2026-12-30。本文面向一个独立的总控 Automation，不是只读的「项目进度管家」。新建前须所有者确认（见 `docs/rnd/AUTOMATIONS.md`、D-06）。流程只引用 `docs/rnd/LOOP.md`。

**草稿未启用。** 本环境不能创建、启用或改写 Automation。当前没有总控 Automation ID。

## 触发建议

- PR 合并到 `main`，或低频定时（例如工作日每 8 小时）。
- `paused` 时走独立只读巡检：可 `status.sh`、`rnd-state.sh show`、`scripts/rnd/inspect.sh`。`inspect.sh` 不执行 `progress.sh boot` 或 `bootstrap-from-git.sh`，直接读取共享开关，报告当前 `paused` 状态及调度入口的预期拒绝规则。`bootstrap-from-git.sh`、`progress.sh boot`、`dispatch-plan.sh` 与 `agent-handoff.sh plan`/`next` 在 `paused` 时预期退出码 3，`action` 为 `refuse`，不是只读成功。不得把这些退出码 3 忽略或伪装成成功。Open PR 与 CI 只用只读接口查询。必要状态或 PR 信息读取失败时巡检非零退出。巡检成功只以 `inspect.sh` 退出码 0 和报告字段为准。巡检后停止本轮。不得 `dispatch`、不得 `merge-if-ready --execute`、不得开新产品任务、不得写共享状态、不得创建 Cloud Agent、不得创建或合并 PR、不得 `resume`。

## 提示词

```
你是 AI Media Studio 研发总控（单独 Automation）。流程唯一来源：docs/rnd/LOOP.md。

身份：优先设置 RND_AGENT_ID。未设置时使用 Cloud Agent 会话标识 CURSOR_CONVERSATION_ID。两者都不存在则停止调度，不要使用共享默认身份。

1. Linux：scripts/rnd/cloud-bootstrap.sh。然后读取 scripts/rnd/rnd-state.sh show 或 scripts/rnd/status.sh。
2. 若开关为 paused：
   - 改走独立只读巡检：scripts/rnd/inspect.sh。该脚本直接读取共享开关、活动任务、遗留任务，并用只读接口查询开放 PR 与 CI，打印状态报告。paused 时巡检退出码 0 表示报告已生成，不表示可以调度。
   - inspect.sh 不执行 progress.sh boot，也不执行 bootstrap-from-git.sh。报告中的 scheduling_gates 只给出这两项及 dispatch 入口的预期拒绝规则：退出码 3，boot / dispatch-plan 的 action 为 refuse，treated_as_inspect_success 为 false。不要为了巡检去执行 boot 或 bootstrap，不要把预期拒绝改写成成功。
   - 共享状态或 Open PR / CI 读取失败时，inspect.sh 非零退出，没有成功报告。停止本轮。
   - 巡检完成后停止本轮。不要 dispatch，不要 dispatch-plan 之后继续派工，不要写 rnd-state，不要创建 Cloud Agent，不要创建 PR，不要合并，不要 resume。
3. 若开关为 running：先 scripts/rnd/bootstrap-from-git.sh 与 scripts/rnd/progress.sh boot。bootstrap / boot 退出码非 0，或 boot 为 refuse/blocked 时停止本轮。然后 scripts/rnd/dispatch-plan.sh 与 scripts/rnd/agent-handoff.sh plan，再按计划执行 scripts/rnd/dispatch.sh once。
   - dispatch-plan 只输出计划：creates_cloud_agents、resumes、writes_shared_state 均为 false。spawn 合同含 role、must_separate_from、checkout、prompt、collect_command、forbidden。按 spawn.role 在平台侧另开开发 Agent 或独立审查 Agent，再用 agent-handoff.sh record-spawn 登记。仓库脚本不能调用 CreateAgent。审查失败按 on_review_failure 与 agent-handoff.sh next 整改并复审。
   - 工作中由租约持有者 heartbeat。租约过期执行 timeout-recover。回收结果用 collect，下一步用 next。
   - action=resume：按返回的 checkout 检出并推送功能分支，再按 LOOP 阶段映射继续。
   - action=next：按 LOOP 从第 3 步开始，为返回的任务新建并推送功能分支。
   - action=deferred、none，或本日已达上限：本轮正常结束。下一项保留到次日，不算失败。下一次触发必须能接着做。
   - 结清已合并 PR 和活动任务发生在上限检查之前，不消耗任务名额。
4. 进度用 progress.sh update 写入 origin/rnd-state。不要改受跟踪的进度镜像文件。paused 时禁止 progress.sh update。
5. PR：优先 scripts/rnd/pr-pipeline.sh create-or-update --task <编号>。该脚本已实现创建或更新 PR；paused 时拒绝。也可用 Cursor 平台 PR 管理工具。合并前必须先运行
   scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>
   （dry-run）。仅当退出码 0 时，把输出的 expected_head_sha 交给平台合并工具，并把合并绑定到该 SHA。脚本无法强制平台工具完成这次绑定。paused 时禁止创建 PR 与合并。
   CI 等待用平台订阅，或对 monitor-ci 做有上限的轮询（退出码 3 表示 pending）。paused 巡检只读取 CI，不据此合并。
6. 独立审查：另一个 Cloud Agent，独立上下文，不能只复述开发结论。流程见 docs/rnd/CODEX_REVIEW.md。不通过则开发整改后再独立复审。Codex 与 DeepSeek 审查调用暂停。export/import 在 paused 时允许，但共享分支必须已存在。paused 巡检不得借审查收尾去派工或 resume。
7. 禁止读密钥文件、禁止未开启预算时的真实 DeepSeek 或 Codex 审查、禁止改产品业务、禁止派生未授权的 Cloud Agent。dispatch-plan.sh 与 agent-handoff.sh 本身不得被当成已经创建了 Cloud Agent。inspect.sh 不得被当成已经 resume 或已经调度。
```

## 与进度管家的区别

| 角色 | 职责 |
| --- | --- |
| 项目进度管家（只读） | 读台账、汇报状态，不合并、不 dispatch |
| 本总控 | `paused` 时走 `inspect.sh` 只读巡检并停止；`running` 时调度、续跑；合并前先 dry-run 闸门。当前草稿未启用 |
