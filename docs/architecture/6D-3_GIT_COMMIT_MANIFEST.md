# 6D-3 分阶段 Git 提交清单

生成日期：2026-12-18。本文件只规划提交，没有执行 `git add`、`git commit` 或任何文件修改。上一份审计 `docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md` 未被覆盖。

事实、判断分开写。审查 ZIP 与工作区的对照是事实：用 Python `zipfile` 在内存中读取并比对 SHA-256，没有解压到磁盘。

## 1. 当前 Git 状态

| 项 | 本次读取 |
| --- | --- |
| 分支 | `main` |
| HEAD | `f5c0b74ce55eafb769ca11c1e7d443caa0072098` |
| HEAD 说明 | `test: complete 6D-2C asset acceptance coverage` |
| staged | 0。`git diff --cached --stat` 为空 |
| 已跟踪未暂存 | 10。`git diff --stat` 为 10 files, +361 / -136 |
| 未跟踪 | 93（`--untracked-files=all`） |
| 已删除 | 0 |
| 冲突 | 0 |

与上一份审计对比：

- 10 个已跟踪修改的路径和 diff 统计没有变化。
- 未跟踪仍是 93。其中 92 个是当时的原有文件，第 93 个是上一份审计报告。
- 原有未提交路径仍是 102（10 + 92）。不含上一份审计，也不含本清单。
- 没有新的意外修改。

这 10 个已跟踪文件是：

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

## 2. 三个跨批次文件

判断依据：工作区全文的 SHA-256 与对应审查 ZIP 内的成员一致。因此下面的阶段边界不是按目录猜的。

`git add -p` 的自动拆分键 `s` 只能在未改动的上下文行处切开。下面三个文件都不能靠 `s` 安全拆开。未来如果要分批，应把 ZIP 里的历史成员写入 index，工作区文件保持不动。本次不执行。

禁止对这些文件直接 `git add` 工作区全文，除非该次提交就是它的最后一稿。否则会把后面批次的内容提前送进已验收提交。

### 2.1 `apps/api/app/api/v1/router.py`

已跟踪。工作区 1226 字节，SHA-256 前缀 `a3349fc2b606`，与 `ai-media-studio-6D-3B-B2-3-review.zip` 内成员一致。相对 HEAD 是两个 hunk：导入区、`include_router` 区。五个 `include_router` 新增行彼此相邻，`s` 切不开。

| 工作区行 | 功能 | 阶段 | 依赖文件 | 提交组 |
| --- | --- | --- | --- | --- |
| 5、19 | 注册选题路由 | B2-1 | `app/api/v1/content_ideas.py` | D |
| 10、20 | 注册模板路由 | B2-1 | `app/api/v1/workflow_definitions.py` | D |
| 11、21 | 注册实例路由 | B2-1 | 当时的 `workflow_instances.py`。B2-1 ZIP 里已经有这两行，B2-2 没有再改它们 | D |
| 12、22 | 注册步骤执行路由 | B2-2 | `app/api/v1/workflow_step_runs.py` | E |
| 3、23 | 注册成果与审核路由 | B2-3 | `app/api/v1/artifact_versions.py` | F |

HEAD 到 B2-1 ZIP、B2-1 ZIP 到 B2-2 ZIP、B2-2 ZIP 到当前文件，三次差异各自只有对应阶段的导入和 `include_router`。当前文件没有 6D-3C 改动。

不能整文件放进 F。那会把已经验收的 B2-1、B2-2 注册混进成果提交。也不能只做一次 `git add -p`。

未来做法（本次不做）：

1. D：把 B2-1 ZIP 中的 `apps/api/app/api/v1/router.py` 写入 index。
2. E：改用 B2-2 ZIP 中的同路径成员。
3. F：此时工作区已经等于 B2-3 ZIP，可以 `git add` 该文件。

三次提交之后，工作区与最终 index 一致。

### 2.2 `apps/web/src/api/client.ts`

