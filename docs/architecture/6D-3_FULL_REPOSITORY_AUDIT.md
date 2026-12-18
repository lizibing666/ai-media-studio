# 6D-3 全仓库只读审计

审计时间：2026-12-18。范围是工作区 `/Users/mali/Desktop/ai-media-studio` 相对 Git HEAD 的全部未提交变更，以及为判断冗余而阅读的已跟踪文件。本次没有修改源代码、测试、配置或已有报告，没有提交，没有迁移，没有连接数据库。

事实、判断和未验证项在各节分开写。

## 1. 审计范围与限制

已做：只读 Git 状态、`git diff`、文件搜索、依赖清单和关键实现阅读。

未做，因为可能写缓存或改变环境：pytest、Vitest、前端 build、Ruff、导入器自动修复、Alembic、连接工作室数据库。因此“测试是否当前仍全绿”不在本次结论里。`apps/web/dist`、`apps/api/.pytest_cache`、`__pycache__` 只作为已忽略产物记录。

## 2. Git 当前状态

事实：

| 项 | 值 |
| --- | --- |
| 分支 | `main` |
| HEAD | `f5c0b74ce55eafb769ca11c1e7d443caa0072098` |
| HEAD 说明 | `test: complete 6D-2C asset acceptance coverage` |
| 已暂存 | 0 |
| 已跟踪未暂存 | 10 |
| 未跟踪文件 | 92（`--untracked-files=all`，不含本报告） |
| 已删除 | 0 |
| 冲突 | 0 |
| `git diff --cached --stat` | 空 |
| `git diff --stat` | 10 个已跟踪文件，+361 / -136 |

`git status --branch` 为 `## main`，没有领先或落后远程的提示。HEAD 之后的变更不都是 6D-3：已跟踪差异里混有 6D-3A 模型注册、B2-1 的 CORS，以及 6D-3C 对前端外壳的覆盖。

已跟踪修改：

- `apps/api/app/api/v1/router.py`
- `apps/api/app/main.py`
- `apps/api/app/models/__init__.py`
- `apps/api/app/models/asset.py`
- `apps/api/tests/test_models.py`
- `apps/web/src/api/client.ts`
- `apps/web/src/components/StudioFrame.vue`
- `apps/web/src/home.test.ts`
- `apps/web/src/router/index.ts`
- `apps/web/src/style.css`

未跟踪文件见第 3 节。忽略规则下已存在、不应提交的产物包括：`.env`、`apps/api/.venv/`、`apps/api/.pytest_cache/`、`apps/api/**/__pycache__/`、`apps/api/ai_media_studio_api.egg-info/`、`apps/web/node_modules/`、`apps/web/dist/`、`.DS_Store`。

本报告写入前，未提交路径是 10 个已修改文件加 92 个未跟踪文件，共 102。写入后未跟踪文件为 93，未提交路径共 103。多出来的只有本文件。

## 3. 文件归属清单

验收栏的含义：实施报告存在，且后续批次已经在其上继续开发，记为“已作为基础使用”。B2-3 和 6D-3C 只有实施报告，仓库里没有单独的签收记录，记为“已实施，签收未在仓库中体现”。

跨批次文件不能按当前内容拆成两个提交，除非以后专门编辑。本次不建议为了拆分而改文件。

