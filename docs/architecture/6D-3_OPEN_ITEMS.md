# 6D-3 未完成事项

修订日期：2026-12-21。这份清单合并审计报告、实施报告和验收修订。状态只使用：未解决、部分解决、已解决、待验证。2026-12-21 的状态变化依据 `docs/architecture/6D-4B_IMPLEMENTATION_REPORT.md` 和当次仓库测试，并经 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 独立复核；6D-4B 已据此正式验收通过。OI-52、OI-53 经 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md` 独立审查通过；OI-51 该轮不通过，整改后经 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW_R2.md` 第二轮独立审查通过。三项均已正式关闭。

没有在本次仓库测试里复跑、也没有提交进回归用例的行为，不标已解决。审查叙述只能说明曾经有过外部探针，不能代替仓库证据。

“阻断模型/Agent”指未完成时不能接入真实 GPT/DeepSeek 或 Agent 自动执行。“阻断可靠性开工”指未完成时不能开始 6D-4。下面这些 P1 是 6D-4 要做的内容，不挡住开工。

OI-07 停止使用。它把“同键并发领取已有测试”和“重试回放没有测试”写在一行，前半句不成立。缺口拆到 OI-22、OI-23。

疑似冗余只登记、不删除。`@types/node` 不再放在这个名单里。

`docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md` 是 `f5c0b74` 时点的历史快照。其中把同键领取写成已解决、把成果插入前回滚写成成果回滚已解决、把 `@types/node` 写成可能多余，都不作为最新结论。最新计数和状态以本清单为准。

## 未关闭