已跟踪。工作区 1830 字节，与 B2-2 ZIP 内成员全文一致。后续 ZIP 没有再改它。

相对 HEAD 只有一段连续新增，约工作区第 13–64 行：

| 行段 | 功能 | 阶段 | 依赖 | 提交组 |
| --- | --- | --- | --- | --- |
| `ApiError` | 带 status 和 code 的错误 | B2-2 | 无 | E |
| `read` | 解析 `detail.code` / `detail.message`，422 用固定中文 | B2-2 | 无 | E |
| `apiGet` | 改为走 `read` | B2-2 | 原有 `apiBaseUrl` | E |
| `apiSend` | POST/PUT 等 JSON 请求 | B2-2 | `read` | E |

这是一个功能，不是 B2-2、B2-3、6D-3C 的混合物。6D-3C 只是调用它。不要把 `ApiError` 和 `apiSend` 拆进两个提交，否则执行客户端无法编译。

整文件归 E。不需要分块暂存。

### 2.3 `apps/web/src/api/workflows.ts`

未跟踪。工作区 5419 字节，SHA-256 前缀 `0d0ce1c03912`，与 6D-3C ZIP 一致。B2-2 ZIP 是 2950 字节，B2-3 ZIP 是 5256 字节，三份都不同。

未跟踪文件没有 HEAD 版本。`git add -p` 会把整文件当成一个新增 hunk，`s` 没有上下文可切。

当前文件的行归属：

| 行 | 功能 | 阶段 | 依赖 | 提交组 |
| --- | --- | --- | --- | --- |
| 1 | 引入 `apiGet` / `apiSend` | B2-2 | `client.ts` | E |
| 3–46 | 实例、尝试、步骤类型 | B2-2 | 执行接口 | E |
| 71–73、75–85 | `ExecutionView` 原有字段 | B2-2 | 同上 | E |
| 92–131 | `getExecution`、领取、开始、成功、失败、重试 | B2-2 | 执行路由。成功请求里的 `script` / `step-result` 是 B2-2 的成果写入，不是审核 | E |
| 48–69 | `ArtifactVersion`、`ReviewRecord` | B2-3 | 成果模型 | F |
| 74 | `content_idea_id?` | B2-3 | 控制台按选题拉成果 | F |
| 133–184 | 列表、翻全部分页、提交、新建版本、审核 | B2-3 | 成果与审核路由 | F |
| 86–90 | `listWorkflowInstances(page, pageSize, status?)` | 6D-3C | 只改 B2-2 已有函数的参数。B2-2 原文是固定 `page=1&page_size=100` | G |

B2-3 到 6D-3C 的差异只有 86–90 行这个函数。其余 B2-3 内容在 6D-3C ZIP 里原样保留。

不能把当前全文放进 E 或 F。E 会带上审核客户端和状态筛选；F 会带上 6D-3C 的筛选参数。

未来做法（本次不做）：

1. E：index 使用 B2-2 ZIP 的 `apps/web/src/api/workflows.ts`。
2. F：改为 B2-3 ZIP 的同路径成员。
3. G：工作区已等于 6D-3C ZIP，再 `git add`。

## 3. 102 个路径的最终归属

每个路径只计一次。11 个路径要按 ZIP 快照分多次进入 index，表中记为“按快照”，不重复计入别的组。

统计：A 15，B 11，C 5，D 整文件 19，E 整文件 7，F 整文件 5，G 整文件 21，按快照 11，I 8。合计 102。

验收栏：“已作为基础”表示后续批次已经依赖这版代码，提交时不要再混入后来的修复。“已实施”表示有实施报告，仓库里没有签收文件。

### A. 6D-3A 数据库模型与迁移（15）