### 6D-3A 模型与迁移

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py` | 未跟踪 | 七张内容工作流表 | 已作为基础使用 | 是 |
| `apps/api/app/models/content_idea.py` | 未跟踪 | 选题模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/workflow_definition.py` | 未跟踪 | 模板模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/workflow_step.py` | 未跟踪 | 步骤模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/workflow_instance.py` | 未跟踪 | 实例模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/workflow_step_run.py` | 未跟踪 | 执行记录模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/artifact_version.py` | 未跟踪 | 成果版本模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/review_record.py` | 未跟踪 | 审核记录模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/content_checks.py` | 未跟踪 | CHECK 表达式 | 已作为基础使用 | 是 |
| `apps/api/app/models/__init__.py` | 已修改 | 注册新模型 | 已作为基础使用 | 是 |
| `apps/api/app/models/asset.py` | 已修改 | 增加 `(id, project_id, workspace_id)` 唯一约束 | 已作为基础使用 | 是 |
| `apps/api/tests/test_models.py` | 已修改 | 表清单与素材约束 | 已作为基础使用 | 是 |
| `apps/api/tests/test_content_workflow_schema.py` | 未跟踪 | 迁移与约束测试 | 已作为基础使用 | 是 |
| `docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md` | 未跟踪 | 实施报告 | 文档 | 可与 6D-3A 同组 |
| `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md` | 未跟踪 | 审计 | 文档 | 可与 6D-3A 同组 |
| `ai-media-studio-6D-3A-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议进源码提交 |

### B1 锁与提示词文件

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/api/app/services/workflow_locks.py` | 未跟踪 | 锁顺序与归档守卫 | 已作为基础使用 | 是 |
| `apps/api/app/services/prompt_files.py` | 未跟踪 | 提示词文件打开 | 已作为基础使用 | 是 |
| `apps/api/tests/test_workflow_locks.py` | 未跟踪 | 锁单元测试 | 已作为基础使用 | 是 |
| `apps/api/tests/test_workflow_locks_postgres.py` | 未跟踪 | 锁的 PostgreSQL 测试 | 已作为基础使用 | 是 |
| `apps/api/tests/test_prompt_files.py` | 未跟踪 | 提示词安全测试 | 已作为基础使用 | 是 |
| `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md` | 未跟踪 | 报告 | 文档 | 可与 B1 同组 |
| `docs/architecture/6D-3B-B1_IMPLEMENTATION_AUDIT.md` | 未跟踪 | 审计 | 文档 | 可与 B1 同组 |
| `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_REPORT.md` | 未跟踪 | 返修报告 | 文档 | 可与 B1 同组 |
| `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_AUDIT.md` | 未跟踪 | 返修审计 | 文档 | 可与 B1 同组 |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md` | 未跟踪 | P2 返修报告 | 文档 | 可与 B1 同组 |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_AUDIT.md` | 未跟踪 | P2 返修审计 | 文档 | 可与 B1 同组 |
| `ai-media-studio-6D-3B-B1-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |
| `ai-media-studio-6D-3B-B1-R1-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |
| `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |

### B2-1 选题、模板、实例

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/api/app/services/content_ideas.py` | 未跟踪 | 选题服务 | 已作为基础使用 | 是 |
| `apps/api/app/schemas/content_idea.py` | 未跟踪 | 选题模型 | 已作为基础使用 | 是 |
| `apps/api/app/api/v1/content_ideas.py` | 未跟踪 | 选题路由 | 已作为基础使用 | 是 |
| `apps/api/tests/test_content_ideas.py` | 未跟踪 | 选题测试 | 已作为基础使用 | 是 |
| `apps/api/app/services/workflow_definitions.py` | 未跟踪 | 模板服务 | 已作为基础使用 | 是 |
| `apps/api/app/schemas/workflow_definition.py` | 未跟踪 | 模板模型 | 已作为基础使用 | 是 |
| `apps/api/app/api/v1/workflow_definitions.py` | 未跟踪 | 模板路由 | 已作为基础使用 | 是 |
| `apps/api/tests/test_workflow_definitions.py` | 未跟踪 | 模板测试 | 已作为基础使用 | 是 |
| `apps/api/app/services/workflow_instances.py` | 未跟踪 | 实例服务 | 已作为基础使用 | 是 |
| `apps/api/app/schemas/workflow_instance.py` | 未跟踪 | 实例模型 | 已作为基础使用 | 是 |
| `apps/api/app/api/v1/workflow_instances.py` | 未跟踪 | 实例路由 | 已作为基础使用 | 是，但文件后部还有 B2-2 的工作区列表 |
| `apps/api/tests/test_workflow_instances.py` | 未跟踪 | 实例测试 | 已作为基础使用 | 是 |
| `apps/api/tests/workflow_factory.py` | 未跟踪 | 测试夹具 | 已作为基础使用 | 是 |
| `apps/api/tests/__init__.py` | 未跟踪 | 让测试包可导入 | 已作为基础使用 | 是 |
| `apps/api/tests/conftest.py` | 未跟踪 | 隔离 PostgreSQL 夹具 | 已作为基础使用 | 是 |
| `apps/api/tests/test_b2_scope.py` | 未跟踪 | B2-1 边界静态检查 | 已作为基础使用 | 是 |
| `apps/api/app/main.py` | 已修改 | CORS 增加 `PUT`，对应模板步骤替换 | 已作为基础使用 | 是 |
| `docs/architecture/6D-3B-B2-1_IMPLEMENTATION_REPORT.md` | 未跟踪 | 报告 | 文档 | 可同组 |
| `docs/architecture/6D-3B-B2-1_CURSOR_REVIEW.md` | 未跟踪 | 审查 | 文档 | 可同组 |
| `docs/architecture/6D-3B-B2-1_CODEX_VERSION_CONCURRENCY_AUDIT.md` | 未跟踪 | 并发审计 | 文档 | 可同组 |
| `ai-media-studio-6D-3B-B2-1-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |

`workflow_instances.py` 路由文件同时包含实例 CRUD 和工作区实例列表。列表是 B2-2 能力。当前内容不能拆开。判断：整文件放到 B2-2 提交，B2-1 提交先不包含它，否则 B2-1 单独检出时实例路由不完整。更稳的做法见第 9 节：B2-1 服务与 B2-2 路由分提交，但这一个路由文件只能跟 B2-2。

### B2-2 执行

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | 未跟踪 | 领取、开始、成功、失败、重试 | 已作为基础使用 | 是 |
| `apps/api/app/schemas/workflow_step_run.py` | 未跟踪 | 执行模型，含实例列表项 | 已作为基础使用 | 是 |
| `apps/api/app/api/v1/workflow_step_runs.py` | 未跟踪 | 执行路由 | 已作为基础使用 | 是 |
| `apps/api/tests/test_workflow_step_runs.py` | 未跟踪 | 执行测试 | 已作为基础使用 | 是 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 未跟踪 | 执行控制台，后部含 B2-3 成果区 | 跨批次 | 见下 |
| `apps/web/src/views/WorkflowListView.vue` | 未跟踪 | 实例列表 | 跨批次 | 见下 |
| `apps/web/src/workflowConsole.test.ts` | 未跟踪 | 控制台测试，含 B2-3 用例 | 跨批次 | 见下 |
| `docs/architecture/6D-3B-B2-2_IMPLEMENTATION_REPORT.md` | 未跟踪 | 报告 | 文档 | 可同组 |
| `docs/architecture/6D-3B-B2-2_CODEX_AUDIT.md` | 未跟踪 | 审计 | 文档 | 可同组 |
| `ai-media-studio-6D-3B-B2-2-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |

判断：`WorkflowConsoleView.vue` 和 `workflowConsole.test.ts` 的当前文本已经包含成果与审核。不能从工作区还原纯 B2-2 版本。建议这两个文件跟 B2-3 或 6D-3C 一起提交，并在说明里写明其中包含已验收的执行控制台。

### B2-3 成果与审核

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/api/app/services/artifact_versions.py` | 未跟踪 | 版本创建、查询、提交 | 已实施 | 是 |
| `apps/api/app/schemas/artifact_version.py` | 未跟踪 | 成果模型 | 已实施 | 是 |
| `apps/api/app/services/review_records.py` | 未跟踪 | 人工审核 | 已实施 | 是 |
| `apps/api/app/schemas/review_record.py` | 未跟踪 | 审核模型 | 已实施 | 是 |
| `apps/api/app/api/v1/artifact_versions.py` | 未跟踪 | 成果与审核路由 | 已实施 | 是 |
| `apps/api/tests/test_artifact_reviews.py` | 未跟踪 | 版本链与审核测试 | 已实施 | 是 |
| `docs/architecture/6D-3B-B2-3_IMPLEMENTATION_REPORT.md` | 未跟踪 | 报告 | 文档 | 可同组 |
| `ai-media-studio-6D-3B-B2-3-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |

### 6D-3C 控制台

| 路径 | Git | 用途 | 验收 | 建议提交 |
| --- | --- | --- | --- | --- |
| `apps/web/src/views/DashboardView.vue` | 未跟踪 | 工作台 | 已实施 | 是 |
| `apps/web/src/views/IdeasView.vue` | 未跟踪 | 选题中心 | 已实施 | 是 |
| `apps/web/src/views/ArtifactsView.vue` | 未跟踪 | 内容成果 | 已实施 | 是 |
| `apps/web/src/views/ReviewsView.vue` | 未跟踪 | 审核中心 | 已实施 | 是 |
| `apps/web/src/views/AssetsView.vue` | 未跟踪 | 素材 | 已实施 | 是 |
| `apps/web/src/views/SettingsView.vue` | 未跟踪 | 设置 | 已实施 | 是 |
| `apps/web/src/components/shell/Sidebar.vue` | 未跟踪 | 侧栏 | 已实施 | 是 |
| `apps/web/src/components/shell/Header.vue` | 未跟踪 | 顶栏 | 已实施 | 是 |
| `apps/web/src/components/ui/ConfirmDialog.vue` | 未跟踪 | 确认框 | 已实施 | 是 |
| `apps/web/src/components/ui/DataTable.vue` | 未跟踪 | 表格 | 已实施 | 是 |
| `apps/web/src/components/ui/EmptyState.vue` | 未跟踪 | 空状态 | 已实施 | 是 |
| `apps/web/src/components/ui/ErrorState.vue` | 未跟踪 | 错误状态 | 已实施 | 是 |
| `apps/web/src/components/ui/LoadingState.vue` | 未跟踪 | 加载 | 已实施 | 是 |
| `apps/web/src/components/ui/PageHeader.vue` | 未跟踪 | 页头组件 | 已实施但无引用 | 先不要当删除项；可随 6D-3C 提交或待确认 |
| `apps/web/src/components/ui/StatCard.vue` | 未跟踪 | 统计卡 | 已实施 | 是 |
| `apps/web/src/components/ui/StatusBadge.vue` | 未跟踪 | 状态标签 | 已实施 | 是 |
| `apps/web/src/api/resources.ts` | 未跟踪 | 项目、选题、素材、健康检查 | 已实施 | 是 |
| `apps/web/src/labels.ts` | 未跟踪 | 状态文案 | 已实施 | 是 |
| `apps/web/src/state/projects.ts` | 未跟踪 | 当前项目 | 已实施 | 是 |
| `apps/web/src/components/StudioFrame.vue` | 已修改 | 外壳 | 已实施 | 是，不能还原成 B2-2 |
| `apps/web/src/router/index.ts` | 已修改 | 路由 | 已实施 | 是 |
| `apps/web/src/style.css` | 已修改 | 视觉 | 已实施 | 是 |
| `apps/web/src/home.test.ts` | 已修改 | 控制台测试 | 已实施 | 是 |
| `docs/architecture/6D-3C_IMPLEMENTATION_REPORT.md` | 未跟踪 | 报告 | 文档 | 可同组 |
| `ai-media-studio-6D-3C-review.zip` | 未跟踪 | 审查包 | 产物 | 不建议 |
| `docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md` | 本次新增 | 本审计 | 文档 | 单独、最后 |

### 跨批次，不能按当前文本拆开

