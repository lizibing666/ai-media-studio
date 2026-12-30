# 研发闭环顺序

修订：2026-12-30。本文是闭环顺序的唯一依据。其他说明只引用本文。

权威控制开关、任务状态和授权在 `origin/rnd-state` 的 `state.json`。`docs/rnd/CONTROL.md` 只保留说明。`docs/rnd/TASK_LEDGER.md` 是说明和镜像，调度与合并结清以共享状态为准。共享分支不存在时，开关视为 `paused`。远程首次创建 orphan 分支只能经 `set-control.sh`，且须 `--owner-authorization`：`init-paused` 创建后为 `paused`；`resume` 在分支不存在时创建后为 `running`，是把开关设为 `running` 的唯一路径。`pause` 在分支不存在时不创建。其他写入在分支不存在时拒绝。

`paused` 时：`dispatch.sh once`、`dispatch-plan.sh`、`agent-handoff.sh plan`、`agent-handoff.sh next`、`progress.sh boot`、`progress.sh update`、`next-task.sh`、`pr-pipeline.sh create-or-update`、`merge-if-ready` 一律拒绝，且不写共享状态。`agent-handoff.sh record-spawn`、`collect`、`heartbeat`、`timeout-recover` 在 `paused` 时拒绝写入。`progress.sh boot`、`dispatch-plan.sh`、`agent-handoff.sh plan`、`agent-handoff.sh next` 与 `bootstrap-from-git.sh` 在 `paused` 时退出码 3。`boot`、`dispatch-plan` 与 `agent-handoff plan`/`next` 的 `action` 为 `refuse`。这不是只读成功。不得把这些退出码 3 忽略或伪装成成功。`paused` 时总控改走独立只读巡检 `scripts/rnd/inspect.sh`：直接读取共享开关与任务状态，报告当前 `paused` 状态及调度入口的预期拒绝规则，并用只读接口查询 Open PR 和 CI，生成状态报告。巡检不执行 `progress.sh boot` 或 `bootstrap-from-git.sh`，不写共享状态，不派工，不创建 Cloud Agent，不创建或合并 PR，不 `resume`。必要状态或 PR/CI 信息读取失败时非零退出，不生成伪成功报告。巡检成功以 `inspect.sh` 退出码 0 为准。`record-review.sh export` 与 `import` 在 `paused` 时允许，便于审查收尾，但共享分支必须已经存在。

调度和进度写入要求 Agent 身份：优先 `RND_AGENT_ID`；未设置时使用 Cloud Agent 环境中的 `CURSOR_CONVERSATION_ID`；两者都不存在则拒绝，不退回到共享默认身份。

## 步骤

