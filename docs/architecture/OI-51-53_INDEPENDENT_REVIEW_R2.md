# OI-51 P2 整改第二轮独立审查报告

审查日期：2026-12-21。审查角色：独立代码审查。

正式基线：`3ba99df3fc01f3557fc1e8097cd95ab503cca1bc`（`main`，已含正式验收的 6D-4B）。

审查包：`ai-media-studio-OI-51-53-R2-review.zip`。

审查限制：未修改业务代码、测试或既有文档；未执行 Git add/commit/push；未修改数据库，未运行 Alembic，未连接或启动数据库夹具；未删除、移动或提交审查 ZIP；未关闭其他历史事项。遵守“不修改数据库”限制，需要真实 PostgreSQL 的集成测试没有独立重跑，本次逐段审读其断言和实现，并执行了不涉及数据库的 HTTP、依赖、前端和范围测试。仅新增本报告。

## 1. 总体结论

**总体结论：通过。OI-51 通过，上一轮 P2-01 已彻底解决；OI-52、OI-53 保持通过。**

- 34 个实际 v1 写路由和提示词读取组合在非法 UTF-8 下全部返回 HTTP 400。
- 无论手工解析还是 Pydantic 解析，非法 UTF-8 都在业务服务和数据库写入之前终止请求。
- 原始失败路由不再吞掉解码异常继续执行；真实资产、关联关系、选题、任务、模板和有效提示词测试覆盖了拒绝后的状态保持与正常请求恢复。
- 恢复接口只有非法编码输入从 422 `json_invalid` 改为 400 `invalid_body_encoding`；合法 JSON、StrictBool、幂等规则、状态机、事务服务和回滚逻辑未改变。
- OI-52、OI-53 的实现和测试未被改写，保持通过。

未发现 P0、P1 或 P2。发现 2 项非阻断 P3 观察项，以及 1 项按范围保留的既有 P3-02。

**正式关闭建议：** 建议正式关闭 OI-51。OI-52、OI-53 保持已关闭。

**下一阶段建议：** 允许进入下一阶段；本轮范围没有剩余阻断问题。

## 2. 审查准入与 17 个成员完整性

### 2.1 准入检查

- 当前 HEAD：`3ba99df3fc01f3557fc1e8097cd95ab503cca1bc`，与正式基线一致。
- 工作区未提交范围：14 个修改文件、3 个未跟踪文件，共 17 个，全部属于本轮审查包，没有混入其他批次。
- ZIP 实际 SHA-256：`4a76abd8081713154b8ac86dbc740759242ddfff76e6fa8116cc8ae2b53b42ed`。
- 预期 SHA-256：`4a76abd8081713154b8ac86dbc740759242ddfff76e6fa8116cc8ae2b53b42ed`，一致。
- `unzip -t ai-media-studio-OI-51-53-R2-review.zip`：`No errors detected in compressed data`。
- 17 个成员全部为普通文件；无重复名称、绝对路径、`..` 路径穿越或反斜杠路径。
- `workflow_locks.py` SHA-256：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，未变化。
- `apps/api/app/services/workflow_step_runs.py`、模型目录、Alembic 迁移目录均无 diff；工作流状态机、人工恢复服务合同和数据库事务边界未修改。
- `apps/api/app/schemas/workflow_step_run.py` 摘要仍为 `ad8c35877d5982d9e94df455474ddb61e357570ca863b42eeea7c1ee37da0b33`，StrictBool 定义未变。

### 2.2 17 个成员与工作区逐字节核对

