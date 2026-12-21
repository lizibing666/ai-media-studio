# OI-51、OI-52、OI-53 实施记录

日期：2026-12-21。基线 HEAD：`3ba99df3fc01f3557fc1e8097cd95ab503cca1bc`（已含正式验收的 6D-4B）。分支 `main`。本轮没有 commit、push、reset、clean、stash 或 checkout。没有迁移。没有修改 `workflow_locks.py`（SHA-256 仍为 `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`）。没有改工作流状态机、人工恢复接口合同，没有实现恢复按钮、自动超时、租约或心跳，没有处理其他历史遗留事项。

来源：`docs/architecture/6D-3_OPEN_ITEMS.md` 中的 OI-51、OI-52、OI-53；后两项对应 `docs/architecture/6D-4B_INDEPENDENT_REVIEW_R2.md` 的 P3-R2-02 和 P3-R2-01。

## 1. OI-51 非法 UTF-8 请求体

### 1.1 修复前实测

新增 `apps/api/tests/test_invalid_utf8_bodies.py`，枚举全部 v1 路由模块的写路由和提示词读取路由，共 35 个，对每个路由发送 `{"title":"\xff\xfe"}`。修复前 4 个路由失败，测试客户端直接收到未处理的 `UnicodeDecodeError`：

- `POST /api/v1/assets/{asset_id}/archive`
- `DELETE /api/v1/assets/{asset_id}/task`
- `POST /api/v1/content-ideas/{idea_id}/archive`
- `GET /api/v1/prompt-files/{prompt_key}`

它们没有 Pydantic 请求体模型，请求先进入只捕获 `json.JSONDecodeError` 的手工解析。其余 31 个路由带 Pydantic 请求体，由 FastAPI 先返回 422，没有触发 500。`projects`、`tasks` 归档路由没有手工解析，不受影响。

### 1.2 修复

以下位置把 `except json.JSONDecodeError` 改为 `except (json.JSONDecodeError, UnicodeDecodeError)`，行为与 `workflow_step_runs.py` 一致，其他逻辑不变：

- `apps/api/app/api/v1/assets.py`、`artifact_versions.py`、`content_ideas.py`、`executions.py`、`tasks.py`、`workflow_definitions.py`、`workflow_instances.py` 的 `reject_body_workspace_id`
- `apps/api/app/api/v1/prompt_files.py` 的请求体解析：非法 UTF-8 与畸形 JSON 一样视为没有可检查的请求体，随后仍执行路径和文件校验

修复后，4 个路由不再抛异常，返回各自原有的业务结果（4xx 或正常读取）。

## 2. OI-52 取消 409 文案

`apps/web/src/views/WorkflowConsoleView.vue` 的 `runAction` 增加可选的 409 文案参数，默认仍是「节点正在被其他操作领取，已重新读取服务器状态。」。取消实例传入「取消时发生并发冲突或锁超时，已重新读取服务器状态。」。409 判断、重新读取和失败后的状态刷新逻辑不变。

测试：`workflowConsole.test.ts` 的取消 409 用例改为断言新文案；新增用例断言节点领取遇到 409 时仍显示原文案并重新读取。

## 3. OI-53 提交冲突文案

`apps/api/app/api/v1/workflow_step_runs.py` 的 `_map_write` 增加 `serialization_message` 参数，默认值保持 “The retry could not be committed.”。取消路由传入 “The cancel could not be committed.”，恢复路由传入 “The recovery could not be committed.”。错误码仍是 `serialization_failure`，HTTP 仍是 409。重试、领取、开始、成功、失败等路由文案不变。

恢复路由的文案一并修改，是因为它同样复用了 retry 文案；状态码、错误码、请求体和幂等规则都没有变化。

测试：`test_cancel_serialization_conflict_message_names_cancel`、`test_recover_serialization_conflict_message_names_recovery`、`test_retry_serialization_conflict_message_is_unchanged`。前两个还断言失败后实例和 attempt 仍为 `running`。

## 4. 测试

