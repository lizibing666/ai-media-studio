# 6D-3B-B2-2 实施报告

工作流节点执行核心与前端执行控制台。本批次在已有选题、模板和实例服务上增加人工领取、开始、成功、失败和显式重试，并用真实页面调用这些接口。

未进入 B2-3。未宣布 6D-3B 全阶段通过。未提交 Git。未新增业务表，未新增 Alembic 迁移，未修改 `workflow_locks.py`，未修改 VideoTask 状态机，未处理 B2-1 按 slug 并发分配版本的 P2。

## 实际实现

写入都进入已验收的 `workflow_write`。领取按 `workflow_steps.position` 找到第一个最新尝试不是 `succeeded` 的节点。前序未成功时不能领取后面的节点，失败也不能越过。同一节点同时只有一个 `pending` 或 `running` 尝试。相同 `idempotency_key` 返回原行，不同键返回 409。新行写入 `attempt_number` 和客户端幂等键。

成功和失败只接受已经 `start`、状态为 `running` 且带 `started_at` 的尝试。终态行不能再改。失败不会自动跳到下一节点。实例汇总只看每个节点的最新尝试：仍有活动尝试则保持 `running`；没有活动尝试且最新尝试里有失败，则 `running` 到 `failed`；每一步最新尝试都成功，则 `running` 到 `succeeded`。`succeeded` 和 `cancelled` 实例不能再领取。失败实例只有显式重试会在同一事务里回到 `running` 并插入新的 `pending` 尝试。这不是自动重试调度。

节点成功若带成果，只调用 `create_artifact_version`。版本号和父版本在选题锁内分配。步骤服务不构造 `ArtifactVersion`。

已归档项目和已归档选题拒绝领取、开始、成功、失败和重试。`workspace_id` 只来自服务端本地工作区。查询参数和请求体里的 `workspace_id` 都返回 422。

本批次明确不做：超时恢复、取消传播、自动重试调度、Agent 自动执行、模型调用、自动发布、VideoTask 改造。

前端沿用 Vue 3、Vue Router 和现有请求封装。`/workflows` 是实例中心，`/workflows/:instanceId` 是执行控制台。列表和详情都读真实接口。当前节点可以领取、开始，再提交成功结果或失败原因。已成功节点没有操作。未到当前节点没有操作。失败节点只能手动重新领取，不能跳过。操作期间按钮禁用。409 会提示并重新读取服务器状态。刷新页面后的状态来自新的执行详情请求。

## 前后端文件

本批次新增：

- `apps/api/app/services/workflow_step_runs.py`
- `apps/api/app/services/artifact_versions.py`
- `apps/api/app/schemas/workflow_step_run.py`
- `apps/api/app/schemas/artifact_version.py`
- `apps/api/app/api/v1/workflow_step_runs.py`
- `apps/api/tests/test_workflow_step_runs.py`
- `apps/web/src/api/workflows.ts`
- `apps/web/src/views/WorkflowListView.vue`
- `apps/web/src/views/WorkflowConsoleView.vue`
- `apps/web/src/workflowConsole.test.ts`

本批次修改：

- `apps/api/app/api/v1/router.py`：注册步骤执行路由。该文件相对 HEAD 的差异里还含有尚未提交的 B2-1 三个路由注册。
- `apps/api/app/api/v1/workflow_instances.py`：增加工作区实例列表。该文件本身是 B2-1 新增、尚未提交。
- `apps/web/src/api/client.ts`
- `apps/web/src/router/index.ts`
- `apps/web/src/components/StudioFrame.vue`
- `apps/web/src/style.css`

未改 `apps/api/app/services/workflow_locks.py`、Alembic 版本、VideoTask 模型和 `video_tasks.py`。`apps/api/app/main.py` 的 CORS 差异属于此前 B2-1，本批次没有再改。

