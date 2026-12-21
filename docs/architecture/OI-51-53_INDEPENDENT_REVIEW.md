# OI-51、OI-52、OI-53 独立代码审查报告

审查日期：2026-12-21。审查角色：独立代码审查。

审查基线：`3ba99df3fc01f3557fc1e8097cd95ab503cca1bc`（`main`，已含正式验收的 6D-4B）。

审查材料：`ai-media-studio-OI-51-53-review.zip`，并与当前仓库代码、测试、基线 HEAD 和开放项清单核对。

审查限制：未修改任何业务代码、测试或既有文档；未执行 Git add/commit/push；未运行 Alembic，未连接或修改任何数据库；未删除、移动或提交审查 ZIP；仅新增本报告。遵守“不修改数据库”限制，需要真实 PostgreSQL 夹具的集成测试没有独立重跑，本次对这些测试逐段审读了断言和实现，并另行运行了不涉及数据库的测试与探针。

## 1. 总体结论

**总体结论：不通过；OI-51 不通过，OI-52 通过，OI-53 通过。**

| 事项 | 结论 | 核心判断 |
| --- | --- | --- |
| OI-51 非法 UTF-8 | **不通过（P2）** | 8 个路由文件都捕获了 `UnicodeDecodeError`，4 个原始失败路由不再抛 500；但捕获后把异常吞掉并继续业务处理。对已存在的资产/选题或有效提示词，非法 UTF-8 请求体可以继续执行并返回 2xx，不满足基线关闭条件“非法 UTF-8 请求体返回 4xx”。35 条测试实际是 34 个路由/方法组合加 1 条覆盖检查，且随机 UUID 产生的 4xx 来自资源不存在。 |
| OI-52 取消 409 提示 | **通过** | 取消操作传入独立 409 文案；其他节点操作保留原文案；错误后重新读取服务器状态的逻辑未变；前后端测试覆盖两种分支。 |
| OI-53 提交冲突文案 | **通过（含 P3 测试证据缺口）** | 取消、恢复、重试分别返回准确的操作文案，HTTP 409 与 `serialization_failure` 错误码不变；事务服务和状态机未被修改。恢复测试缺少实例状态的显式断言，但代码路径和既有事务实现支持实例保持 `running`。 |

P0 为 0，P1 为 0，新增阻断问题为 **1 项 P2**（OI-51 未达到关闭条件），另有 2 项 P3。

**正式关闭建议：** 不建议正式关闭 OI-51，也不建议将三项作为一个整体标记为全部完成。OI-52、OI-53 可以单独关闭；OI-51 需修复或正式修订关闭合同后复验。

**下一阶段建议：** 暂不建议以“OI-51、OI-52、OI-53 均关闭”为前提进入下一阶段。若下一阶段不依赖 OI-51 关闭，OI-52、OI-53 的改动本身没有阻断问题，可在明确保留 OI-51 的前提下继续。

## 2. 审查前验证

### 2.1 准入检查

- 当前 HEAD：`3ba99df3fc01f3557fc1e8097cd95ab503cca1bc`，与给定基线一致。
- 工作区未提交范围：11 个修改文件和 4 个未跟踪文件，共 15 个，全部属于本轮 ZIP，没有混入其他批次。
- ZIP 实际 SHA-256：`cf2c3221254b653d9cc38e50de40087f974e5f1b0a757b5e667e4358ec67b758`。
- 预期 SHA-256：`cf2c3221254b653d9cc38e50de40087f974e5f1b0a757b5e667e4358ec67b758`，一致。
- `unzip -t ai-media-studio-OI-51-53-review.zip`：`No errors detected in compressed data`。
- 15 个成员全部为普通文件；无重复名称、绝对路径、`..` 路径穿越或反斜杠路径。
- `workflow_locks.py` SHA-256：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，与基线一致。
- 服务层 `workflow_step_runs.py`、模型、Alembic 迁移目录均无 diff；工作流状态机和人工恢复接口合同未改。

### 2.2 ZIP 15 个成员与工作区一致性

15 个成员与当前工作区文件逐字节一致。