| ZIP 成员 | 字节数 | SHA-256 | 与工作区一致 |
| --- | ---: | --- | --- |
| `apps/api/app/api/v1/artifact_versions.py` | 8008 | `741c8386c406eaa0367129abd6181e17cf62534dd705fac908424ebae72b39ae` | 是 |
| `apps/api/app/api/v1/assets.py` | 11703 | `08a04f47d8b082714ac070404b25a3b86f83ad0b2bfdcf3bc195530ba93204b2` | 是 |
| `apps/api/app/api/v1/content_ideas.py` | 7588 | `a6dc3406e48264ea168620320d566409d296f7f1e44090051cf7e62965552e58` | 是 |
| `apps/api/app/api/v1/executions.py` | 8324 | `88379b69f213f253686124be71bcc29b862024fcff633be25904257f3adfcad2` | 是 |
| `apps/api/app/api/v1/projects.py` | 4868 | `82dbb7ccfc86ce9ebb0d66d804d7aa9765783e4dddad1a581157539bf013971d` | 是 |
| `apps/api/app/api/v1/prompt_files.py` | 4243 | `ed16049a1bbe3fa66071147cb69e04ee67a2a65bc895120830d4d986921b136e` | 是 |
| `apps/api/app/api/v1/tasks.py` | 6212 | `620c95918c95fd4bbc88d92625138ff8a8463ef26830c580385b8ff0ce5da62f` | 是 |
| `apps/api/app/api/v1/workflow_definitions.py` | 12303 | `e771d53b642063d441c2fc27e905a46aa5f6d94ca808b65c59ea207d4c008f25` | 是 |
| `apps/api/app/api/v1/workflow_instances.py` | 9535 | `faf7e2be11e1ebb59673bf3b74073bf6d976f20a2a1dec09a31a4000af2fb354` | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 15315 | `97ebdebecee740f60dee17fd1604de75446062b0d1d23d55589ca5443ad5580b` | 是 |
| `apps/api/tests/test_invalid_utf8_bodies.py` | 11535 | `cf023bdcb08b5293cf80e4e524d612c7f179c5304353ac1af51165750eb92a74` | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 125029 | `a36e248e2c49b1454d375f874843260010cb5e0a829f35fd9692e75502d74b24` | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 18940 | `03d807e17e227df54a64129fd8b6074e2d7bdf236e80e4dc82b936e1edd4b531` | 是 |
| `apps/web/src/workflowConsole.test.ts` | 27196 | `1da55389a1d915ceb1738915d202916d75ae858ef9565be40543d0c3e690f506` | 是 |
| `docs/architecture/6D-3_OPEN_ITEMS.md` | 20383 | `e5069a74fc6b99daac52247bdad16a63958979bd6fe7feb1721d68c15ba983ef` | 是 |
| `docs/architecture/OI-51-53_IMPLEMENTATION_REPORT.md` | 11072 | `e5e4c87b81cd692b10c6fb3cb02d4cd42f576141593349a09c4ab1ae4713f05c` | 是 |
| `docs/architecture/OI-51-53_INDEPENDENT_REVIEW.md` | 18713 | `76dba4eba72e4ca0f0973a75cca21d1c7282eeafa0fc98d4814719653469dc3a` | 是 |

## 3. 上一轮 P2-01 复核

### 3.1 结论：已彻底解决

上一轮的根因是捕获 `UnicodeDecodeError` 后 `return`，无请求体路由继续进入业务，真实资产、选题和有效提示词仍可被处理。本轮改为在解码失败时立即抛出：

```json
{
  "detail": {
    "code": "invalid_body_encoding",
    "message": "Request body is not valid UTF-8."
  }
}
```

HTTP 状态为 400。错误在依赖或请求体解析阶段抛出，后续服务调用、查询、提交和响应业务结果均不会发生。

### 3.2 关键路由复核