1. **读状态。** 任务状态和授权以 `origin/rnd-state` 为准；`docs/rnd/TASK_LEDGER.md` 是镜像。共享状态不可读时 `status.sh` 报错退出。`paused` 时总控读取 `scripts/rnd/status.sh` 或 `scripts/rnd/rnd-state.sh show`，再运行独立只读巡检 `scripts/rnd/inspect.sh` 生成状态报告后停止自动推进。`inspect.sh` 不执行 `progress.sh boot` 或 `bootstrap-from-git.sh`，只根据共享开关报告这两项及调度入口的预期拒绝规则：退出码 3，`boot` / `dispatch-plan` / `agent-handoff plan`/`next` 的 `action` 为 `refuse`。不得把这些预期拒绝当成巡检成功，也不得为了巡检去执行 boot 或 bootstrap。`running` 时仍运行 `scripts/rnd/bootstrap-from-git.sh`（只读 `rnd-state.sh show` 与 `progress.sh boot`）；`blocked` 退出码非 0 则停止。`bootstrap-from-git.sh` 在 `boot` 退出码非 0 时以同一非 0 退出码结束，且不把 dispatch 写成下一步。`running` 时原有调度行为保持不变。
2. **选任务。** 先运行 `scripts/rnd/dispatch-plan.sh`，再运行 `scripts/rnd/agent-handoff.sh plan`。二者只读共享状态。`dispatch-plan.sh` 输出总控可执行计划与 `spawn` 合同：`role`、`must_separate_from`、`checkout`、`prompt`、`collect_command`、`forbidden`。开发 Agent 与独立审查 Agent 分离。它不创建 Cloud Agent，不 `resume`，不写 `rnd-state`。`paused` 时退出码 3，`spawn.role` 为 `none`。`running` 时再运行 `scripts/rnd/dispatch.sh once` 做实际派工。总控按 `spawn` 合同在平台侧创建对应 Cloud Agent 后，执行 `scripts/rnd/agent-handoff.sh record-spawn --role <developer|independent-reviewer|coordinator> --agent-id <id> --task <编号>`。仓库脚本不能调用 Cursor 平台 CreateAgent。`dispatch.sh once` 读取共享状态：有可续跑活动任务则返回要检出的分支和下一步。否则先结清已合并 PR 并清空对应活动任务，这一步不消耗任务名额。然后再检查日上限。`max_tasks_per_day` 为 1，计入指纹，未经所有者重新授权不得改动。达到上限时返回 `deferred`，下一项保留到次日，不算失败。无任务时退出，下一次触发继续。并用共享任务编号查重 Open PR。`gh` 失败则拒绝。暂停时退出码 3。工作中由租约持有者执行 `scripts/rnd/agent-handoff.sh heartbeat` 续租。
3. **打包准备。** `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
4. **建分支。** `git fetch origin main && git switch -c feat/<名称> origin/main`，或 `scripts/rnd/worktree-add.sh`。续跑时按 dispatch 给出的 `checkout` 检出已有分支。
5. **开工。** `scripts/rnd/ledger.sh task-status <编号> 进行中`；`scripts/rnd/progress.sh update --task <编号> --phase develop`。
6. **提交。** 提交本任务的代码和流程文档。
7. **检查。** `scripts/rnd/run-checks.sh --all`。失败则回到第 6 步。`latest.json` 必须包含 `run_id`、逐项结果、每份日志的 SHA256，且 `simulated` 为布尔 `false`。闸门、`delivery-report` 和审查打包都要求对应日志文件存在且哈希一致。缺少字段或类型不对则拒绝。`latest.json` 必须绑定当前 HEAD、分支和指纹。本地文件无法抵抗恶意伪造，这是流程约束。
8. **回写状态。** `ledger.sh task-status <编号> 待审查`，再 `refresh-status` 和 `delivery-report --task <编号>`。状态和授权写入 `origin/rnd-state`，并镜像到任务台账。这两列不进入指纹。
9. **推送与打包。** 提交豁免状态台账并推送，然后执行第 3 步的打包命令。
10. **独立审查。** 见 `docs/rnd/CODEX_REVIEW.md`。默认路径是 Cursor 独立审查。开发 Agent 与审查 Agent 必须分离。开发完成后总控执行 `scripts/rnd/agent-handoff.sh collect`，再 `scripts/rnd/agent-handoff.sh next`，得到独立审查 `spawn` 合同。`collect` 必须先有对应的 `record-spawn`，且 `role`、`agent_id` 与当前登记一致；未登记则拒绝。审查 Agent 使用独立上下文，自行核对被审提交、指纹、diff 和日志，不能只复述开发结论。审查者 ID 不得等于已登记开发者、`last_result` 中的开发者 ID，以及实际担任开发者的活动任务 owner。已知开发者 ID 时，`spawn.must_separate_from` 必须带上该 ID。审查 `approved` 的回收结果必须包含 `head`，以及指纹或结论文件路径。Codex 与 DeepSeek 审查调用当前暂停。审查者使用 `record-review.sh export --no-push`（或 `--output-only`）只写本地结论文件，不推送共享状态。开发侧 `record-review.sh import` 写入 `origin/rnd-state`。`record` 或 `import` 失败时不得留下本地结论。`prepare-pr` 校验共享状态中的审查结论和开关模式。开发者回收结果不得自行宣布独立审查通过。
11. **整改与复审。** 未通过回到第 6 步。`agent-handoff.sh next` 在 `changes_requested` 或 `rejected` 时给出开发整改 `spawn`；整改完成后再给出新的独立复审 `spawn`。复审仍由独立审查 Agent 在独立上下文中执行，不能由开发 Agent 自行宣布通过。通过后再次 `refresh-status` 和 `delivery-report`，只提交豁免状态文件并推送。
12. **PR。** 审查通过后 `agent-handoff.sh next` 点名已有命令：`scripts/rnd/pr-pipeline.sh create-or-update --task <编号>`。CI：`monitor-ci --pr <n>`，所有检查须完成；必需项 `rnd`/`backend`/`frontend` 须 SUCCESS；非必需项允许 skipped/neutral。合并：`merge-if-ready --task <编号>`（默认 dry-run，输出 `expected_head_sha`）。平台合并必须绑定该 SHA。仅 `running` 且 `--execute` 时由脚本调用合并。`paused` 时这些入口继续拒绝，不得合并。
13. **收尾。** 合并后在当前功能分支执行 `ledger.sh task-status <编号> 已完成`，把完成状态写入共享状态。`agent-handoff.sh next` 在回收到合并完成后提示台账已完成并执行下一次 `dispatch.sh once`。`dispatch.sh once` 先识别已合并 PR、把共享任务标为已完成并清空活动任务，再检查日上限。达到上限时下一项保留到次日。租约过期时执行 `scripts/rnd/agent-handoff.sh timeout-recover`：未超过 `max_retries` 则可续跑，超过则 blocked。可续跑时清除 `spawned_role` 与 `spawned_agent_id`，`next` 不再等待已失联 Agent。过期租约可由后续 `dispatch.sh once` 接管或重新 spawn。下一任务新建分支，回到第 1 步。

## 阶段映射

| phase | 下一步 |
| --- | --- |
| develop | 第 5–6 步 |
| checks | 第 7 步 |
| review | 第 8–11 步 |
| pr | 第 12 步 |

## 指纹范围

检查和审查共用代码树指纹。`STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`、`ISSUE_LEDGER.md` 不计入树哈希。任务状态列和授权列都不进入指纹。审查结论绑定 head、task、developer、reviewer 和 fingerprint。恢复共享结论时，本地 HEAD 必须等于该 head，或处于只修改豁免文件的后代。审查后允许只改这四份豁免文件的提交；闸门要求功能指纹与审查一致、当前 HEAD 是被审提交或其豁免后代、`commit_fingerprint(HEAD)` 一致，且该 HEAD 已推送。检查结果同样绑定 HEAD、分支和指纹。

## 分支同步

- 更新当前分支到它自己的远端：`git pull --ff-only`，或 `git fetch origin` 后 `git merge --ff-only origin/<当前分支>`。
- 让功能分支跟上 `main`：`git fetch origin main` 后 `git merge origin/main`。放弃合并用 `git merge --abort`。
- 更新本地 `main`：在 `main` 上 `git pull --ff-only`。
- 共享状态：只更新 orphan 分支 `rnd-state`，普通 push，冲突则重新读取并重新应用。禁止 force push。
- 禁止把其他分支合并进 `main`、禁止 `git rebase`、禁止 force push。

## 共享分支首次创建与恢复 running

`scripts/rnd/set-control.sh init-paused --owner-authorization "<说明>"` 仅在 `origin/rnd-state` 不存在时创建孤儿分支，初始 `paused`。授权说明由调用方自报。

`scripts/rnd/set-control.sh resume --owner-authorization "<说明>"` 要求有效授权说明，不依赖已有进行中任务。共享分支不存在时 resume 会创建它并设为 `running`；分支已存在时只改为 `running`。除 resume 外，没有其他路径会把 `control.mode` 写成 `running`。