| 路径 | Git | 判断 | 建议 |
| --- | --- | --- | --- |
| `apps/api/app/api/v1/router.py` | 已修改 | 同时注册选题、模板、实例、执行、成果 | 放在这些路由文件都已存在的那一次提交 |
| `apps/web/src/api/workflows.ts` | 未跟踪 | B2-2 执行客户端，加上 B2-3 成果/审核，再加上列表参数 | 与执行控制台和成果页一起 |
| `apps/web/src/api/client.ts` | 已修改 | B2-2 引入的错误对象，6D-3C 继续使用 | 跟第一份需要它的前端提交，也就是含控制台的那组 |
| `apps/web/src/views/WorkflowConsoleView.vue` | 未跟踪 | 执行操作和成果审核在同一文件 | 不要拆 |
| `apps/web/src/workflowConsole.test.ts` | 未跟踪 | 同上 | 不要拆 |
| `apps/api/app/api/v1/workflow_instances.py` | 未跟踪 | 实例服务路由和实例列表在同一文件 | 不要拆 |

### 设计文档，不属于某一个实现批次

| 路径 | Git | 用途 | 建议 |
| --- | --- | --- | --- |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT.md` | 未跟踪 | 架构审计第 1 轮 | 可与设计文档一组 |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md` | 未跟踪 | 第 2 轮 | 同上 |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md` | 未跟踪 | 第 3 轮 | 同上 |
| `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md` | 未跟踪 | 实施前审查 | 同上 |
| `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md` | 未跟踪 | 正式实施计划 | 同上 |

### 6D-2 与待确认

事实：HEAD 提交本身是 6D-2C 素材验收。本次 `git status` 没有 6D-2 专用的未提交文件。`HomeView.vue` 和 `data/mockStudio.ts` 仍在已跟踪树里，路由已经不再引用它们。它们不是未提交变更。

没有无法归类的业务源码。审查 ZIP 的归属按文件名可以对应批次，但是否提交是另一件事。`PageHeader.vue` 的用途明确，但是否保留待确认。

数量（不含本报告）：6D-3A 16，B1 14，B2-1 21，B2-2 10，B2-3 8，6D-3C 25，设计文档 5，合计 99。另有 3 个跨批次文件没有算进这 99：`router.py`、`client.ts`、`workflows.ts`。99 + 3 = 102，等于写入本报告之前的全部未提交路径。`WorkflowConsoleView.vue`、`workflowConsole.test.ts` 和 `workflow_instances.py` 已经算在主要批次里，又在跨批次表里说明，没有再加一次。

## 4. 代码冗余候选

以下都是静态判断，不是删除许可。

| 项 | 证据 | 风险 | 说明 |
| --- | --- | --- | --- |
| `HomeView.vue`、`data/mockStudio.ts` | 只有 `HomeView.vue` 引用 `mockStudio`；`router/index.ts` 不再 import `HomeView` | P2 | 已跟踪旧首页。路由失效，但文件仍在 HEAD 里。删除会改变已提交历史之外的工作区，需批准 |
| `PageHeader.vue` | 全仓库没有其他文件 import 它 | P3 | 6D-3C 建了组件但页面未用。可能是预留 |
| `_sqlstate` 多份拷贝 | `content_ideas`、`workflow_definitions`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records` 各有一份 | P3 | 重复工具函数。合并可能造成锁模块或错误映射回归 |
| `reject_body_workspace_id` 多份拷贝 | 选题、模板、实例、执行、成果路由各写一份；任务、素材、执行里也有更早的副本 | P3 | 行为相同。抽公共函数会碰到已验收路由 |
| 成果列表读取有两套 | 执行控制台用 `listAllArtifacts` 翻完所有页；成果中心只取当前页再在页内过滤 | P2 | 不是死代码。行为不一致，见未完成项 |
| 项目选择只在前端内存和 `sessionStorage` | `state/projects.ts` | P3 | 没有第二套后端状态。不是冗余 |

未发现未注册的业务路由。`router.py` 注册了现有全部 v1 路由。提示词读取没有 HTTP 路由，这是未做功能，不是废弃路由。

未发现无引用的 Service 文件。动态导入方面，这些服务都由路由或测试直接 import。