| ZIP 成员 | 字节数 | SHA-256 | 与工作区一致 |
| --- | ---: | --- | --- |
| `apps/api/app/api/v1/artifact_versions.py` | 7747 | `7d96191855a7944ee154d5b0e6d9a6a196119d65f17bccade8730b9ed621c26c` | 是 |
| `apps/api/app/api/v1/assets.py` | 11442 | `aa22211310380ff9a2842ca71719504103d31573b340ddf19e553f1757dcad19` | 是 |
| `apps/api/app/api/v1/content_ideas.py` | 7327 | `6c5de7815c9aff90f4c82acb75aea748fa9f591146e02a16009519f8c95cb41b` | 是 |
| `apps/api/app/api/v1/executions.py` | 8063 | `f9d6e112ff65b5163636e42e732033522bb1e700c5ae2e6840ef4015cec8d4ca` | 是 |
| `apps/api/app/api/v1/prompt_files.py` | 4129 | `feb3affb19b89a9c2afbebc3ad2df7707eb3fc525e3d185110c8d7c3f6add98b` | 是 |
| `apps/api/app/api/v1/tasks.py` | 5902 | `dead9bb312336f32ea116ee0e2335d5ff0bffe73758b6f07737dac2471ff6d8e` | 是 |
| `apps/api/app/api/v1/workflow_definitions.py` | 12042 | `56b1eac335d2831eb36dc0f9874b68c09558f9450c55e8c9b178d1fbaa2d7367` | 是 |
| `apps/api/app/api/v1/workflow_instances.py` | 9274 | `a99526a24017835d1ac4988836b938cb8f814279e6089e31b79c808142d21b32` | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 14996 | `d89f2db23f3f661c2420c8a7856e49abf1b1c34593b221a1d8c639f2e0abe5b5` | 是 |
| `apps/api/tests/test_invalid_utf8_bodies.py` | 2490 | `5fae35e194ba31cf120973119965a56da6ce52d7c8225779166363771e702258` | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 124951 | `473936a6f40a913150b25cc60e1f7f6875b4ad19f88f0661c149cc1018233840` | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 18940 | `03d807e17e227df54a64129fd8b6074e2d7bdf236e80e4dc82b936e1edd4b531` | 是 |
| `apps/web/src/workflowConsole.test.ts` | 27196 | `1da55389a1d915ceb1738915d202916d75ae858ef9565be40543d0c3e690f506` | 是 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 20194 | `3c17f7fefa3844a00eebeae5ec295031497ea949791f6baf6cd41f0dcd347e79` | 是 |
| `docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md` | 5855 | `4ccf01e4099c0f13322c68006d9aa68088f0855282131aac653c2c6ed0cf55e6` | 是 |

## 3. OI-51 非法 UTF-8 审查

### 3.1 8 个路由文件的捕获

7 个 `reject_body_workspace_id` 和 `prompt_files` 的请求体解析均从仅捕获 `json.JSONDecodeError` 改为同时捕获 `(json.JSONDecodeError, UnicodeDecodeError)`：

- `apps/api/app/api/v1/artifact_versions.py:77-84`
- `apps/api/app/api/v1/assets.py:188-197`
- `apps/api/app/api/v1/content_ideas.py:108-117`
- `apps/api/app/api/v1/executions.py:150-159`
- `apps/api/app/api/v1/tasks.py:94-103`
- `apps/api/app/api/v1/workflow_definitions.py:171-180`
- `apps/api/app/api/v1/workflow_instances.py:153-162`
- `apps/api/app/api/v1/prompt_files.py:76-83`

从异常类型看，捕获范围是精确的：`UnicodeDecodeError` 只覆盖 `json.loads(bytes)` 的解码失败，`json.JSONDecodeError` 覆盖畸形 JSON。没有改成 `except Exception`，未发现其他异常被扩大捕获。正常 JSON 含 `workspace_id` 时仍返回 422 `workspace_id_not_allowed`；正常 JSON 不含该字段时依赖继续放行。

### 3.2 35 条测试与实际覆盖范围

`apps/api/tests/test_invalid_utf8_bodies.py` 共收集 **35 条测试**：

- 1 条 `test_every_guarded_router_is_covered`；
- 34 条参数化真实 HTTP 请求测试。