## API

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/v1/workflow-instances` | 当前工作区实例列表 |
| GET | `/api/v1/workflow-instances/{id}/execution` | 节点、最新状态、历史尝试、当前节点、进度 |
| POST | `/api/v1/workflow-instances/{id}/step-runs` | 领取当前节点，创建 `pending` 尝试 |
| POST | `/api/v1/workflow-step-runs/{id}/start` | `pending` 到 `running` |
| POST | `/api/v1/workflow-step-runs/{id}/succeed` | 成功，可选写入成果 |
| POST | `/api/v1/workflow-step-runs/{id}/fail` | 失败并记录原因 |
| POST | `/api/v1/workflow-step-runs/{id}/retry` | 对当前失败节点插入下一次人工尝试 |

404 表示实例、节点或尝试不存在。422 表示状态不合法、前序未完成、归档或客户端传入 `workspace_id`。409 表示活动尝试冲突、幂等键冲突或锁等待超时。

## 数据流、事务和锁

一次写请求使用 `get_db` 的一个会话。服务只 `flush`，成功后由 `get_db` 提交，异常时回滚。

节点写的锁顺序：

1. 读出实例的项目、选题和模板 id，此时不加锁。
2. `lock_project`
3. `lock_content_idea`
4. `lock_workflow_definition`
5. `lock_instance_chain` 重锁同一项目和同一选题，再锁实例
6. 按 id 升序 `lock_step_runs`

成果创建再次进入同一个 `workflow_write`，重锁已经持有的项目和选题，不锁新的更早资源。内层任何异常都会回滚整个根事务，已经写出的节点终态一并撤销。校验和不匹配发生在内层写入之前，仍由外层 `workflow_write` 回滚。

领取把仍是 `draft` 的实例改为 `running` 并写 `started_at`。成功或失败在同一事务末尾做实例汇总。显式重试不修改旧行；实例若是 `failed`，同一事务改回 `running` 并清空 `finished_at`。

列表和执行详情是只读查询，不加工作流锁。

## 测试

新增测试使用 `tests/conftest.py` 的 `workflow_pg`。镜像 `postgres:16.16-alpine3.25`，容器无数据卷，只绑定 `127.0.0.1` 的高位端口，库名 `wf6d3b_` 加 16 位十六进制，用户 `wf_b21`，`trust` 认证。用 `Base.metadata.create_all` 建表，不执行 Alembic。连接串会和配置里的工作室库地址比较，相同则拒绝。容器在夹具结束时删除。

命令与结果：

```text
cd apps/api
./.venv/bin/python -m pytest tests/test_workflow_step_runs.py -q
12 passed

./.venv/bin/python -m pytest tests -q \
  --ignore=tests/test_content_workflow_schema.py \
  --ignore=tests/test_asset_status_migration.py
234 passed
```

后一条包含本批次 12 个测试、B2-1、锁、项目、任务、执行记录和素材等相关测试。两条会在工作室库上执行 Alembic 的既有测试被排除，没有运行。

12 个新测试覆盖：领取第一个节点并记录尝试号和幂等键；前序未完成不能领取后续节点；前序失败不能越过；重复领取只保留一个活动尝试；两个独立会话并发领取只有一方成功；旧幂等键不能复用，重试得到下一次尝试；成功、失败、旧尝试不能覆盖新尝试、实例汇总和成果版本链；归档项目和归档选题拒绝写入；工作区隔离；校验和失败时步骤更新回滚且不产生成果；步骤服务源码不构造 `ArtifactVersion`；API 列表、执行详情、409、422 和 `workspace_id` 拒绝。

前端：

```text
cd apps/web
npm test
2 files, 8 tests passed

npm run build
vue-tsc -b && vite build 通过
```

浏览器联调用独立容器 `wf6d3b-b22-ui-56462`、库 `wf6d3b_bf2d771a37eb4752`、端口 `56462`，API 只指向这个库。页面 `http://127.0.0.1:5173/workflows` 列出真实实例「浏览器选题 / 浏览器项目 / 浏览器模板 v1」。进入控制台后领取、开始并成功提交「第一稿」，第二个节点随后领取、开始并失败，原因是「缺少素材」。已成功节点不再提供操作。刷新后仍显示成功结果和失败原因。不存在的实例显示 `Workflow instance not found.`。首页仍标明模拟数据。验证结束后已停止 API、Vite，并删除该容器。

409 的两个真实数据库会话由 pytest 覆盖；页面提示由 Vitest 覆盖。浏览器没有同时开两个标签去抢同一节点。