## 5. 临时产物

事实：

- 仓库根目录有 8 个审查 ZIP：6D-3A、B1、B1-R1、B1-R1-P2-1、B2-1、B2-2、B2-3、6D-3C。它们在源码树根上，不在 `docs/`。
- `apps/web/dist/` 存在，已被 `apps/web/.gitignore` 忽略。
- `apps/api/.pytest_cache/`、各级 `__pycache__`、`.venv`、egg-info 已被忽略。
- `.env` 被忽略。本次没有读取其内容。
- 没有未跟踪的日志、临时 Python 脚本或截图文件进入 Git 状态。浏览器截图在编辑器缓存目录，不在仓库内。

判断：ZIP 是重复的历史审查包，后一次包通常包含此前源码的副本。保留在工作区可以对照，提交进 Git 会把大二进制和过期副本放进历史。不建议提交。

## 6. 依赖审计

前端 `apps/web/package.json`：生产依赖只有 `vue` 和 `vue-router`，页面和路由都在用。开发依赖里的 Vite、Vitest、vue-tsc、jsdom、测试工具都对应脚本。`@types/node` 在 `apps/web/src` 中没有 `node:` 导入。判断：可能只是类型包预留，P3；未改 `tsconfig` 验证，不能认定删除安全。

后端 `apps/api/pyproject.toml`：`alembic`、`fastapi`、`pydantic`、`pydantic-settings`、`psycopg`、`sqlalchemy`、`uvicorn` 都有对应代码或迁移。`httpx` 和 `pytest` 在 dev extra。没有第二套 ORM 或 HTTP 框架。未发现生产依赖和开发依赖明显放错。

未运行 `pip check` 或 `npm ls`，避免安装或写锁文件。

## 7. 未完成事项

状态来自当前代码和测试，不沿用旧报告的结论当事实。