独立对照 FastAPI OpenAPI 路由表后确认：全部 v1 `POST/PATCH/PUT/DELETE` 操作共有 33 个，加上 `GET /api/v1/prompt-files/{prompt_key:path}`，实际路由/方法组合是 **34 个**；测试的 34 条参数化请求覆盖了全部 34 个组合，没有漏掉真实路由。实施报告把 35 条总测试写成“35 条 UTF-8 路由用例”不准确，实际是“34 条路由用例 + 1 条覆盖检查”。

4 个原始失败路由都在参数列表中：

1. `POST /api/v1/assets/{asset_id}/archive`
2. `DELETE /api/v1/assets/{asset_id}/task`
3. `POST /api/v1/content-ideas/{idea_id}/archive`
4. `GET /api/v1/prompt-files/{prompt_key:path}`

这些请求确实经过真实 FastAPI 路由和依赖；测试使用 `workflow_client` 和真实路由对象，不是直接调用解析函数。但测试把路径参数全部替换成随机 UUID，提示词路径使用仓库中不存在的 `writer/outline.md`，只断言 `400 <= status_code < 500`。

### 3.3 P2：原始失败路由仍吞掉非法 UTF-8，未满足关闭条件

- 位置：`apps/api/app/api/v1/assets.py:188-197,313-359`；`apps/api/app/api/v1/content_ideas.py:108-117,216-223`；`apps/api/app/api/v1/prompt_files.py:76-83`；`apps/api/tests/test_invalid_utf8_bodies.py:53-60,83-95`。
- 关闭条件：基线 `docs/architecture/6D-3_OPEN_ITEMS.md:41` 写明“非法 UTF-8 请求体在这些路由返回 4xx”。
- 现状：`reject_body_workspace_id` 捕获 `UnicodeDecodeError` 后直接 `return`，随后无请求体模型的写路由继续调用业务服务。
- 独立探针证据（不连接数据库，业务服务用记录调用后抛出的桩替代）：
  - `POST /api/v1/assets/{asset_id}/archive` 对非法 UTF-8 和非法 JSON 都到达业务服务；
  - `DELETE /api/v1/assets/{asset_id}/task` 对非法 UTF-8 和非法 JSON 都到达业务服务；
  - `POST /api/v1/content-ideas/{idea_id}/archive` 对非法 UTF-8 和非法 JSON 都到达业务服务；
  - `GET /api/v1/prompt-files/prompts/writer.md` 在有效提示词路径和文件读取桩下，对非法 UTF-8 返回 **200** 并执行文件读取。
- 测试为何没有暴露：`test_invalid_utf8_body_is_a_client_error` 对写路由使用随机 UUID，对提示词使用不存在的文件。因此返回的 4xx 是业务层的 404（资源不存在），不是请求体校验拒绝；如果目标真实存在，写路由会继续执行并可能返回 2xx，提示词读取会返回 200。
- 影响：非法 UTF-8 不再导致 500，但异常被吞掉后可以继续触发归档、解除任务关联等业务写入；这也使 OI-51 的正式关闭证据不成立。该行为与原有无请求体路由忽略畸形 JSON 的做法一致，并不扩大跨工作区能力，因为 workspace 始终由服务端确定，但它不符合本次验收条件。
- 修复建议：在不接受请求体的命令路由和提示词读取路由中，对非空且无法解码/解析的 JSON 请求体返回 422（例如 `json_invalid`），而不是继续执行；或重新审批并修改 OI-51 关闭条件为“无 500 且与畸形 JSON 一致忽略”，同时增加有效目标和有效提示词场景的测试。若保持当前关闭条件“返回 4xx”，必须修复实现。
- 补充测试建议：使用真实存在的资产、选题和提示词夹具，分别发送正常 JSON、非法 JSON、非法 UTF-8，断言精确状态码、错误码、业务是否执行以及数据库是否变化；不能只对随机不存在的 UUID 断言 `<500`。

### 3.4 提示词安全校验

`prompt_files.py` 只扩大了请求体解码的异常捕获；以下安全逻辑未改动：

- 查询参数和 JSON 请求体中的 `root`、`path`、`prompt_root`、`project_id` 仍被拒绝；
- `parse_prompt_key`、可信根 FD 校验、`read_prompt_from_root` 的路径、符号链接、类型、编码、大小和权限错误映射均未改。

不涉及数据库的 42 项提示词和范围测试全部通过。合法 JSON 携带 `prompt_root` 仍返回 422 `prompt_root_not_allowed`，未发现安全校验回归。

