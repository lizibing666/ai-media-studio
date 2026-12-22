# P-01 实施报告：真实脚本生成最小闭环

日期：2026-12-22。本轮不提交、不推送、不切分支。

## 1. 项目现状盘点

基线复核：

- 路径：`/Users/mali/Desktop/ai-media-studio`
- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`（Implement OI-05 workflow execution leases，2026-12-22 10:04:19 CST）
- 工作区在本轮开始时已有未提交的 UI-01/UI-02 修改。本轮没有还原、清理或覆盖这些修改。

运行中的本地服务：API `127.0.0.1:8000`，Web `127.0.0.1:5173`，PostgreSQL 与 n8n 容器健康。`docs/PROJECT_OVERVIEW.md` 和部分早期计划落后于代码，盘点以仓库代码、接口和本机探测为准。

已有能力集中在管理工作台：项目、选题、工作流模板/实例/节点执行、成果版本、人工审核、素材元数据、视频任务 API。没有模型 SDK 调用，没有 FFmpeg 成片，没有 n8n 流程定义，没有发布任务。

## 2. 各生产环节完成状态

| 环节 | 判定 | 证据 |
| --- | --- | --- |
| 1. 选题管理 | 已真实实现并可运行 | `content_ideas` 表与 CRUD/归档 API。`IdeasView.vue` 可创建、保存、编辑、按状态筛选、点选。关键词只过滤当前页。 |
| 2. 脚本生产 | 保存、修改版本、审核已实现；本轮前没有真实 AI 生成 | 成果类型含 `script`。可手工创建版本。工作流节点成功写入的是人工填写正文。`prompts/` 原先只有 `.gitkeep`。无适配层。 |
| 3. 素材生产 | 只有 API 或数据结构 | 登记/列表/归档元数据。服务注释写明不读、不建、不删文件。无上传。无生成。 |
| 4. 视频合成 | 只有 API 或数据结构 | `video_tasks` / `task_executions` API 存在。前端无任务页。无 FFmpeg 调用。工作流成功不是成片。 |
| 5. 人工审核 | 脚本/文稿成果可审核；素材和成片不能按成片审核 | 成果 `draft → submitted → accepted/rejected`。审核中心只处理 `submitted` 成果。 |
| 6. 发布 | 完全未实现 | 无发布表、接口或页面。 |
| 7. 工作流 | 应用内人工工作流可运行；n8n 未接入 | 定义、实例、节点、重试、取消、恢复、租约已实现。`workflows/n8n/` 为空目录占位。无 n8n 回调。 |
| 8. 资产管理 | 元数据可持久化、关联项目、追踪版本和状态 | 文件本身不由系统写入 `storage/`。成果正文存在数据库。 |

未把 `mockStudio`、工作台模拟口径或工作流 `succeeded` 计为视频生产能力。工作台「视频生产数量」仍显示未接入。

## 3. 本轮为什么选择该批次

链路最靠前且依赖已具备的缺口是脚本生成。选题管理和脚本落库/审核已经可运行。素材、成片、发布都排在脚本之后，且缺少文件入库和 FFmpeg。本批只做脚本生成、草稿保存和查看，不开启后续大批次。

## 4. 具体修改文件

新增：

- `apps/api/app/services/ai_adapter.py`
- `apps/api/app/services/script_generation.py`
- `apps/api/app/schemas/script_generation.py`
- `apps/api/app/api/v1/ai.py`
- `apps/api/tests/test_ai_adapter.py`
- `apps/api/tests/test_script_generation.py`
- `apps/web/src/ideasScript.test.ts`
- `prompts/writer/script.md`
- `docs/architecture/P-01_SCRIPT_GENERATION_PLAN.md`
- `docs/architecture/P-01_SCRIPT_GENERATION_IMPLEMENTATION_REPORT.md`
- `docs/architecture/PRODUCTION_LOOP_LEDGER.md`

修改：

- `apps/api/app/core/config.py`
- `apps/api/app/api/v1/router.py`
- `apps/api/app/api/v1/content_ideas.py`
- `apps/api/tests/test_invalid_utf8_bodies.py`
- `apps/web/src/api/resources.ts`（在既有 UI-02 未提交改动之上追加生成接口）
- `apps/web/src/views/IdeasView.vue`
- `docs/TECHNICAL_ARCHITECTURE.md`
- `docs/DEVELOPMENT_PLAN.md`
- `docs/PROJECT_OVERVIEW.md`

未改：OI-05 租约/心跳/回收器、`workflow_step_runs` 执行实现、VideoTask 状态机、审核接口语义、UI-01/UI-02 已改页面中除 `resources.ts` 以外的文件。未删除任何已有文件。

## 5. 实际完成的功能

- OpenAI 兼容适配层，读取既有 `AI_*` 环境变量。
- 占位配置视为未配置。
- `GET /api/v1/ai/status` 不返回密钥和基址。
- `POST /api/v1/content-ideas/{idea_id}/scripts/generate` 调用适配层，把返回正文存成脚本草稿。
- 选题中心可发起生成，并链到内容成果页。
- 生成结果保持 `draft`，不写审核记录，不自动通过。
- 未配置或供应商失败时不写成果。

## 6. 测试命令和真实测试结果

后端：

```text
cd apps/api && .venv/bin/python -m pytest tests/test_ai_adapter.py tests/test_script_generation.py tests/test_invalid_utf8_bodies.py tests/test_content_ideas.py tests/test_artifact_reviews.py tests/test_b2_scope.py -q --tb=short
```

结果：`75 passed, 1 warning in 6.70s`

扩大回归：

```text
cd apps/api && .venv/bin/python -m pytest tests/test_ai_adapter.py tests/test_script_generation.py tests/test_invalid_utf8_bodies.py tests/test_content_ideas.py tests/test_artifact_reviews.py tests/test_b2_scope.py tests/test_prompt_http.py tests/test_ui02_review_queue.py tests/test_workflow_leases.py tests/test_health.py -q --tb=line
```

结果：`111 passed, 1 warning in 8.67s`

前端：

```text
cd apps/web && npm test && npm run build
```

结果：Vitest `10 files, 97 tests passed`。`vue-tsc -b && vite build` 成功。

本机探测：

- `GET /api/v1/health` → `{"status":"ok","service":"ai-media-studio-api"}`
- `GET /api/v1/ai/status` → `{"configured":false,"provider":"","model":""}`
- `GET /api/v1/prompt-files/prompts/writer/script.md` → 200
- `GET /api/v1/projects` → `total=0`
- 无头 Chrome 打开 `http://127.0.0.1:5173/ideas`：选题中心可打开，显示「还没有项目」，无模拟数据。因没有项目，页面上不会出现「生成脚本」表单。