| 编号 | 来源 | 原编号 | 状态 | 优先级 | 阻断模型/Agent | 阻断可靠性开工 | 问题 | 关闭条件 | 验证 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OI-05 | 6D-3B 计划 | 正式设计 8.1 | 部分解决 | P1 | 是 | 否 | 人工恢复已实现。自动超时、租约、心跳和 worker 失联已实现，本地独立实现审查已完成，**人工验收前不能关闭本项** | 人工部分：同一事务先终态化再插入；插入失败则旧行仍是 `running`；并发恢复只有一方成功；迟到结果被拒绝。自动部分：租约、凭证、心跳、回收、迁移和回归测试通过，并完成独立实现审查 | 人工部分见 `test_workflow_step_runs.py` 的 recover 用例。自动部分见 `test_workflow_leases.py` 和 `test_workflow_lease_migration.py`。本地独立实现审查通过并已整改复测。等待人工验收，本项保持部分解决 |
| OI-01 | B2-1 | Codex 版本并发 | 未解决 | P2 | 否 | 否 | 不同源版本并发创建同一 slug 时，`max(version)+1` 可能让一方得到 409，不能保证连续版本号。这是改进项，不再列为 P1 | 并发创建得到连续版本，或明确的可重试冲突且不丢版本 | `create_workflow_definition_version` 的双 Session 测试 |
| OI-06 | B2-2 | P2-3 | 未解决 | P2 | 否 | 否 | 显式重跑只接受 `failed`。`succeeded` / `cancelled` 旧行不能从这条路径再执行 | 若产品确认只重试失败，把范围写进计划并保持测试；若要重跑已成功步骤，另开状态机设计 | 多步骤且实例仍为 `running` 时，对已成功步骤调用 retry |
| OI-09 | B2-2 / 6D-3C | P2-2 | 部分解决 | P2 | 否 | 否 | 执行控制台现在对 `ApiError` 和网络错误都会重新读取。测试只覆盖审核 422，没有单独的节点执行 422 或响应丢失用例 | 节点领取、开始、成功、失败、重试的 422，以及网络失败，都有刷新断言 | 扩展 `workflowConsole.test.ts`，用可控响应而不是真实双标签 |
| OI-10 | 6D-3C | 实施报告遗留 | 未解决 | P2 | 否 | 否 | 工作流实例列表只取第 1 页、每页 100。`total` 更大时只显示提示 | 列表能继续请求后续页，或明确这是工作台上限并有测试锁住 | `WorkflowListView.vue` 对 `total > items.length` 的加载 |
| OI-11 | 6D-3C | 实施报告遗留 | 部分解决 | P2 | 否 | 否 | 成果中心的历史、类型和键筛选只用当前接口页。执行控制台的 `listAllArtifacts` 会继续请求后续页 | 两处加载范围一致，或页面写明筛选不出当前页 | 超过一页的成果夹具 |
| OI-12 | 6D-3C | 实施报告 | 待验证 | P2 | 否 | 否 | 素材登记调用 `POST /projects/{id}/assets`。本次没有重新完成一次成功写入 | 隔离库里完成一次符合存储规则的登记，或维持为已知边界并写明未复验 | 隔离环境调用登记接口。不连工作室库 |
| OI-13 | 6D-3C | 实施报告 | 待验证 | P2 | 否 | 否 | 样式在 900px 以下是单列。本次没有重新打开浏览器 | 桌面和窄屏各走一遍七个导航和执行页 | 浏览器点验。历史截图不能算本次证据 |
| OI-14 | B1 | B1-R1 P2-4 | 部分解决 | P2 | 否 | 否 | Python 与数据库 CHECK 的完整一致性只核对了提示词键的正则子串。其余规则没有逐条重对 | 规范化比较完整 CHECK，或用 `pg_get_constraintdef()` 跑边界矩阵 | 导入期断言加隔离库对照。不改已验收锁 |
| OI-15 | B1 / 测试 | B1 旧夹具 | 未解决 | P2 | 否 | 否 | 旧用例和两个 Alembic 文件会连接工作室数据库，或在该服务器上建临时库。本次未运行 | 这些用例改到隔离库后再跑 | 见验收报告第 7 节排除清单。跑之前确认连接串不是工作室 URL |
| OI-31 | B2-3 | 实施报告遗留 | 部分解决 | P2 | 否 | 否 | 多个节点成功时仍共用 `script/step-result`。逻辑成果链按类型和键串联，不按节点切开 | 每个节点有自己的逻辑键，或正式记下这是跨节点一条链并补并发版本测试 | 两步都成功，检查 `artifact_key` 与 parent |
| OI-32 | B2-3 | 实施报告链尾 | 部分解决 | P2 | 否 | 否 | 控制台只允许操作尚未被后续节点接走的链尾。这是界面约束，后端仍按 OI-31 保存一条链 | 界面规则与数据模型的对应写进测试，避免链尾按钮作用到后一节点的版本 | 现有 Vitest「later step version」保留，并说明它不改变存储 |
| OI-33 | 6D-3C | 页面上限 | 未解决 | P2 | 否 | 否 | 选题选择最多取 100 条。成果页和审核页都是 `listIdeas(..., 1, 100)` | 继续翻页，或在界面固定写明只显示前 100 条且测试锁住 | 构造超过 100 条的项目 |
| OI-34 | 6D-3C | 页面上限 | 未解决 | P2 | 否 | 否 | 工作台扫描选题时只取前 20 条，再对各条取一页成果 | 扫描范围与文案一致，超过 20 条时不能显示成全项目统计 | `DashboardView.vue` 的 `listIdeas(id, 1, 20)` |
| OI-35 | 6D-3C | 页面上限 | 未解决 | P2 | 否 | 否 | 审核中心不是全库待审核队列。它只看当前项目已加载选题里的 `submitted` 成果 | 有专用队列接口，或页面继续声明不是全库并有测试 | `ReviewsView.vue` |
| OI-36 | 6D-3C | 页面上限 | 未解决 | P2 | 否 | 否 | 项目选择最多 100 个。`listProjects(1, 100)` | 超过 100 个时能换页，或顶栏写明只显示已加载的一页 | `projects.ts` |
| OI-37 | 6D-3C | 计划外能力 | 未解决 | P2 | 否 | 否 | 工作区切换接口不存在。顶栏写明由服务端固定 | 若仍是单工作区，保持无切换入口；若要切换，先有后端合同 | 设置页和顶栏没有切换请求 |
| OI-38 | 6D-3C | 计划外能力 | 未解决 | P2 | 否 | 否 | 没有素材文件上传。登记只提交路径，不是真实文件入库 | 上传若要做，单独设计存储；在此之前界面保持“不会上传文件” | 路由里没有上传端点 |
| OI-39 | 6D-3C | 页面上限 | 未解决 | P2 | 否 | 否 | 没有全库统计。工作台的待审核和成果只覆盖已加载范围 | 统计接口按项目聚合，或文案继续声明不是全库 | 工作台文案与请求参数 |
| OI-40 | 6D-3C | 计划外页面 | 未解决 | P2 | 否 | 否 | 没有模板编辑页。模板服务已有草稿修改和发布接口，控制台没有页面 | 有编辑页，或明确模板维护仍在接口层 | 路由表没有模板页 |
| OI-41 | 6D-3C | 原 OI-R4 | 部分解决 | P2 | 否 | 否 | 接入请求守卫不等于每个页面的竞态都已验证。执行控制台的操作序号在组件实例内只增不减，离开页面只丢掉进行中的目标。可控 Promise 已覆盖 A→B→A 迟到成功、迟到失败、旧 finally 不删除新令牌、旧响应不清空新表单、旧响应不覆盖新通知、项目切换、卸载，以及步骤与成果并行。设置页健康检查仍没有独立的迟到成功、失败或卸载用例 | 设置页也有迟到成功、失败和卸载用例；其余页面不回退。浏览器点验仍未做，不能把本项标成已解决 | `staleResponse.test.ts`。见 `6D-3C_R3_FINAL_6D-4C_IMPLEMENTATION_REPORT.md` |
| OI-43 | B1 | B1-R1 P2-3 | 未解决 | P2 | 否 | 否 | `workflow_write` 的回滚失败会盖住原异常，锁状态清理放在 `rollback()` 之后。修复会碰到 `workflow_locks.py`，6D-4 不改这个文件 | 单独立项修改锁模块，保留原异常，并在回滚失败后使 Session 不可再当正常事务使用 | 注入 `rollback()` 失败。在立项前不要顺手改锁 |
| OI-54 | OI-51-53 审查 | 第一轮审查 P3-02 | 未解决 | P3 | 否 | 否 | 恢复提交序列化失败用例 `test_recover_serialization_conflict_message_names_recovery` 只断言 attempt 保持 `running`，没有显式断言实例状态。代码路径保证实例不变 | 用例断言实例仍为 `running` | 在该用例补 `_instance(...).status == "running"` |
| OI-55 | OI-51-53 审查 | 第二轮审查 P3-R2-01 | 未解决 | P3 | 否 | 否 | 非法 UTF-8 的 400 错误体有两种格式：手工解析路由返回结构化 `invalid_body_encoding`，带 Pydantic 请求体的路由返回 FastAPI 默认文本。状态码一致，业务都不执行 | 若需要统一机器可读错误体，先定 API 约定再统一处理 | 各路由非法 UTF-8 响应体一致 |
| OI-56 | OI-51-53 审查 | 第二轮审查 P3-R2-02 | 未解决 | P3 | 否 | 否 | 项目归档收到非法 UTF-8 的拒绝只由 34 路由矩阵和无数据库探针证明，没有真实存在项目的状态和 `updated_at` 不变断言 | 补一条真实项目归档的副作用用例 | `test_invalid_utf8_bodies.py` 新增真实项目用例 |
| OI-16 | 前端 | 6D-3C | 未解决 | P3 | 否 | 否 | `HomeView.vue` 与 `data/mockStudio.ts` 仍在树里，路由不再使用。疑似冗余，待评估，不删除 | 单独批准后再删或改作它用 | `router/index.ts` 不引用 `HomeView` |
| OI-17 | 前端 | 6D-3C | 未解决 | P3 | 否 | 否 | `PageHeader.vue` 没有被页面引用。疑似冗余，待评估，不删除 | 开始使用，或单独批准后删除 | 全仓库无其他 import |
| OI-18 | 后端 | 多服务 | 未解决 | P3 | 否 | 否 | `_sqlstate` 与 `reject_body_workspace_id` 在多个服务和路由里各写一份。疑似重复，待评估，不合并 | 单独批准的重构，行为测试保持不变 | 选题、模板、实例、执行、成果及相关更早路由 |
| OI-19 | 仓库 | 提交清单 | 未解决 | P3 | 否 | 否 | 审查 ZIP 留在仓库根且未跟踪。本轮开始时已有 13 个，含审计包 `ai-media-studio-6D-4A-4C-R3-audit.zip`。本轮再新增整合整改包，不覆盖旧包 | 单独批准后再移出仓库。本次不移动 | `git status` 仍能看到这些 ZIP 文件名 |
| OI-45 | B1 | B1-R1 P3-1 | 未解决 | P3 | 否 | 否 | 模块热重载后，新的监听函数不会被 `event.contains` 认成旧监听，可能再注册一个回调。当前回调只做幂等 `pop` | 热重载只保留一个 `after_transaction_end` 监听 | 在测试里重新执行安装函数并数监听器。不改锁顺序 |
| OI-47 | B1 | B1-R1 P3-4 | 未解决 | P3 | 否 | 否 | 锁测试用字符串判断 URL 里没有 `5432`，高位端口偶然包含这几位会误报。`docker rm -f` 的返回码没有检查。该容器库名是 `wf_lock` | 解析端口数字并断言不是 5432；清理失败时留下返回码 | `test_workflow_locks_postgres.py` |
| OI-50 | B2-3 / 6D-3C | 仓库证据 | 待验证 | P3 | 否 | 否 | 仓库内没有 B2-3 和 6D-3C 的独立审查 Markdown。ZIP 清单写明包内也没有单独审查报告。不能把实施报告中的审查句当成已核对 | 找到并归档独立审查原文，或明确这两批没有独立审查 | 在 `docs/architecture` 与两个 ZIP 成员名单中查找。本次未解压 ZIP |