## 4. OI-52 取消 409 提示审查

### 4.1 结论：通过

- `apps/web/src/views/WorkflowConsoleView.vue:212-239` 的 `runAction` 增加可选 `conflictNotice` 参数，默认值保持原文案「节点正在被其他操作领取，已重新读取服务器状态。」。
- 取消操作在 `WorkflowConsoleView.vue:347-360` 显式传入「取消时发生并发冲突或锁超时，已重新读取服务器状态。」。
- 409 判断、通知赋值后的 `await load()` 以及请求守卫均未改变；失败后仍重新读取服务器状态。
- 前端测试 `workflowConsole.test.ts:684-724` 验证取消 409 使用新文案并触发一次重新读取；`workflowConsole.test.ts:726-746` 验证节点“领取”遇到 409 仍使用原节点冲突文案并重新读取。
- 独立执行前端 Vitest：3 个测试文件，54 passed；两套 `vue-tsc --noEmit` 均退出码 0。

未发现 OI-52 的功能或回归问题。

## 5. OI-53 提交冲突文案审查

### 5.1 结论：通过（含 1 项 P3 测试证据缺口）

- `apps/api/app/api/v1/workflow_step_runs.py:157-161,206-207` 为 `_map_write` 增加 keyword-only 的 `serialization_message` 参数，默认仍是重试文案。
- 取消路由在 `workflow_step_runs.py:360-374` 传入 `The cancel could not be committed.`。
- 恢复路由在 `workflow_step_runs.py:377-391` 传入 `The recovery could not be committed.`。
- 重试路由未传参数，保持 `The retry could not be committed.`。
- 独立探针确认三种文案的 HTTP 状态均为 409，错误码均为 `serialization_failure`；`lock_timeout` 等其他错误仍保持原状态码、错误码和文案。
- diff 只修改错误映射和调用参数；恢复请求体、幂等规则、状态机、服务层 `workflow_step_runs.py`、模型和迁移均未改。

事务与数据库状态：

- 取消的提交失败测试在 `test_workflow_step_runs.py:3065-3080`，注入 `_SerializationFailure` 后断言 HTTP 409、准确文案、实例和 attempt 均为 `running`。
- 恢复测试在 `test_workflow_step_runs.py:3083-3099`，注入持续序列化失败后断言 HTTP 409、准确文案，且唯一 attempt 仍为 `running`。服务层未改；`recover_step_run` 在 `_commit_write` 失败后调用 `_rollback_confirmed()`，旧行更新和新行插入会随未提交事务一起回滚，实例原本就是 `running`，代码不会在失败路径修改实例。
- 重试测试在 `test_workflow_step_runs.py:3102-3119`，断言默认文案保持原句；既有 4A 测试继续覆盖重试事务回滚。

## 6. P0、P1、P2、P3 问题清单

### P0

无。

### P1

无。

### P2

#### P2-01：OI-51 捕获异常后继续业务执行，未满足“非法 UTF-8 返回 4xx”的关闭条件

- 文件与位置：`apps/api/app/api/v1/assets.py:188-197,313-359`；`apps/api/app/api/v1/content_ideas.py:108-117,216-223`；`apps/api/app/api/v1/prompt_files.py:76-83`；`apps/api/tests/test_invalid_utf8_bodies.py:53-60,83-95`。
- 影响与修复建议见 3.3。

### P3

#### P3-01：实施报告把 35 条总测试误称为 35 条路由用例

- 位置：`docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md:11,47`；`apps/api/tests/test_invalid_utf8_bodies.py:40-63,83`。
- 证据：文件实际收集 35 条测试，其中 34 条是真实路由/方法参数化请求，1 条是前缀覆盖检查。全部 34 个实际 v1 写路由和提示词 GET 组合均已覆盖，功能覆盖没有缺口，但报告计数口径不准确。
- 修复建议：改为“34 条路由/方法请求用例 + 1 条覆盖检查，共 35 条”。

#### P3-02：恢复提交失败用例未显式断言实例仍为 running，报告证据表述偏强