| 路由 | 实现 | 独立判断 |
| --- | --- | --- |
| `POST /assets/{id}/archive` | `assets.py:195-207` 的请求体依赖对 `UnicodeDecodeError` 抛出 400 | 非法 UTF-8 在归档服务前终止；真实资产测试断言状态和 `updated_at` 不变，随后正常归档 200 |
| `DELETE /assets/{id}/task` | 同一请求体依赖 | 非法 UTF-8 在解除关联前终止；真实已关联资产测试断言 `video_task_id` 保持，随后正常解除 200 |
| `POST /content-ideas/{id}/archive` | `content_ideas.py:115-127` 抛出 400 | 非法 UTF-8 在选题归档服务前终止；真实选题测试断言状态、`updated_at` 不变，随后正常归档 200 |
| `GET /prompt-files/{key}` | `prompt_files.py:76-84` 捕获后抛出 400 | 有效提示词路径的非法 UTF-8 返回 400，不再返回 200；合法 `prompt_root` 请求体仍为 422，畸形 JSON 行为保持，正常读取仍为 200 |
| `POST /tasks/{id}/archive` | `tasks.py:199-212` 新增请求体依赖，非法编码抛出 400 | 在任务归档服务前终止；真实任务测试断言状态未变 |
| `POST /projects/{id}/archive` | `projects.py:37-51,149-159` 新增请求体依赖，非法编码抛出 400 | 在项目归档服务前终止；34 路由请求确认返回 400 而非 404，无数据库访问探针确认未进入服务 |

独立无数据库探针将这些路由的 `get_db` 设为不可用，并把业务服务路径置于不可执行状态；非法 UTF-8 仍全部得到 400，没有任何请求落入 404 或 500，证明错误发生在业务读写之前。

### 3.3 真实资源副作用测试有效性

`apps/api/tests/test_invalid_utf8_bodies.py` 使用真实 `workflow_client`（真实 FastAPI 路由）和临时数据库夹具，新增以下副作用断言：

- 资产归档：非法 UTF-8 后状态仍 `active`、`updated_at` 不变，正常归档随后成功。
- 资产解除任务：非法 UTF-8 后 `video_task_id` 仍指向原任务，正常解除随后成功。
- 选题归档：非法 UTF-8 后状态与 `updated_at` 不变，正常归档随后成功。
- 任务归档：真实任务在非法 UTF-8 后状态不变。
- 工作流模板发布/归档：真实草稿模板在非法 UTF-8 后状态不变。
- 有效提示词：先正常读取 200；两种非法 UTF-8 均 400；合法 `prompt_root` 仍 422；畸形 JSON 仍按原行为读取。
- JSON 与 workspace 校验：合法 JSON 携带 `workspace_id` 仍 422，正常合法 JSON 更新仍成功。

这些断言检查的是实际 HTTP 请求、真实资源状态和后续正常请求，不是仅检查函数是否被调用。

## 4. 34 个路由/方法组合覆盖审查

独立读取合并后的 FastAPI OpenAPI 与路由表，得到：

- 33 个 v1 `POST/PATCH/PUT/DELETE` 写操作；
- 1 个提示词读取操作 `GET /api/v1/prompt-files/{prompt_key:path}`；
- 合计 **34 个路由/方法组合**，与 `TARGETS` 的 34 项一一匹配。

分类结果：

- **25 个带 Pydantic 请求体模型的路由**：FastAPI 在进入依赖和路由函数前解析请求体；非法 UTF-8 返回 HTTP 400，正文为 `There was an error parsing the body`。
- **8 个无请求体模型但使用手工请求体检查的路由**：
  - `POST /assets/{id}/archive`
  - `DELETE /assets/{id}/task`
  - `POST /content-ideas/{id}/archive`
  - `POST /projects/{id}/archive`
  - `POST /tasks/{id}/archive`
  - `POST /workflow-step-runs/{id}/start`
  - `POST /workflow-step-runs/{id}/recover`
  - `POST /workflow-instances/{id}/cancel`
  - （其中 `recover` 和 `cancel`/`start` 沿用已有手工请求体依赖，后两者在本次统一为 400。）
- **1 个手工解析的提示词 GET 路由**：`GET /api/v1/prompt-files/{prompt_key:path}`。

注：上列 8 个无请求体手工路由加 1 个手工解析的提示词 GET，共 9 个手工/提示词路由；与 25 个 Pydantic 路由相加为 34，覆盖完备。

独立逐条发送非法 UTF-8：