| 命令 | 结果 |
| --- | --- |
| `pytest tests/test_invalid_utf8_bodies.py tests/test_workflow_step_runs.py -q` | **122 passed**（含 35 条 UTF-8 路由用例、覆盖检查和 3 条 OI-53 用例） |
| 后端全量（排除 `test_asset_status_migration.py`、`test_content_workflow_schema.py`） | **377 passed** |
| `npx vitest run`（`apps/web`） | **3 文件，54 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` / `tsconfig.node.json` | 均退出码 0 |
| `git diff --check` | 通过 |

两个迁移测试文件的 4 个已知失败与本轮无关，未运行、未修复。

## 5. 文件

| 文件 | 变更 |
| --- | --- |
| `apps/api/app/api/v1/assets.py` 等 7 个路由文件 | OI-51 |
| `apps/api/app/api/v1/prompt_files.py` | OI-51 |
| `apps/api/app/api/v1/workflow_step_runs.py` | OI-53 |
| `apps/api/tests/test_invalid_utf8_bodies.py` | OI-51 测试 |
| `apps/api/tests/test_workflow_step_runs.py` | OI-53 测试 |
| `apps/web/src/views/WorkflowConsoleView.vue` | OI-52 |
| `apps/web/src/workflowConsole.test.ts` | OI-52 测试 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 关闭三项并更新计数 |
| `docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md` | 本记录 |

## 6. 遗留

- OI-05 自动部分、OI-19、OI-43 等其他未关闭事项不变。
- 控制台 409 文案仍未按其余操作逐一区分；本轮只改取消，符合 OI-52 的关闭条件。

## 7. 审查 ZIP

```bash
zip -X ai-media-studio-OI-51-53-review.zip \
  apps/api/app/api/v1/artifact_versions.py \
  apps/api/app/api/v1/assets.py \
  apps/api/app/api/v1/content_ideas.py \
  apps/api/app/api/v1/executions.py \
  apps/api/app/api/v1/prompt_files.py \
  apps/api/app/api/v1/tasks.py \
  apps/api/app/api/v1/workflow_definitions.py \
  apps/api/app/api/v1/workflow_instances.py \
  apps/api/app/api/v1/workflow_step_runs.py \
  apps/api/tests/test_invalid_utf8_bodies.py \
  apps/api/tests/test_workflow_step_runs.py \
  apps/web/src/views/WorkflowConsoleView.vue \
  apps/web/src/workflowConsole.test.ts \
  docs/architecture/6D-3_OPEN_ITEMS.md \
  docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md
```

ZIP 的 SHA-256 写在交付说明中，不写入本记录。

## 8. 停止

实现、测试、文档和审查包已完成，等待独立审查。本轮不 commit、不 push。

## 9. 独立审查后的 OI-51 整改（2026-12-21）

依据 `docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md`。该审查判定 OI-51 不通过（P2-01），OI-52、OI-53 通过。本轮只整改 OI-51；OI-52、OI-53 的实现和测试未改。没有迁移，没有改 `workflow_locks.py`、服务层、模型或状态机，没有 commit。

### 9.1 审查指出的问题

上一轮捕获 `UnicodeDecodeError` 后直接 `return`，请求继续进入业务逻辑。对真实存在的资产、选题，非法 UTF-8 请求体仍会执行归档或解除关联；对有效提示词路径会返回 200。上一轮测试使用随机 UUID 和不存在的提示词路径，得到的 4xx 实际是 404，属于假阳性。

### 9.2 修复

- 手工解析请求体的路由遇到非法 UTF-8 立即返回 HTTP 400，`detail = {"code": "invalid_body_encoding", "message": "Request body is not valid UTF-8."}`，不再继续执行：`assets`、`artifact_versions`、`content_ideas`、`executions`、`tasks`、`workflow_definitions`、`workflow_instances`、`workflow_step_runs` 的 `reject_body_workspace_id`，以及 `prompt_files` 的请求体解析和 `recover_payload`。
- 补上原先完全不检查请求体的两个无请求体命令路由：`POST /tasks/{task_id}/archive` 和 `POST /projects/{project_id}/archive`。`projects.py` 新增与其他路由相同的请求体检查。
- 带 Pydantic 请求体的路由由 FastAPI 请求体解析先拦截，返回 HTTP 400 “There was an error parsing the body”，业务不执行。这是 FastAPI 既有行为，本轮未改。
- 合法 JSON 含 `workspace_id` 仍返回 422 `workspace_id_not_allowed`；畸形但编码合法的 JSON 行为不变：无请求体路由按原样忽略，有请求体路由仍返回 422。OI-51 只覆盖编码。
- `test_workflow_step_runs.py` 中恢复路由非法 UTF-8 的断言由 422 `json_invalid` 改为 400 `invalid_body_encoding`。这是 OI-51 的错误语义变化，恢复接口的请求体、幂等和状态规则不变。

### 9.3 测试

`apps/api/tests/test_invalid_utf8_bodies.py` 重写，共 42 条：

- 1 条覆盖检查，确认 34 个路由/方法组合；
- 34 条逐路由请求，断言 HTTP 400 和上述两种 400 响应之一，不再只断言 `<500`；
- 真实存在的资产：归档请求带非法 UTF-8 返回 400，状态仍为 `active`、`updated_at` 不变，随后正常归档返回 200；
- 真实存在且已关联任务的资产：解除关联带非法 UTF-8 返回 400，关联不变，随后正常解除返回 200；
- 真实存在的选题：归档带非法 UTF-8 返回 400，状态和 `updated_at` 不变，随后正常归档返回 200；
- 真实存在的任务和模板：任务归档、模板发布和归档带非法 UTF-8 返回 400，状态不变；
- 有效提示词路径：正常读取 200；非法 UTF-8（含单字节 `\xff`）返回 400 而不是 200；合法 JSON 携带 `prompt_root` 仍 422；
- 合法 JSON 和 `workspace_id` 检查行为不变；畸形 JSON 行为不变。

### 9.4 本轮测试结果

| 命令 | 结果 |
| --- | --- |
| OI-51 及相关套件（`test_invalid_utf8_bodies.py`、`test_workflow_step_runs.py`、`test_prompt_http.py`、`test_prompt_files.py`、`test_b2_scope.py`、`test_projects.py`、`test_video_tasks.py`、`test_assets.py`、`test_content_ideas.py`、`test_workflow_definitions.py`） | **268 passed** |
| 后端全量（排除两个已知迁移测试文件） | **384 passed** |
| `npx vitest run` | **3 文件，54 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` / `tsconfig.node.json` | 均退出码 0 |
| `git diff --check` | 通过 |
| `workflow_locks.py` SHA-256 | 未变 |