未验证：

- 真实国内云端模型的一次成功生成。本机密钥仍是占位符。
- 有项目、有选题时的浏览器点击生成。未向工作室库写入项目或选题。
- 素材生成、FFmpeg 成片、n8n、发布。

隔离测试里的本地 HTTP 桩只证明适配层按协议取回正文并落库，不能代替真实云端验收。

## 7. 数据库及外部服务影响

- 无 Alembic 迁移。代码 head 仍是 `b7e4c1a90d25`。
- 测试使用一次性 `wf6d3b_` 库，不连工作室 `5432`。
- 本轮没有对工作室库执行写入或迁移。
- 没有调用真实模型供应商，没有产生模型费用。
- 没有改 `.env`。
- n8n 容器保持原状，未导入流程。

## 8. 尚未完成的事项

- 真实云端脚本生成验收。
- 工作流节点自动调用适配层。当前生成入口在选题中心，不经过 n8n。
- `ai_invocations` 审计表。
- 素材文件入库、生成和与脚本关联。
- FFmpeg 成片。
- 成片审核。
- 发布任务。
- n8n 流程定义、回调、失败恢复。

## 9. 下一批次建议

P-02：产品负责人在本机 `.env` 填入真实国内云端配置后，用一条真实选题做一次生成、查看、提交和人工审核。通过后再考虑素材文件入库。在凭据到位前，不要把 P-01 标成真实云端生成已完成。

## 11. DeepSeek 思考模式配置

2026-12-22 验收准备补充：适配层仍使用标准库 HTTP，不引入 SDK。`AI_PROVIDER=deepseek` 时默认发送 `thinking.type=disabled`。其他 provider 不发送该参数。配置说明见 `.env.example` 和 `docs/architecture/P-01_REAL_PROVIDER_READINESS.md`。本补充未调用真实模型，未改真实 `.env`。

## 10. 当前分支、HEAD、Git 工作区状态

- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 本轮没有 commit、push 或切换分支。
- 工作区仍保留本轮开始前未提交的 UI-01/UI-02 修改。
- 本轮新增未跟踪文件包括适配层、脚本生成服务与测试、`prompts/writer/`、本报告、计划稿和台账。
- 本轮修改的已跟踪文件包括 `content_ideas.py`、`router.py`、`config.py`、`resources.ts`、`IdeasView.vue`、非法 UTF-8 测试，以及架构/计划/概述文档。

## 12. 真实云端生成验收

2026-12-22 已完成一次真实 DeepSeek 生成验收，详见 `docs/architecture/P-01_REAL_GENERATION_ACCEPTANCE.md`。

- 后端按项目既有 uvicorn 方式重启，健康检查通过。
- `GET /api/v1/ai/status` 为 `configured: true`，模型 `deepseek-flash`。
- 只调用一次 `POST /api/v1/content-ideas/{id}/scripts/generate`，HTTP 201，耗时 2.183 秒。
- 成果 `7bf33bac-6086-4ef5-a814-f95b6b85ba04` 正文落库，生成时状态 `draft`。
- 随后提交为 `submitted`。审核中心可见该稿。未代做通过或退回。
- 响应未提供供应商用量。临时项目、选题和成果未删除。
- 本补充未提交、未推送、未切分支、未做迁移。