- 34/34 返回 HTTP 400；
- 无路由返回 404、405、422 或 500；
- 无业务服务和数据库会话被调用；
- 手工路由正文统一为 `invalid_body_encoding`，Pydantic 路由保持 FastAPI 既有错误文本。

### 4.1 错误文本差异是否可接受

可以接受。两种解析阶段的职责不同：

- 手工解析由应用依赖在业务前显式返回结构化 `invalid_body_encoding`；
- Pydantic 解析由 FastAPI 统一请求体解析器在业务前返回 400 `There was an error parsing the body`。

两者的共同合同是：HTTP 400、请求在业务和数据库前终止、合法 JSON 校验不受影响。该差异未影响 OI-51 关闭。若未来要求所有 400 都使用同一机器可读错误体，可另开 API 一致性事项；本轮不构成 P2。

### 4.2 合法 JSON、非法 JSON、非法 UTF-8

- 合法 JSON：Pydantic 路由正常进入模型校验和业务；手工路由检测 `workspace_id` 后放行；提示词路由拒绝 `prompt_root` 等禁用字段。
- 非法 JSON：带 Pydantic 请求体的路由仍由 FastAPI 返回 422；无请求体模型的手工路由保持原有“视为无可检查请求体”的行为；`/recover` 仍返回 422 `json_invalid`。
- 非法 UTF-8：所有 34 个组合均返回 400 并在业务前终止。

独立探针确认 `workspace_id` 仍返回 422、正常 JSON 仍放行、非法 JSON 行为未被本次改动扩大或改变。

## 5. 恢复接口兼容性

恢复接口的非法 UTF-8 由上一轮 422 `json_invalid` 改为 400 `invalid_body_encoding`，原因是 OI-51 要求统一处理编码错误。逐项复核：

- `recover_payload` 仅增加 `UnicodeDecodeError → 400 invalid_body_encoding` 分支；`JSONDecodeError → 422 json_invalid` 保持。
- 合法 JSON 的非对象输入仍为 422 `model_attributes_type`。
- 缺失、空或超长 `idempotency_key` 仍为标准 422 校验错误。
- 缺失 `confirm_not_running`、`false`、`1`、字符串或 `null` 仍为 422 `recovery_not_confirmed`。
- 额外字段仍为 422 `recovery_message_not_allowed`；`workspace_id` 仍为 422 `workspace_id_not_allowed`。
- StrictBool 模型、请求体字段、幂等规则和状态规则均未修改。
- `recover_step_run`、提交/回滚逻辑和 `workflow_step_runs` 服务层未被修改；事务行为与上一轮验收一致。
- 独立 HTTP 探针复现上述全部输入矩阵，结果与合同一致。

结论：改动仅影响非法编码输入，恢复接口合同未变。

## 6. OI-52、OI-53 回归复核

- OI-52 的 `WorkflowConsoleView.vue` 与 `workflowConsole.test.ts` 摘要与上一轮通过版本一致；取消专用 409 文案、其他节点操作默认文案、重新读取服务器状态均未变。
- OI-53 的 `_map_write` 操作文案参数和三处调用保持；独立探针确认取消、恢复、重试分别为：
  - `The cancel could not be committed.`
  - `The recovery could not be committed.`
  - `The retry could not be committed.`
  三者均为 HTTP 409、`serialization_failure`，未改变错误码。
- 服务层和数据库事务未修改；未发现并发、回滚或状态机回归。

## 7. 测试与回归结果

### 7.1 本次独立执行

遵守“不修改数据库”限制，本次未启动数据库夹具；执行不涉及数据库的测试与 HTTP 探针如下：