| 事项 | 状态 | 依据 |
| --- | --- | --- |
| B2-1 同源 slug 并发创建新版本可能 409 | 尚未解决 | `create_workflow_definition_version` 用 `max(version)+1`，唯一约束冲突转成 `WorkflowDefinitionVersionConflictError`。定义测试里没有两个 Session 同时成功并得到连续版本的用例 |
| B2-2 相同幂等键重试应返回原 attempt | 尚未解决 | `retry_step_run` 总是插入新行。相同键触发 `StepRunConflictError`，路由映射为 409，不是 422，也不是原行。测试 `test_retry_allocates_the_next_attempt_and_rejects_the_old_key` 断言冲突且不新增行 |
| B2-2 422 或网络错误后前端状态过期 | 部分解决 | `WorkflowConsoleView.vue` 的 `runAction` 对 `ApiError` 和网络错误都会再调用 `load()`。测试覆盖审核接口 422。没有单独的节点执行 422 用例 |
| succeeded/cancelled 的显式重跑 | 尚未解决 | `retry_step_run` 要求当前记录状态为 `failed`。没有取消实现，因此也没有 cancelled 重跑 |
| 同键并发领取测试 | 已解决 | `test_two_sessions_cannot_claim_the_same_step` 使用两个线程和真实 PostgreSQL 会话 |
| 重试幂等重放测试 | 部分解决 | 有“旧键被拒绝”的测试，没有“重放同一键得到原 attempt”的测试 |
| 成果插入失败时执行事务回滚 | 已解决 | `test_checksum_failure_rolls_back_the_step_update` 断言校验和失败后尝试仍是 running、成果数为 0 |
| 执行路径的锁超时测试 | 部分解决 | 锁模块有 `test_second_session_waits_until_lock_timeout`。执行路由把 `StepRunLockTimeoutError` 映射为 409。`test_workflow_step_runs.py` 没有锁超时用例 |
| 前端 422 刷新测试 | 部分解决 | `workflowConsole.test.ts` 有审核 422 后重新读取。不是节点 422 |
| 实例列表分页完整性 | 尚未解决 | `WorkflowListView.vue` 只请求第 1 页、每页 100。`total` 更大时只显示提示，没有下一页 |
| 取消及活动 attempt 传播 | 尚未解决 | 服务和路由都没有 cancel |
| 超时恢复 | 尚未解决 | 没有 recover 函数或路由 |
| 已成功步骤显式重跑 | 尚未解决 | 同 retry 的 failed 限制 |
| 提示词 HTTP 读取 | 尚未解决 | `prompt_files.py` 存在，`router.py` 没有对应路由 |
| 提示词根目录的祖先符号链接 | 尚未解决 | `_open_root` 对根路径调用 `os.open`。`O_NOFOLLOW` 只作用于最后一段。祖先目录仍可能是符号链接。测试拒绝根自身是符号链接，不覆盖祖先 |
| 根目录 FD 打开和缓存 | 部分解决 | 根是一次 `os.open` 得到的 FD，子段用 `dir_fd`。没有跨请求缓存 FD。这是当前实现，不是未做 |
| Python 校验与数据库 CHECK 一致 | 部分解决 | 提示词键在导入时断言正则包含于 `PROMPT_KEY_CHECK`。其余状态机规则与 CHECK 的逐条对照本次没有重跑测试，不能写成全部一致 |
| 6D-3C 成果历史完整分页 | 部分解决 | 执行控制台 `listAllArtifacts` 会按 `total` 取后续页。成果中心的历史和类型筛选只用当前页 `items` |
| 素材登记是否接入后端 | 部分解决 | `AssetsView.vue` 调用 `POST /projects/{id}/assets`。路径必须符合存储规则。本次没有重新提交一条成功登记 |
| 工作区切换 | 尚未解决，且不在 6D-3C 范围 | 顶栏写明由服务端固定。没有工作区列表 API |
| 首页统计范围 | 已解决 | 工作台文案写明总数来自列表接口，待审核和成果只覆盖已加载范围，并说明成果没有时间字段 |
| 已注册页面是否用真实 API | 已解决 | 七个导航页和执行页都调用现有 API。设置里的“尚未建设”是说明，不是假数据。旧 `HomeView` 不在路由中 |
| 移动端与错误状态 | 已实现，本次未再跑浏览器 | `style.css` 在 900px 以下改为单列。各业务页有加载、空、错误分支。本次审计没有打开浏览器 |

上表 23 行：尚未解决 10 行，部分解决 8 行，已解决或已实现 5 行。其中“succeeded/cancelled 显式重跑”和“已成功步骤显式重跑”是同一缺口的两条登记。仍影响计划完整性的尚未解决项是：模板版本并发、重试相同幂等键不回放原记录、显式重跑、实例列表翻页、取消、超时恢复、提示词 HTTP、提示词祖先符号链接、工作区切换（6D-3C 明确不做）。成果历史和素材登记是部分解决，不是已关闭。

## 8. 风险等级

- P0：没有。没有发现密钥进了未跟踪源码，也没有发现会在阅读范围内直接破坏已有事务边界的新写入。`.env` 被忽略。
- P1：模板新版本并发仍会有一方 409，不能保证连续版本号。提示词根路径的祖先符号链接没有被钉住。正式计划中的取消和超时恢复没有实现；这是范围缺口，不是已上线路由的回归。
- P2：旧首页和模拟数据仍在已跟踪树中但无路由。成果中心与执行控制台的历史加载范围不一致。实例列表超过 100 条不能翻页。重试相同幂等键返回 409 而不是原记录。
- P3：重复的 `_sqlstate` 和 `reject_body_workspace_id`。未使用的 `PageHeader.vue`。可能多余的 `@types/node`。根目录审查 ZIP。

## 9. 分阶段 Git 提交计划

只是计划。不执行。顺序必须让每一提交里的 import 能找到文件。跨批次文件不拆。