- 位置：`apps/api/tests/test_workflow_step_runs.py:3083-3099`；`docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md:41`。
- 证据：实施报告称取消和恢复测试都断言失败后实例和 attempt 保持 `running`；取消测试确实同时断言二者，恢复测试只断言 attempt 列表为 `running`，没有 `_instance(...).status == "running"`。
- 影响：代码路径和未修改的事务逻辑都保证实例保持 `running`，当前不存在数据缺陷，但回归测试没有直接锁住报告声称的实例状态。
- 修复建议：在恢复序列化失败测试中补充实例状态为 `running` 的断言，或修正报告措辞。

## 7. 测试和回归结果

### 7.1 本次独立执行

遵守“不修改数据库”限制，本次未运行会启动或写入数据库的集成测试。执行的不涉及数据库的验证如下：

| 命令或探针 | 结果 |
| --- | --- |
| `npm test`（`apps/web`） | **3 个文件，54 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` | 退出码 0 |
| `npx vue-tsc --noEmit -p tsconfig.node.json` | 退出码 0 |
| `pytest tests/test_prompt_files.py tests/test_prompt_http.py tests/test_b2_scope.py tests/test_invalid_utf8_bodies.py::test_every_guarded_router_is_covered -q` | **43 passed**，1 条既有 Starlette/httpx 弃用警告 |
| OpenAPI 与实际路由对照 | 33 个写操作 + 1 个提示词 GET = 34 个实际路由/方法组合，与 34 条参数化请求一一匹配 |
| 7 个 `reject_body_workspace_id` 独立调用探针 | 空体、非法 JSON、非法 UTF-8 均静默返回；合法 JSON 含 `workspace_id` 返回 422；正常 JSON 放行 |
| 原始失败路由行为探针 | 3 个写路由对非法 UTF-8 仍到达业务服务；提示词 GET 在有效路径下返回 200 并执行读取，证明异常被吞掉后业务继续 |
| `_map_write` 独立探针 | 取消、恢复、重试分别返回准确文案；HTTP 409 与 `serialization_failure` 不变；`lock_timeout` 等其他错误不受影响 |
| `git diff --check` | 通过 |

### 7.2 实施报告中的数据库测试（已审读，未独立重跑）

实施报告记录：

- `pytest tests/test_invalid_utf8_bodies.py tests/test_workflow_step_runs.py -q`：122 passed；
- 后端全量排除两个迁移测试文件：377 passed；
- 前端 54 passed；
- 两个迁移测试文件的 4 个已知失败未运行、未修复。

本次逐条审读了新增的 35 条 OI-51 测试和 3 条 OI-53 测试：测试路径、请求方式、断言对象和事务注入方式均真实；但 OI-51 测试的随机资源 4xx 不能证明“非法请求体被拒绝”，这是 P2-01 的核心证据缺口。

### 7.3 回归结论

- 工作流状态机：未改。服务层 `workflow_step_runs.py` 无 diff。
- 人工恢复接口合同：未改。请求体、严格布尔、幂等规则、状态迁移和响应模型均未改。
- 数据库迁移：未改；Alembic、模型目录无 diff。
- `workflow_locks.py`：未改，摘要一致。
- 并发、事务和安全：未发现新增并发或锁问题；异常捕获范围精确，未扩大为通用 `Exception`。提示词查询参数和合法 JSON 请求体的根路径限制保持不变。
- OI-52、OI-53 没有状态机或事务行为回归。

## 8. 最终验收建议与未解决事项

### 8.1 验收结论

- **OI-51：不通过。** P2-01 未关闭，不能正式关闭 OI-51。
- **OI-52：通过。** 建议正式关闭 OI-52。
- **OI-53：通过。** 建议正式关闭 OI-53；P3-02 可随 OI-51 整改顺手补齐。
- **三项整体：不通过。** 不建议将 OI-51、OI-52、OI-53 同时标记为已解决，也不建议以三项全部关闭为前提进入下一阶段。

### 8.2 未解决事项

1. P2-01：OI-51 的非法 UTF-8 请求体在无请求体路由和提示词读取路由中被吞掉，未按基线关闭条件返回 4xx，现有随机资源测试存在假阳性。
2. P3-01：实施报告的路由用例计数口径错误。
3. P3-02：恢复提交失败测试缺少实例状态显式断言，报告措辞偏强。
4. OI-05 自动超时/租约/心跳、OI-19、OI-43 等其他历史开放项保持原状态，不在本轮范围内，未擅自关闭。