| 验证 | 结果 |
| --- | --- |
| `npm test`（`apps/web`） | **3 个文件，54 passed** |
| `npx vue-tsc --noEmit -p tsconfig.app.json` | 退出码 0 |
| `npx vue-tsc --noEmit -p tsconfig.node.json` | 退出码 0 |
| `pytest tests/test_prompt_files.py tests/test_prompt_http.py tests/test_b2_scope.py tests/test_invalid_utf8_bodies.py::test_every_router_is_covered tests/test_invalid_utf8_bodies.py::test_existing_prompt_rejects_invalid_utf8_and_still_reads -q` | **44 passed**，1 条既有 Starlette/httpx 弃用警告 |
| `pytest --collect-only tests/test_invalid_utf8_bodies.py -q` | **42 条测试**：34 条路由请求、1 条覆盖检查、7 条真实资源/行为测试 |
| 无数据库 HTTP 探针 | 34/34 路由非法 UTF-8 返回 400；无业务/数据库调用；恢复输入矩阵正确 |
| 9 个手工依赖独立调用 | 非法 UTF-8 均 400 `invalid_body_encoding`；合法 `workspace_id` 422；非法 JSON 保持忽略；正常 JSON 放行 |
| `_map_write` 独立调用 | 取消/恢复/重试文案准确，HTTP 409 与 `serialization_failure` 不变 |
| `git diff --check` | 通过 |

### 7.2 实施报告记录（未独立重跑数据库部分）

- OI-51 及相关套件 268 passed；
- 后端全量排除两个迁移测试文件 384 passed；
- 前端 54 passed；
- 迁移测试两个已知 4 个失败未运行、未修复。

上述数据库结果未在本次独立重跑，但测试源码中的请求路径、真实资源断言、状态/更新时间/关联关系断言和 `workflow_client` 夹具均已逐项审读。

## 8. 问题分级

### P0

无。

### P1

无。

### P2

无。上一轮 P2-01 已关闭。

### P3

#### P3-R2-01：手工解析与 Pydantic 解析的 400 错误体格式不同

- 位置：9 个手工依赖中的 `_invalid_body_encoding()`；Pydantic 路由由 FastAPI 默认解析。
- 证据：手工路由返回 `{"detail":{"code":"invalid_body_encoding","message":"Request body is not valid UTF-8."}}`；Pydantic 路由返回 `{"detail":"There was an error parsing the body"}`。
- 影响：状态码均为 400 且都在业务前终止，不影响安全或状态一致性；只影响客户端统一错误体解析。
- 建议：若未来需要统一机器可读错误体，另开 API 约定统一处理，不在 OI-51 内扩大范围。

#### P3-R2-02：项目归档未加入真实存在项目的专门副作用测试

- 位置：`apps/api/tests/test_invalid_utf8_bodies.py`；`apps/api/app/api/v1/projects.py:149-159`。
- 证据：资产、关联关系、选题、任务、模板和提示词都有真实资源断言；项目归档由 34 路由矩阵验证为 400（随机 UUID 下返回 400 而非 404），独立无数据库探针也确认未进入服务，但没有单独的“真实项目状态、`updated_at` 不变后正常归档”的用例。
- 影响：无功能缺陷；已有证据已能证明错误发生在业务前，只是缺少与其余重点路由完全同等的副作用回归用例。
- 建议：可在后续测试补充一条真实项目归档断言。

### 遗留事项（不在 OI-51 整改范围）

- **P3-02（既有）**：恢复提交冲突测试仍只断言 attempt 保持 `running`，未显式断言实例状态；本轮未扩大 OI-51 范围修改 OI-53 测试，已在实施报告 9.5 说明。
- OI-05 自动超时/租约/心跳、OI-19、OI-43 等其他历史开放项保持原状，未擅自关闭。

## 9. 最终验收建议

- **OI-51：通过。** 上轮 P2 已彻底解决，非法 UTF-8 在全部 34 个路由/方法组合中返回 400 并早于业务和数据库执行；真实资源测试证明状态、更新时间或关联关系保留，正常请求仍成功。
- **建议正式关闭 OI-51。** 推荐更新开放项清单，将其从 P2 未关闭项移至已解决，并保留真实资源测试作为回归证据。
- **允许进入下一阶段。** 本轮没有剩余 P0/P1/P2；P3 项不构成阻断。