| 路径 | 状态 |
| --- | --- |
| `apps/api/alembic/versions/9c4e7b2a1d60_create_content_workflow_tables.py` | 未跟踪 |
| `apps/api/app/models/artifact_version.py` | 未跟踪 |
| `apps/api/app/models/content_checks.py` | 未跟踪 |
| `apps/api/app/models/content_idea.py` | 未跟踪 |
| `apps/api/app/models/review_record.py` | 未跟踪 |
| `apps/api/app/models/workflow_definition.py` | 未跟踪 |
| `apps/api/app/models/workflow_instance.py` | 未跟踪 |
| `apps/api/app/models/workflow_step.py` | 未跟踪 |
| `apps/api/app/models/workflow_step_run.py` | 未跟踪 |
| `apps/api/app/models/__init__.py` | 已修改。与 6D-3A ZIP 一致 |
| `apps/api/app/models/asset.py` | 已修改。与 6D-3A ZIP 一致 |
| `apps/api/tests/test_models.py` | 已修改。与 6D-3A ZIP 一致 |
| `apps/api/tests/test_content_workflow_schema.py` | 未跟踪 |
| `docs/architecture/6D-3A_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3A_IMPLEMENTATION_AUDIT.md` | 未跟踪。B1 ZIP 里有一份相同副本 |

### B. 6D-3B-B1 锁与提示词（11）

工作区已是 R1 加 P2-1 的最终文本，不是第一版 B1 ZIP。一次提交最终文本，不要先提交已被替换的第一版。