两个迁移测试文件的 4 个已知失败未运行、未修复。

### 9.5 对审查 P3 的处理

- P3-01：第 1.1 节和第 4 节所说“35 条”实际是 34 条路由请求加 1 条覆盖检查。本轮测试已重写，计数见 9.3。
- P3-02：恢复提交失败用例仍未显式断言实例状态。本轮范围限定为 OI-51，未改 OI-53 测试；第 3 节中“前两个还断言失败后实例和 attempt 仍为 `running`”只对取消用例成立。

### 9.6 状态

`docs/architecture/6D-3_OPEN_ITEMS.md` 中 OI-51 恢复为未解决，等待独立复审；OI-52、OI-53 保持已解决。未关闭计数为 P1 1、P2 22、P3 7。

### 9.7 审查 ZIP

```bash
zip -X ai-media-studio-OI-51-53-R2-review.zip \
  apps/api/app/api/v1/artifact_versions.py \
  apps/api/app/api/v1/assets.py \
  apps/api/app/api/v1/content_ideas.py \
  apps/api/app/api/v1/executions.py \
  apps/api/app/api/v1/projects.py \
  apps/api/app/api/v1/prompt_files.py \
  apps/api/app/api/v1/tasks.py \
  apps/api/app/api/v1/workflow_definitions.py \
  apps/api/app/api/v1/workflow_instances.py \
  apps/api/app/api/v1/workflow_step_runs.py \
  apps/api/tests/test_invalid_utf8_bodies.py \
  apps/api/tests/test_workflow_step_runs.py \
  apps/web/src/views/WorkflowConsoleView.vue \
  apps/web/src/workflowConsole.test.ts \
  docs/architecture/6D-3_OPEN_ITEMS.md \
  docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md \
  docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md
```

ZIP 的 SHA-256 写在交付说明中。整改完成，等待独立复审。

## 10. 正式验收

**结论：OI-51、OI-52、OI-53 正式验收通过并关闭（2026-12-21）。未发现 P0、P1 或 P2。**

| 事项 | 第一轮审查 `OI-51-53_INDEPENDENT_REVIEW.md` | 第二轮审查 `OI-51-53_INDEPENDENT_REVIEW_R2.md` | 结论 |
| --- | --- | --- | --- |
| OI-51 | 不通过（P2-01：捕获后继续执行业务） | 通过。34 个路由/方法组合非法 UTF-8 均返回 400 并在业务前终止 | 正式关闭 |
| OI-52 | 通过 | 回归复核通过 | 正式关闭 |
| OI-53 | 通过（P3-02 测试证据缺口） | 回归复核通过 | 正式关闭 |

第二轮审查核对的审查包为 `ai-media-studio-OI-51-53-R2-review.zip`，SHA-256 `4a76abd8081713154b8ac86dbc740759242ddfff76e6fa8116cc8ae2b53b42ed`。归档时只修改了本报告、`docs/architecture/6D-3_OPEN_ITEMS.md` 和 `docs/DEVELOPMENT_PLAN.md`，业务代码和测试未再改动。

保留的非阻断事项：

- P3-02：恢复提交失败用例未显式断言实例状态，登记为 OI-54。
- 第二轮审查 P3-R2-01：两种 400 错误体格式不同，登记为 OI-55。
- 第二轮审查 P3-R2-02：项目归档缺少真实项目副作用用例，登记为 OI-56。
- OI-05 自动部分、OI-19、OI-43 等历史事项状态不变。