1. `6D-3A: add content workflow schema`
   - 第 3 节 6D-3A 表中的迁移、模型、`models/__init__.py`、`asset.py`、`test_models.py`、`test_content_workflow_schema.py`、两份 6D-3A 文档。
   - 验收：已作为后续批次的基础。
   - 前置：无。
   - 风险：迁移一旦提交，就不能再假装 6D-3B 没有改表。这是事实，表已经在工作区。
2. `6D-3B-B1: add workflow locks and prompt file loader`
   - B1 服务、测试和六份 B1 文档。不含 ZIP。
   - 前置：6D-3A 模型。
   - 风险：提示词祖先符号链接问题会一起进入历史。应在提交说明里保留为已知限制，不要写成已关闭。
3. `6D-3: record the architecture plan`
   - 五份设计文档。也可放在第 1 步之前。它们不依赖代码。
   - 风险低。
4. `6D-3B-B2-1: add ideas, definitions, and instances`
   - B2-1 服务、schema、选题/模板路由与测试、factory、conftest、`tests/__init__.py`、`test_b2_scope.py`、`main.py`、三份 B2-1 文档。
   - 不含 `workflow_instances.py` 路由文件时，实例 HTTP 不会注册。若要求每个提交可启动，把该路由文件改到第 5 步，并接受 B2-1 提交没有实例 HTTP。
   - 风险：版本并发 409 仍在。不要把提交信息写成“并发版本已连续”。
5. `6D-3B-B2-2: add step execution`
   - 执行服务、schema、执行路由、执行测试、B2-2 文档。
   - 若第 4 步未包含实例路由文件，在这里加入 `workflow_instances.py`。
   - 前置：B2-1 服务。
   - 风险：取消和恢复不在此提交。重试语义是冲突而不是重放。
6. `6D-3B-B2-3: add artifact versions and human review`
   - 成果与审核服务、schema、路由、测试、B2-3 报告。
   - 加上 `router.py`，因为这时五个路由模块都在。
   - 加上 `workflows.ts`、`WorkflowConsoleView.vue`、`WorkflowListView.vue`、`workflowConsole.test.ts`、`client.ts`。这些文件的当前内容已经包含执行和成果。
   - 风险：一个提交里会带上 B2-2 前端。这是工作区现状，不是把未验收修复伪装进去。
7. `6D-3C: add the studio console`
   - 6D-3C 页面、组件、`resources.ts`、`labels.ts`、`projects.ts`、外壳、路由、样式、`home.test.ts`、6D-3C 报告。
   - 前置：第 6 步的 API 客户端。
   - 风险：`PageHeader.vue` 无引用。旧 `HomeView` 不在此提交中，仍留在 HEAD。
8. 审查 ZIP：不提交。若要归档，放到仓库外。
9. 本审计报告：在上述提交都确定之后单独提交，或先不提交，避免把审计和功能混在一起。

无法确认后暂不提交：无业务源码。ZIP 全部暂不提交。`PageHeader.vue` 可以随第 7 步提交，也可以等你决定删或不删后再说。

## 10. 推荐的后续顺序

1. 你确认上述分组，尤其是跨批次文件放在第 6 步。
2. 决定审查 ZIP 是否移出仓库。移动也是写操作，本次没有做。
3. 决定是否在以后的修复批次处理 P1，而不是塞进已验收提交。
4. 批准后才清理 `HomeView` / `mockStudio`，或保留它们作为历史页面。
5. 不要开始 6D-3B 批次 5（取消、恢复）直到提交计划被接受。

## 11. 本次无法确认

- 全量 pytest 和前端测试此刻是否仍然通过。上次实施时的结果不能当作本次重跑。
- 素材登记对当前 `storage/` 目录是否能成功。只确认了前端调用和后端路径规则。
- `@types/node` 是否被 TypeScript 配置间接需要。
- B2-3 与 6D-3C 是否已被你签收。仓库里只有实施报告。
- 提示词祖先符号链接的实际可利用性。只确认打开方式没有钉住祖先。
- Python 规则与每一条 CHECK 是否完全一致。只确认了提示词键的导入期断言。