| 路径 | 状态 |
| --- | --- |
| `apps/api/app/services/workflow_locks.py` | 未跟踪。等于 B1-R1 ZIP，不等于第一版 B1 ZIP |
| `apps/api/app/services/prompt_files.py` | 未跟踪。等于 B1-R1 ZIP |
| `apps/api/tests/test_workflow_locks.py` | 未跟踪。等于 B1-R1 ZIP |
| `apps/api/tests/test_prompt_files.py` | 未跟踪。等于 B1-R1 ZIP |
| `apps/api/tests/test_workflow_locks_postgres.py` | 未跟踪。等于 P2-1 ZIP |
| `docs/architecture/6D-3B-B1_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B1_IMPLEMENTATION_AUDIT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B1-R1_IMPLEMENTATION_AUDIT.md` | 未跟踪。不在 R1 ZIP 内 |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_AUDIT.md` | 未跟踪。不在 P2-1 ZIP 内 |

### C. 6D-3 设计文档（5）

| 路径 |
| --- |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT.md` |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND2.md` |
| `docs/architecture/6D-3_ARCHITECTURE_AUDIT_ROUND3.md` |
| `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md` |
| `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md` |

计划书和实施前审查在多个 ZIP 里字节相同。只提交工作区这一份。

### D. 6D-3B-B2-1 整文件（19）

另有 2 个按快照文件在 D 使用 B2-1 ZIP 成员，见第 3.1 节，不计入这 19。

| 路径 | 状态 |
| --- | --- |
| `apps/api/app/services/content_ideas.py` | 未跟踪 |
| `apps/api/app/schemas/content_idea.py` | 未跟踪 |
| `apps/api/app/api/v1/content_ideas.py` | 未跟踪 |
| `apps/api/tests/test_content_ideas.py` | 未跟踪 |
| `apps/api/app/services/workflow_definitions.py` | 未跟踪 |
| `apps/api/app/schemas/workflow_definition.py` | 未跟踪 |
| `apps/api/app/api/v1/workflow_definitions.py` | 未跟踪 |
| `apps/api/tests/test_workflow_definitions.py` | 未跟踪 |
| `apps/api/app/services/workflow_instances.py` | 未跟踪。只出现在 B2-1 ZIP，工作区与它一致 |
| `apps/api/app/schemas/workflow_instance.py` | 未跟踪。只出现在 B2-1 ZIP |
| `apps/api/tests/test_workflow_instances.py` | 未跟踪。只出现在 B2-1 ZIP |
| `apps/api/app/main.py` | 已修改。与 B2-1 ZIP 一致，只为 CORS 增加 `PUT` |
| `apps/api/tests/__init__.py` | 未跟踪 |
| `apps/api/tests/conftest.py` | 未跟踪 |
| `apps/api/tests/workflow_factory.py` | 未跟踪 |
| `apps/api/tests/test_b2_scope.py` | 未跟踪 |
| `docs/architecture/6D-3B-B2-1_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B2-1_CURSOR_REVIEW.md` | 未跟踪。不在 B2-1 ZIP 内 |
| `docs/architecture/6D-3B-B2-1_CODEX_VERSION_CONCURRENCY_AUDIT.md` | 未跟踪。不在 B2-1 ZIP 内 |

### E. 6D-3B-B2-2 整文件（7）

| 路径 | 状态 |
| --- | --- |
| `apps/api/app/services/workflow_step_runs.py` | 未跟踪。只出现在 B2-2 ZIP |
| `apps/api/app/schemas/workflow_step_run.py` | 未跟踪。只出现在 B2-2 ZIP |
| `apps/api/app/api/v1/workflow_step_runs.py` | 未跟踪。只出现在 B2-2 ZIP |
| `apps/api/tests/test_workflow_step_runs.py` | 未跟踪。只出现在 B2-2 ZIP |
| `apps/web/src/api/client.ts` | 已修改。整文件等于 B2-2 ZIP |
| `docs/architecture/6D-3B-B2-2_IMPLEMENTATION_REPORT.md` | 未跟踪 |
| `docs/architecture/6D-3B-B2-2_CODEX_AUDIT.md` | 未跟踪。不在 B2-2 ZIP 内 |

`workflow_step_runs.py` 第 32 行导入 `create_artifact_version`。E 必须带上成果服务的 B2-2 快照，不能等 F 才第一次加入这个文件。

### F. 6D-3B-B2-3 整文件（5）

| 路径 |
| --- |
| `apps/api/app/services/review_records.py` |
| `apps/api/app/schemas/review_record.py` |
| `apps/api/app/api/v1/artifact_versions.py` |
| `apps/api/tests/test_artifact_reviews.py` |
| `docs/architecture/6D-3B-B2-3_IMPLEMENTATION_REPORT.md` |

成果路由文件只出现在 B2-3 ZIP。服务和 schema 则是快照文件，因为 B2-2 已经有创建成果的第一版。

### G. 6D-3C 整文件（21）

| 路径 |
| --- |
| `apps/web/src/views/DashboardView.vue` |
| `apps/web/src/views/IdeasView.vue` |
| `apps/web/src/views/ArtifactsView.vue` |
| `apps/web/src/views/ReviewsView.vue` |
| `apps/web/src/views/AssetsView.vue` |
| `apps/web/src/views/SettingsView.vue` |
| `apps/web/src/components/shell/Header.vue` |
| `apps/web/src/components/shell/Sidebar.vue` |
| `apps/web/src/components/ui/ConfirmDialog.vue` |
| `apps/web/src/components/ui/DataTable.vue` |
| `apps/web/src/components/ui/EmptyState.vue` |
| `apps/web/src/components/ui/ErrorState.vue` |
| `apps/web/src/components/ui/LoadingState.vue` |
| `apps/web/src/components/ui/PageHeader.vue` |
| `apps/web/src/components/ui/StatCard.vue` |
| `apps/web/src/components/ui/StatusBadge.vue` |
| `apps/web/src/api/resources.ts` |
| `apps/web/src/labels.ts` |
| `apps/web/src/state/projects.ts` |
| `apps/web/src/home.test.ts` |
| `docs/architecture/6D-3C_IMPLEMENTATION_REPORT.md` |

`PageHeader.vue` 没有被页面引用，但仍是 6D-3C ZIP 的成员。归 G，不归待确认。`home.test.ts` 与 6D-3C ZIP 一致，B2-2 ZIP 没有这个修改。

### 3.1 按快照分次提交（11）

这 11 个路径不能整文件归入一个功能提交。每次只把该阶段 ZIP 的成员送进 index。

| 路径 | D 用 | E 用 | F 用 | G 用 | 工作区等于 |
| --- | --- | --- | --- | --- | --- |
| `apps/api/app/api/v1/router.py` | B2-1 ZIP | B2-2 ZIP | 工作区 | 不再改 | B2-3 ZIP |
| `apps/api/app/api/v1/workflow_instances.py` | B2-1 ZIP | 工作区 | 不再改 | 不再改 | B2-2 ZIP |
| `apps/api/app/services/artifact_versions.py` | 不存在 | B2-2 ZIP | 工作区 | 不再改 | B2-3 ZIP |
| `apps/api/app/schemas/artifact_version.py` | 不存在 | B2-2 ZIP | 工作区 | 不再改 | B2-3 ZIP |
| `apps/web/src/api/workflows.ts` | 不存在 | B2-2 ZIP | B2-3 ZIP | 工作区 | 6D-3C ZIP |
| `apps/web/src/views/WorkflowConsoleView.vue` | 不存在 | B2-2 ZIP | 工作区 | 不再改 | B2-3 ZIP |
| `apps/web/src/views/WorkflowListView.vue` | 不存在 | B2-2 ZIP | 不再改 | 工作区 | 6D-3C ZIP |
| `apps/web/src/workflowConsole.test.ts` | 不存在 | B2-2 ZIP | B2-3 ZIP | 工作区 | 6D-3C ZIP |
| `apps/web/src/style.css` | 不存在 | B2-2 ZIP | B2-3 ZIP | 工作区 | 6D-3C ZIP |
| `apps/web/src/router/index.ts` | 不存在 | B2-2 ZIP | 不再改 | 工作区 | 6D-3C ZIP |
| `apps/web/src/components/StudioFrame.vue` | 不存在 | B2-2 ZIP | 不再改 | 工作区 | 6D-3C ZIP |

`workflow_instances.py` 的 B2-2 差异是新增 `GET /workflow-instances`（工作区约第 245 行 `list_workspace_instances_route`）以及它的导入。创建和详情路由在 B2-1 快照里已经存在。

B2-2 的 `router/index.ts` 仍把 `/` 指向 `HomeView`，并增加 `/workflows`。B2-2 的 `StudioFrame.vue` 仍是“总览 / 工作流”侧栏。6D-3C 才换成七个导航。所以这两份当前全文不能放进 E。

### I. 暂不提交（8）

八个审查 ZIP，见第 4 节。不进入 A–G。

### 不在 102 内

- `docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md`：上一份审计，归 H。
- 本清单：归 H，等提交计划被批准后再决定是否提交。
- `.env`、虚拟环境、`node_modules`、`dist`、pytest 缓存、`__pycache__`：被忽略，不提交。

没有无法判断批次的业务源码。

## 4. 八个审查 ZIP

位置都是仓库根目录。都未被 Git 跟踪。`zipfile.testzip()` 全部通过。没有解压到工作区。

| 文件 | 字节 | 成员数 | 批次 | 实施报告 | 独立审查报告 | 内容 |
| --- | --- | --- | --- | --- | --- | --- |
| `ai-media-studio-6D-3A-review.zip` | 100632 | 30 | 6D-3A | 有 | 架构审计三份和实施前审查在包内；`6D-3A_IMPLEMENTATION_AUDIT.md` 不在这个包里 | 模型、迁移、既有模型副本、测试、文档 |
| `ai-media-studio-6D-3B-B1-review.zip` | 58695 | 8 | B1 第一版 | 有 | 无 B1 审计。含计划书、实施前审查、6D-3A 审计 | 锁、提示词、测试、文档。源码短于当前工作区 |
| `ai-media-studio-6D-3B-B1-R1-review.zip` | 85323 | 11 | B1-R1 | 有 | 含上一轮 B1 审计，不含 R1 审计文件 | 替换后的锁、提示词、PostgreSQL 测试、文档 |
| `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip` | 8657 | 2 | B1 P2-1 | 有 | 审计文件只在工作区，不在包内 | 只有锁的 PostgreSQL 测试和报告 |
| `ai-media-studio-6D-3B-B2-1-review.zip` | 36073 | 19 | B2-1 | 有 | Cursor 审查和 Codex 并发审计只在工作区 | 服务、路由、`router.py`、`main.py`、测试、报告 |
| `ai-media-studio-6D-3B-B2-2-review.zip` | 43663 | 18 | B2-2 | 有 | Codex 审计只在工作区 | 执行、成果创建第一版、前端控制台第一版、计划书 |
| `ai-media-studio-6D-3B-B2-3-review.zip` | 57732 | 14 | B2-3 | 有 | 仓库里没有单独的 B2-3 审查 Markdown | 成果审核、控制台成果区、计划书、实施前审查 |
| `ai-media-studio-6D-3C-review.zip` | 36277 | 27 | 6D-3C | 有 | 仓库里没有单独的 6D-3C 审查 Markdown | 控制台页面、样式、测试、报告。不含 `WorkflowConsoleView.vue` |

重复情况：

- 实施前审查在 6D-3A、B1、B1-R1、B2-3 四个包里字节相同。
- 实施计划在 B1、B1-R1、B2-2、B2-3 四个包里字节相同。
- B1 报告在 B1 与 B1-R1 包里相同。6D-3A 审计在两个 B1 包里相同。
- 源码成员是前后版本，不是两份相同副本。当前工作区与每个路径所在的最后一版 ZIP 成员全部一致（99 个 ZIP 路径，0 个不一致）。

建议：

1. 暂时留在原处。优点是提交时还能按成员取历史快照，路径不用改。缺点是源码树根上继续放着约 427 KB 的二进制，容易被误 `git add`。
2. 以后移到仓库外的归档目录。优点是 Git 历史保持只有源码和文档，快照仍可对照。缺点是换机器后如果没带走目录，就失去分批时要用的历史成员。在 11 个快照文件提交完成之前不要移走。
3. 以后放进仓库内专用目录并提交。优点是审查包和提交在一起。缺点是把过期源码副本和重复文档永久放进历史，也把大二进制带进克隆。

推荐第 2 种，但时间放在分阶段提交完成之后。在那之前用第 1 种。不采用第 3 种。本次不移动。

## 5. 依赖与顺序

```
C 设计文档
  └─不阻塞代码，但应先于实现提交，避免实现提交找不到当时的计划