## 已解决或已排除的误报

| 编号 | 问题 | 证据 |
| --- | --- | --- |
| OI-51 | 其他路由非法 UTF-8 请求体可能返回 500 | 手工解析请求体的路由遇到非法 UTF-8 立即返回 400 `invalid_body_encoding`，带 Pydantic 请求体的路由由 FastAPI 返回 400，均在业务和数据库操作之前终止；`tasks` 归档和 `projects` 归档补上请求体检查。`test_invalid_utf8_bodies.py` 共 42 条：34 个路由/方法组合全部返回 400，真实资产归档与解除关联、真实选题、任务、模板断言状态不变，有效提示词路径非法 UTF-8 返回 400 而非 200，随后正常请求仍成功。第一轮审查 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md` 不通过；整改后第二轮审查 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW_R2.md` 通过，正式关闭 |
| OI-52 | 取消实例 409 沿用节点领取文案 | 取消操作传入专用文案「取消时发生并发冲突或锁超时，已重新读取服务器状态。」，其余操作仍用原文案，刷新行为不变。见 `workflowConsole.test.ts` 的取消 409 用例和「keeps the claim conflict notice…」。`docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md` 与 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW_R2.md` 两轮审查均通过，正式关闭 |
| OI-53 | 取消提交冲突文案写 retry | 409 `serialization_failure` 文案按操作区分：取消为 “The cancel could not be committed.”，恢复为 “The recovery could not be committed.”，重试保持原句。错误码和状态码不变。`test_cancel_serialization_conflict_message_names_cancel`、`test_recover_serialization_conflict_message_names_recovery`、`test_retry_serialization_conflict_message_is_unchanged`。两轮 OI-51-53 独立审查均通过，正式关闭。恢复提交失败用例未显式断言实例状态，见 OI-54 |
| OI-04 | pending/running 取消及传到实例没有服务和路由 | `POST /workflow-instances/{id}/cancel`。`draft`/`running` 可取消；活动 attempt 变 `cancelled`；已成功步骤保留；重复取消 200；与成功并发只有一方提交。`test_cancel_draft_with_zero_active_attempts`、`test_cancel_running_with_zero_active_after_first_step_success`、`test_repeat_cancel_is_idempotent`、`test_cancel_and_succeed_race_one_terminal`、`test_cancel_route_and_recover_route`。整改后取消在服务内提交再返回，见 `test_cancel_commits_before_returning`、`test_cancel_route_commit_failure_is_not_200`、`test_two_cancels_race_one_terminal_no_new_attempt`。`docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 复核通过，随 6D-4B 正式验收关闭 |
| OI-02 | `/retry` 不回放原 attempt。旧键和新键被混成同一种失败 | 旧键仍是 409 `workflow_step_run_conflict`。新键首次 201，再次调用 200 且 id 不变。双 Session 同键只留一行。`test_same_key_replays_without_a_second_attempt`、`test_same_key_two_sessions_create_one_attempt`、`test_retry_route_distinguishes_create_replay_and_conflict` |
| OI-03 | 提示词根只对最后一段使用 `O_NOFOLLOW`，祖先目录仍可以是符号链接 | `open_prompt_root` 从文件系统根逐段 `openat`。祖先符号链接和打开中途失败都会关掉已打开的描述符并拒绝启动。`test_symlink_ancestor_refuses_and_closes_descriptors`、`test_partial_root_open_closes_descriptors`、`test_startup_failure_does_not_leak_a_descriptor`。`workflow_locks.py` 的 SHA-256 仍是 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550` |
| OI-23 | `/retry` 同键重放没有回归测试 | 与 OI-02 同一组用例。父行键 409，直接后继 200，双 Session 同键只有一行 |
| OI-24 | 旧、新 attempt 并发交错没有仓库测试 | `test_late_old_success_does_not_replace_a_new_failure`、`test_late_old_failure_does_not_replace_a_new_success`。旧行保持原终态，成果只属于新 attempt |
| OI-21 | 提示词没有 HTTP 读取接口 | `GET /api/v1/prompt-files/{prompt_key:path}`。`test_prompt_http.py` 覆盖正常读取、404、非法路径、`..`、符号链接、超长、超大、权限、客户端根和 `project_id`。响应不含绝对路径和文件外的内容 |
| OI-44 | `os.stat` 的 `OSError` 都被当成符号链接，关闭失败可能盖住原异常 | `EACCES` 归为 `PromptAccessError`，`ENAMETOOLONG` 归为 `PromptPathInvalidError`。文件类型错误发生时，关闭失败仍抛出原来的 `PromptFileTypeError`。见 `test_stat_permission_error_is_not_a_symlink`、`test_long_segment_is_invalid_not_unavailable`、`test_close_failure_preserves_file_type_error` |
| OI-20 | `@types/node` 被当成可能多余的依赖 | `apps/web/tsconfig.node.json` 写着 `"types": ["node"]`，`tsconfig.json` 引用它。Vite 与 Vitest 也声明需要这份类型。它是构建配置依赖，不是疑似冗余文件 |
| OI-R2 的窄范围 | 校验和在插入成果之前失败时，步骤保持 `running`，成果数为 0 | `test_checksum_failure_rolls_back_the_step_update`。这不关闭 OI-25 |
| OI-R3 | 项目列表失败被显示成 0 个项目且没有错误 | `projects.ts` 清空列表、删除 `ams.projectId` 并重新抛出。顶栏显示 `projectsError` |
| OI-R5 | 成果翻页失败仍停在新页码 | `ArtifactsView.turn` 在当前请求仍有效时恢复 `previous`。过期请求不再改页码 |
| OI-R6 | 工作台统计范围含糊 | 页面写明总数来自列表，待审核和成果只覆盖已加载范围，成果没有时间字段 |
| OI-R7 | 已注册页面是否仍用模拟业务数据 | 路由七页和执行页调用 API。`mockStudio` 不再被路由使用。文件是否删除见 OI-16 |
| OI-08 | 领取锁超时 | `test_claim_lock_timeout_rolls_back`：项目锁被占用时领取约 2 秒后 `StepRunLockTimeoutError`，尝试数为 0，实例仍是 `draft`。重试侧仍见 `test_retry_lock_timeout_does_not_compensate` |
| OI-22 | 同键并发领取 | `test_same_key_two_sessions_claim_one_attempt`。不同键用例 `test_two_sessions_cannot_claim_the_same_step` 保留 |
| OI-25 | 成果插入后汇总失败整笔回滚 | `test_aggregate_failure_after_artifact_insert_rolls_back`：步骤仍为 `running`，成果数为 0，实例仍为 `running` |
| OI-26 | 领取侧实例更新失败回滚 | `test_claim_instance_update_failure_leaves_no_attempt`。重试侧仍见 `test_instance_reopen_failure_leaves_no_orphan_attempt` |
| OI-27 | 归档与跨工作区矩阵 | `test_archived_and_foreign_writes_do_not_change_rows` 覆盖项目归档、选题归档下的 start/succeed/fail/retry，以及跨工作区的这四个写路径 |
| OI-28 | 同一选题双实例版本链 | `test_two_instances_on_one_idea_keep_a_version_chain`：两笔成功，版本 1、2，后一版 parent 指向前一版 |
| OI-46 | 替换竞态测试不稳定 | 根因是测试假设，不是越界读取。空文件窗口不再要求正文等于 `SAFE_CONTENT`；目录切换允许拒绝用的 `PromptPathInvalidError`。仍断言不返回 `SECRET_OUTSIDE`。整改后连续 40 次通过 |
| OI-49 | 三种 409 共用文案 | 活动冲突仍是原句。旧键冲突改成 “This idempotency key does not identify a direct retry.”，code 仍是 `workflow_step_run_conflict`。成果冲突改为 `artifact_version_conflict`。`test_conflict_messages_are_distinct` |
| D-01 | 重试提交后 `refresh()` 重新打开事务 | 提交后重新读取并 `expunge`，再提交结束只读事务。`test_retry_return_leaves_no_open_transaction` 与 `test_retry_lock_timeout_and_rollback_leave_no_open_transaction` 在真实 PostgreSQL Session 上断言返回后 `in_transaction()` 为假 |
| D-02 | 根目录打开后被换成符号链接 | `test_replaced_root_path_keeps_the_opened_directory`：仍读到原根的 `SAFE`，不读 `SECRET_OUTSIDE`，正常和失败路径后根 FD 关闭 |

OI-R1 和 OI-R4 已从这里移出。OI-R1 见 OI-22。OI-R4 见 OI-41。

## 明确排除

这些不是缺陷，6D-4 也不把它们做进来。

- 真实 GPT/DeepSeek 模型调用。
- Agent 自动执行。`executor_kind` 可以存 `agent`，领取仍是人工接口。
- 自动发布。
- 分布式任务队列，以及 Redis。
- 模型供应商表和 `ai_invocations`。
- `VideoTask` 状态机改造。
- 未批准的工作室库迁移。当前代码迁移 head 是 `b7e4c1a90d25`，工作室库已升级到该修订。
- 第八张业务表、用户表、成员表、Agent 配置表。
- n8n 生产编排。`workflows/n8n/` 仍只是目录。

## 计数

未关闭：P0 为 0，P1 为 1（OI-05 部分解决，自动超时仍开），P2 为 21，P3 为 10。部分解决和待验证都算未关闭。2026-12-21 按仓库测试关闭 OI-04，并将 OI-05 标为部分解决（人工恢复已落地，自动超时仍开）。OI-41 仍是部分解决。OI-43 仍是未解决。本轮为清理路径新增了不拒绝归档的锁函数，原有锁顺序和普通归档拒绝保持不变。OI-19 仍是未解决。6D-4B 独立审查整改新增 OI-51（P2）和 OI-52（P3）；OI-05 人工部分补了双 Session 并发与迟到旧失败用例，自动部分仍开。2026-12-21 依据 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 正式验收 6D-4B：OI-04 维持关闭，OI-05 维持部分解决，OI-51、OI-52 维持未解决，新增 OI-53（P3，即 R2 的 P3-R2-01）。2026-12-21 独立审查通过 OI-52、OI-53，两项保持已解决；OI-51 审查不通过，整改后恢复为未解决并计入 P2，等待独立复审。2026-12-21 依据 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW_R2.md` 正式关闭 OI-51、OI-52、OI-53；新增 OI-54（P3-02）、OI-55（P3-R2-01）、OI-56（P3-R2-02）。OI-05、OI-19、OI-43 等历史事项状态不变。2026-12-21 新增 OI-05 自动部分设计稿，状态仍为部分解决。2026-12-21 第一轮独立架构审查有条件通过，设计稿已完成第二轮整改。同日已按第二轮意见实现自动部分并升级工作室库。本地独立实现审查通过并完成整改复测，等待人工验收，OI-05 状态仍为部分解决。