## Cursor Review

只读审查结论：通过，没有 P0 或 P1。审查确认锁顺序、线性领取、终态不可覆盖、同事务成果写入和回滚，并确认 `workflow_locks.py`、Alembic 和 VideoTask 未被本批次修改。

审查提出一个 P2：实例列表只取第一页 100 条，界面若用当前页长度当总数会少计。已改为显示接口返回的 `total`；超过 100 条时页面说明只显示前 100 条。超过 100 条后的翻页仍未做。

## 遗留

- 超时恢复、取消传播、自动重试调度、Agent 执行、模型调用、自动发布和 VideoTask 改造留在后续批次。
- 实例列表没有翻页，单页上限 100。
- B2-1 同一 slug 并发分配版本仍只靠唯一约束，本批次没有改。
- 失败原因和部分 API 错误文案仍是服务端英文或原文，409 领取冲突有中文提示。

## Git 工作区

HEAD 为 `f5c0b74`。本批次没有 commit、reset、clean、stash 或 checkout。

打包前 `git status --short` 仍包含此前未提交的 6D-3A、B1、B2-1 文件，以及本批次文件。`workflow_locks.py` 相对 HEAD 没有本批次差异。写入本报告和审查包之后，二者作为未跟踪文件出现；`docs/architecture/` 原本已是未跟踪目录。

```text
 M apps/api/app/api/v1/router.py
 M apps/api/app/main.py
 M apps/api/app/models/__init__.py
 M apps/api/app/models/asset.py
 M apps/api/tests/test_models.py
 M apps/web/src/api/client.ts
 M apps/web/src/components/StudioFrame.vue
 M apps/web/src/router/index.ts
 M apps/web/src/style.css
?? ai-media-studio-6D-3A-review.zip
?? ai-media-studio-6D-3B-B1-R1-P2-1-review.zip
?? ai-media-studio-6D-3B-B1-R1-review.zip
?? ai-media-studio-6D-3B-B1-review.zip
?? ai-media-studio-6D-3B-B2-1-review.zip
?? apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py
?? apps/api/app/api/v1/content_ideas.py
?? apps/api/app/api/v1/workflow_definitions.py
?? apps/api/app/api/v1/workflow_instances.py
?? apps/api/app/api/v1/workflow_step_runs.py
?? apps/api/app/models/artifact_version.py
?? apps/api/app/models/content_checks.py
?? apps/api/app/models/content_idea.py
?? apps/api/app/models/review_record.py
?? apps/api/app/models/workflow_definition.py
?? apps/api/app/models/workflow_instance.py
?? apps/api/app/models/workflow_step.py
?? apps/api/app/models/workflow_step_run.py
?? apps/api/app/schemas/artifact_version.py
?? apps/api/app/schemas/content_idea.py
?? apps/api/app/schemas/workflow_definition.py
?? apps/api/app/schemas/workflow_instance.py
?? apps/api/app/schemas/workflow_step_run.py
?? apps/api/app/services/artifact_versions.py
?? apps/api/app/services/content_ideas.py
?? apps/api/app/services/prompt_files.py
?? apps/api/app/services/workflow_definitions.py
?? apps/api/app/services/workflow_instances.py
?? apps/api/app/services/workflow_locks.py
?? apps/api/app/services/workflow_step_runs.py
?? apps/api/tests/__init__.py
?? apps/api/tests/conftest.py
?? apps/api/tests/test_b2_scope.py
?? apps/api/tests/test_content_ideas.py
?? apps/api/tests/test_content_workflow_schema.py
?? apps/api/tests/test_prompt_files.py
?? apps/api/tests/test_workflow_definitions.py
?? apps/api/tests/test_workflow_instances.py
?? apps/api/tests/test_workflow_locks.py
?? apps/api/tests/test_workflow_locks_postgres.py
?? apps/api/tests/test_workflow_step_runs.py
?? apps/api/tests/workflow_factory.py
?? apps/web/src/api/workflows.ts
?? apps/web/src/views/WorkflowConsoleView.vue
?? apps/web/src/views/WorkflowListView.vue
?? apps/web/src/workflowConsole.test.ts
?? docs/architecture/
```