A 模型与迁移
  └─ B 锁与提示词（锁的是这些表）
       └─ D B2-1（服务调用 workflow_write）
            └─ E B2-2（执行调用模板步骤、锁、成果创建第一版）
                 └─ F B2-3（审核和版本链建立在创建成果之上）
                      └─ G 6D-3C（页面调用上述 API）
                           └─ H 两份审计/清单
I 审查 ZIP 不进入这条链
```

设计文档描述的取消、超时恢复、提示词 HTTP 还没有代码。C 只归档当时的计划，不要在 C 的提交说明里写成这些功能已经实现。

### 提交 1：C

- 名称：`docs: record 6D-3 architecture plan and audits`
- 路径：第 3 节 C 的 5 个文件
- 分块暂存：否
- 前置：无
- 提交前：确认这 5 个路径，且 staged 没有源码
- 风险：低
- 验收：文档，不是功能验收

### 提交 2：A

- 名称：`feat: add 6D-3A content workflow schema`
- 路径：第 3 节 A 的 15 个文件
- 分块暂存：否。这三个已跟踪文件的当前 diff 就是 6D-3A
- 前置：无代码依赖。建议排在 C 之后
- 提交前：只在隔离 PostgreSQL 上检查迁移文件能被 Alembic 识别。禁止连工作室库，禁止对 5432 跑迁移
- 风险：迁移一旦提交，表结构就进入历史
- 验收：已作为基础

### 提交 3：B

- 名称：`feat: add workflow locks and prompt file loading`
- 路径：第 3 节 B 的 11 个文件
- 分块暂存：否
- 前置：A
- 提交前：隔离库上的锁测试与提示词测试。不改 `workflow_locks.py`
- 风险：提示词根目录的祖先符号链接限制会一起进入历史。提交说明保留为已知限制
- 验收：已作为基础。提交的是 R1 与 P2-1 之后的文本

### 提交 4：D

- 名称：`feat: add content ideas, workflow definitions, and instances`
- 整文件：第 3 节 D 的 19 个
- 快照：`router.py`、`workflow_instances.py` 使用 B2-1 ZIP 成员
- 分块暂存：是，而且不能用 `git add -p`。见第 7 节
- 前置：A、B
- 提交前：选题、模板、实例测试。确认 staged 的 `router.py` 没有 `workflow_step_runs` 和 `artifact_versions`
- 风险：模板版本并发 409 仍在。提交说明不要写并发版本已连续
- 验收：已作为基础

### 提交 5：E

- 名称：`feat: add workflow step execution`
- 整文件：第 3 节 E 的 7 个
- 快照：`router.py`、`workflow_instances.py`、`artifact_versions.py`、`artifact_version.py`、`workflows.ts`、`WorkflowConsoleView.vue`、`WorkflowListView.vue`、`workflowConsole.test.ts`、`style.css`、`router/index.ts`、`StudioFrame.vue` 使用 B2-2 ZIP 成员
- 分块暂存：是
- 前置：D
- 提交前：执行测试。确认 `workflows.ts` 没有 `reviewArtifact`，`router/index.ts` 仍指向 `HomeView`
- 风险：取消、恢复、相同幂等键重放都不在本提交。不要把它们写成已完成
- 验收：已作为基础

### 提交 6：F

- 名称：`feat: add artifact versions and human review`
- 整文件：第 3 节 F 的 5 个
- 快照：`router.py`、`artifact_versions.py`、`artifact_version.py`、`workflows.ts`、`WorkflowConsoleView.vue`、`workflowConsole.test.ts`、`style.css` 更新到 B2-3 ZIP。此时这 7 个里除 `workflows.ts` 外，工作区已经等于 B2-3，可以暂存工作区文件。`workflows.ts` 必须仍用 B2-3 ZIP，不能用工作区，否则会带上状态筛选
- 分块暂存：`workflows.ts` 需要快照。其余到了本步可以用工作区文件
- 前置：E
- 提交前：成果与审核测试。确认没有 6D-3C 页面文件
- 风险：B2-3 尚无仓库内签收。提交说明写“实现成果版本和人工审核”，不要写“已验收”
- 验收：已实施，签收未记录

### 提交 7：G

- 名称：`feat: add the studio console`
- 整文件：第 3 节 G 的 21 个
- 快照：`workflows.ts`、`WorkflowListView.vue`、`workflowConsole.test.ts`、`style.css`、`router/index.ts`、`StudioFrame.vue` 这时工作区等于 6D-3C ZIP，可以 `git add` 工作区文件
- 分块暂存：否。到这一步，剩余 diff 就是 6D-3C
- 前置：F
- 提交前：前端测试与生产构建。构建会写 `apps/web/dist`，该目录已被忽略，不要把 `dist` 加进去
- 风险：`PageHeader.vue` 无引用；旧 `HomeView.vue` 仍留在 HEAD，不在本提交的 diff 里
- 验收：已实施，签收未记录

### 提交 8：H

- 名称：`docs: add 6D-3 repository audit and commit manifest`
- 路径：
  - `docs/architecture/6D-3_FULL_REPOSITORY_AUDIT.md`
  - `docs/architecture/6D-3_GIT_COMMIT_MANIFEST.md`
- 前置：A–G 的范围已经按本清单确定。可以在真正提交代码之前先不提交 H
- 验收：审计文档

### 不提交：I

八个 ZIP。以及 `.env` 和忽略目录。

## 6. 每批提交前的验证

本次不运行。中间批次不能在当前脏工作区直接跑测试，因为磁盘上已经是 6D-3C 全文。应在只含该提交的干净检出里验证。不要用 `git stash` 或 `git checkout` 把当前工作区换成旧快照。

每一批按同一顺序：

1. 暂存前记录 `git status --porcelain=v1 --untracked-files=all`、`git rev-parse HEAD`、`git diff --stat`。
2. 按本清单核对即将进入 index 的路径。快照文件核对 ZIP 成员字节，不核对“文件在不在”。
3. `git diff --cached --stat` 与 `git diff --cached`。确认没有 ZIP、`.env`、`dist`、下一阶段页面，以及快照文件的超前内容。
4. 在干净检出运行该批测试。A/D/E/F 用隔离 PostgreSQL。B 的锁测试同样隔离。禁止工作室库和端口 5432。禁止把 `test_content_workflow_schema.py` 指到正式库。
5. 只有 G，以及 G 之后的回归，运行前端生产构建。E、F 若要验证前端，只跑当时快照能通过的 Vitest，不在脏工作区上跑。
6. 迁移检查只在 A，并且只对一次性数据库。不执行 `alembic upgrade` 到工作室库。
7. 提交前再次确认 HEAD 仍是预期父提交，工作区未被测试改写源码。
8. 提交后记录完整 SHA 和 `git log -1`。
9. 提交后 `git status`。快照文件在最后一稿提交前仍会显示为已修改，这是预期。其它已提交整文件不应再出现。
10. 该批实施报告、审计报告和本清单的组别一致。没有签收文件的 F、G 不写成已验收。

## 7. 分块暂存方案

可以安全地整文件 `git add` 的，是第 3 节里 A、B、C、D 的 19 个、E 的 7 个、F 的 5 个、G 的 21 个。

不能用 `git add -p` 的，是第 3.1 节的 11 个，加上已经说明的 `router.py` 和 `workflows.ts`。原因：

- `router.py` 的五个 `include_router` 是连续新增，`s` 切不开。
- `workflows.ts`、`workflow_instances.py`、两个成果文件、三个 Vue/测试文件是未跟踪或最终全文已经覆盖旧版，`git add -p` 看不到 B2-1/B2-2/B2-3 的中间稿。
- `client.ts` 不在此列，整文件进 E。

未来写入 index 时，从对应 ZIP 读取该成员，写入 Git 对象并更新 index 中的该路径。不要把 ZIP 解压到工作区，不要覆盖工作区文件。每写完一个路径，用 `git diff --cached` 看暂存内容，用 `git diff` 确认工作区原文还在。

在 F 之前，对 `workflows.ts` 禁止 `git add` 工作区文件。在 E 之前，对第 3.1 节全部 11 个路径禁止 `git add` 工作区文件。

## 8. 不能安全直接提交的文件

- 第 3.1 节 11 个路径：可以提交，但只能按快照顺序。直接暂存工作区全文就不安全。
- 8 个 ZIP：不提交。
- `.env` 和忽略的缓存、依赖、构建产物：不提交。
- 没有发现必须永久排除、连快照也不能提交的业务源码。

已知未完成项（模板版本并发、取消、恢复、提示词 HTTP、提示词祖先符号链接、重试幂等重放）留在以后的修复提交。不要塞进 A–E。

## 9. 需要批准后再做的事

- 按第 5 节的 8 个提交执行，并允许对 11 个路径使用 ZIP 快照写入 index。
- 审查 ZIP 在代码提交完成前留在仓库根，完成后再移出仓库。
- F、G 在没有签收文件的情况下仍按“已实施”提交，还是等签收后再提交。
- H 是跟在 G 后面提交，还是先留在工作区。
- 不在这批提交里删除 `HomeView.vue`、`mockStudio.ts` 或 `PageHeader.vue`。
