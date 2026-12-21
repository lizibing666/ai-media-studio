# 6D-3 最终验收报告

验收日期：2026-12-18。同日按 DeepSeek Codex 独立审查修订。验收对象仍是已经提交的 6D-3 设计、6D-3A、B1、B2-1、B2-2、B2-3 和 6D-3C。修订纠正了重试状态码、前端过期响应、缺陷计数、测试库名称、未跟踪文件数量，以及若干被过早关闭的条目。

本次修订没有重跑后端 pytest，没有连接工作室数据库，没有执行迁移，没有修改 `workflow_locks.py`、数据模型或已验收的 B2 服务。前端过期响应修复是工作区里的未提交改动，证据写在 `docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md`，不能回写成提交 `b93bdc2` 已经解决。

## 1. 目的与范围

核对 9 个提交是否与 `docs/architecture/6D-3_GIT_COMMIT_MANIFEST.md` 和 `docs/architecture/6D-3_GIT_SUBMISSION_LOG.md` 一致，并对照实施前审查与正式计划判断已交付能力。未实现的计划项保持为未实现。6D-3C 单独给出验收结论。实施完成不等于本报告之前已经正式验收。

## 2. Git 基线

| 项 | 结果 |
| --- | --- |
| 分支 | `main` |
| HEAD | `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43` |
| 起点 | `f5c0b74ce55eafb769ca11c1e7d443caa0072098` |
| 暂存区 | 空 |
| 已跟踪修改 | 无 |
| `workflow_locks.py` SHA-256 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，与要求一致 |

9 个提交的父子顺序与说明如下，和提交记录一致。

| 提交 | 父提交 | 说明 |
| --- | --- | --- |
| `38e4e876922964ae1843e433a1c2ad2a00ac77b6` | `f5c0b74` | `docs: add 6D-3 workflow architecture plans` |
| `fbc425c898b8297832031227fb3c2e4eda8eb07a` | `38e4e87` | `feat: add 6D-3 workflow database schema` |
| `3d798f61d30f9c17b5e7e072863521046c6c9d09` | `fbc425c` | `feat: add workflow locking and secure prompt file access` |
| `c565b64fef71902ec99e3759058ee11782883416` | `3d798f6` | `feat: add content ideas and workflow definitions` |
| `6f3ab1cc6253ad0b5f1d8a66c1f8271d35026b5b` | `c565b64` | `feat: add workflow execution engine` |
| `4e0e1ae3cb5d402fe65defc4e7c3765873813d0e` | `6f3ab1c` | `feat: add artifact versioning and human reviews` |
| `7109e4cc98d5db2a50c2f50d81fe053dd3aad72c` | `4e0e1ae` | `feat: add AI studio workflow console` |
| `7ba4c7e2bee66c620621c277061196906586ac3d` | `7109e4c` | `docs: add 6D-3 repository audit reports` |
| `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43` | `7ba4c7e` | `docs: record 6D-3 staged submission history` |

`f5c0b74..HEAD` 的文件清单中没有 `.env`、审查 ZIP、`node_modules`、`dist`、`__pycache__` 或 pytest 缓存。

修订前把未跟踪文件写成只有 8 个审查 ZIP。当时工作区还有本报告和 `docs/architecture/6D-3_OPEN_ITEMS.md`，实际是 8 个 ZIP 加这两份未跟踪文档。8 个 ZIP 仍按清单留在仓库根，不提交。本次修订之后新增的前端文件和两份新文档另计，以工作包 E 的 `git status` 为准。

11 个快照文件在对应提交中的 SHA-256 前 12 位与提交记录一致。本次用 `git show <commit>:<path>` 重算，没有改 index。工作区最终全文仍在：`router.py` 等于 B2-3 稿 `a3349fc2b606`，`workflows.ts` 等于 6D-3C 稿 `0d0ce1c03912`。历史提交没有被后一版覆盖。

## 3. 架构符合性

已交付部分与实施前审查、B2 计划中已经实施的批次一致：

- 七张表只在 `9c4e7b2a1d60` 中创建。`down_revision` 是 `e6b14c9f2a73`。链条为 `a2b4954af564` → `e6b14c9f2a73` → `9c4e7b2a1d60`。没有第二份新 revision。
- 模型表名与迁移中的 `create_table` 一致：`content_ideas`、`workflow_definitions`、`workflow_steps`、`workflow_instances`、`workflow_step_runs`、`artifact_versions`、`review_records`。
- 迁移给 `assets` 增加 `uq_assets_id_project_workspace`，`asset.py` 有同名唯一约束。
- 写入服务使用已验收的 `workflow_write`。本次没有改 `workflow_locks.py`。
- 没有新增第八张业务表，没有模型调用、Agent 自动执行、自动发布或 VideoTask 状态机改动。

正式计划里尚未实现、因此不能算完成的部分：活动 attempt 取消传播、超时恢复、已成功步骤显式重跑、提示词 HTTP 读取。这些不是本次已提交批次漏提交，而是计划中的后续能力没有做。

## 4. 数据模型

静态阅读迁移和模型。没有对工作室库执行 Alembic。

- 模板版本唯一约束是 `(workspace_id, slug, version)`。服务用 `max(version)+1`，冲突变成版本冲突。这就是并发 409 的来源。
- 步骤执行有幂等唯一约束 `uq_workflow_step_runs_idempotency`。领取路径上，活动 attempt 遇到相同幂等键会返回原行。`/retry` 不是这条路径，要分成两种键：复用旧 attempt 自己的键会插入并撞上唯一约束，成为 `StepRunConflictError`，路由返回 409，不返回旧行；新 attempt 已经创建后，再用这把新键对旧行重放，会在插入前命中 `current.status != "failed"`，抛出 `StepRunTransitionError`，路由返回 422 `workflow_step_run_transition`，也不返回新行。不能把这两种结果都写成 409，也不能写成都会返回原 attempt。
- 成果版本由服务端取下一号并指定 parent。内容列在状态更新语句中不出现；`test_status_updates_do_not_name_content_columns` 仍在。
- 审核来源形状仍由模型 CHECK 约束。本批人工审核把来源步骤和实例都留空。

Python 规则与每一条 CHECK 的逐项对照，除提示词键在 `prompt_files.py` 导入时断言正则包含于 `PROMPT_KEY_CHECK` 外，本次没有新做完整对照。该项保持部分解决。

## 5. 后端服务

已实现：

- 选题、模板、实例的创建、查询和归档边界。实例创建使用已发布模板。
- 领取只从第一个尚未成功的步骤开始。前序失败不能跳过。同一步骤只有一个活动 attempt。`test_two_sessions_cannot_claim_the_same_step` 仍在。
- 成功、失败和显式重试。重试要求当前行状态为 `failed`。`succeeded` 或 `cancelled` 不能从这条路径重跑。
- 校验和失败时步骤仍是 `running`，成果数为 0。`test_checksum_failure_rolls_back_the_step_update` 仍在。
- 成果版本不可变，版本号和 parent 由服务端分配。`apply=false` 只插入审核记录。`apply=true` 先按 `submitted` 条件更新状态，成功后再插入审核记录，二者在同一个 `workflow_write` 里。
- 人工审核固定为 human/local，来源步骤和实例为空。`request_changes` 没有意见时由请求模型拒绝。

未实现：

- 取消，以及 pending/running attempt 的取消传播。
- 超时恢复，以及旧 running attempt 终态化与新 attempt 的同一事务。
- 已成功步骤显式重跑。
- 提示词 HTTP 路由。`prompt_files.py` 只被模板校验引用键格式，没有读文件的 HTTP 入口。
- 按 slug 串行分配模板版本号。

`/retry` 的旧键复用是 409，新 attempt 的同键重放是 422。两句都要保留。旧记录里只写 409、或只写 422，都会把另一种键说错。两种情况目前都不返回已有 attempt。提示词 HTTP 读取接口本身还没有路由；`prompt_files.py` 只被模板校验用来核对键格式。

## 6. 前端控制台

七个导航和执行页都调用现有 API，不使用 `mockStudio`。`HomeView.vue` 不再出现在路由中，文件仍保留。

| 页面 | 数据 |
| --- | --- |
| 工作台 | 项目总数、实例总数来自列表接口。待审核和成果只覆盖已加载选题，文案写明不是全库 |
| 选题中心 | 项目下选题的真实列表，可创建、修改、归档和分页 |
| 工作流中心 | 实例列表。只请求第 1 页、每页 100。超过时只提示 |
| 执行控制台 | 领取、开始、成功、失败、重试、提交和审核。`ApiError` 和网络错误会重新读取 |
| 内容成果 | 当前页成果。历史和类型筛选不跨页。翻页失败会回到原页码 |
| 审核中心 | 已加载待审核成果。通过和要求修改走审核接口 |
| 素材管理 | 列表、归档、按路径登记。没有上传接口 |
| 系统设置 | `GET /health`。模型、自动化和账号标为尚未建设 |

项目列表失败会清空项目并抛出错误，顶栏显示 `projectsError`。工作区切换没有后端接口，顶栏不提供切换。

提交 `b93bdc2` 里的 `loadSerial` 没有覆盖全部页面。工作流列表没有请求代际。成果列表在 `await listArtifacts()` 之后直接写入。工作台在检查代际之前，`scanProject` 已经写入待审核数和最近成果。选题详情在 `await getIdea()` 之后直接写入，失败分支也会清掉当前选题。因此不能写“各页都已用 `loadSerial` 丢掉过期响应”。这次工作区改动补了请求守卫，见前端修复报告；该结论只属于未提交改动。

`PageHeader.vue` 没有被页面引用。成果历史在执行控制台用 `listAllArtifacts` 翻完接口页，在成果中心只用当前页。这是两套加载方式，不是死代码。

## 7. 测试证据

数字按来源分开。历史数字不是本次运行结果。

### 本次重新执行

隔离范围：不调用 `create_db_engine()`，不打开 `get_settings().database_url`，不对工作室库执行 Alembic。业务工作流用例走 `workflow_pg`：一次性 PostgreSQL 16.16 容器、`create_all`、高端口，库名匹配 `wf6d3b_` 加 16 位十六进制。锁的 PostgreSQL 用例在 `test_workflow_locks_postgres.py` 里另起容器，用户和库名都是 `wf_lock`，不是 `wf6d3b_`。命令使用 `-p no:cacheprovider`。本次修订没有重跑这组 pytest。

```
apps/api/.venv/bin/python -m pytest -p no:cacheprovider -q --tb=line \
  tests/test_health.py tests/test_initial_migration.py tests/test_models.py \
  tests/test_b2_scope.py tests/test_workflow_locks.py tests/test_prompt_files.py \
  tests/test_workflow_locks_postgres.py tests/test_content_ideas.py \
  tests/test_workflow_definitions.py tests/test_workflow_instances.py \
  tests/test_workflow_step_runs.py tests/test_artifact_reviews.py
```

结果：119 passed，1 warning，10.08 秒。警告是 Starlette 对 httpx TestClient 的弃用提示，不是失败。

前端在 `apps/web`，这是修订前那一次验收运行，不是本次：

- `npm test`：2 个文件，12 passed。
- `npm run build`：`vue-tsc -b && vite build` 通过。当时产物是 `dist/assets/index-CBjRUl84.js` 与 `dist/assets/index-DaPjuXAP.css`。

那一次结束后 HEAD 仍是 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`，已跟踪文件没有 diff。

### 本次修订实际运行

只跑了前端。后端 119 项没有重跑。

- `npm test`：3 个文件，20 passed。其中 `staleResponse.test.ts` 8 项是这次新增的。
- `npm run build`：`vue-tsc -b && vite build` 通过。产物 `dist/assets/index-BGsLjQem.js` 与 `dist/assets/index-DaPjuXAP.css`。`dist/` 仍被忽略。

HEAD 仍是 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。前端源码有未提交 diff。

### 未重新验证

以下文件会连接工作室数据库或在该服务器上建临时库并跑 Alembic，本次不运行：

- `tests/test_content_workflow_schema.py`
- `tests/test_asset_status_migration.py`
- `tests/test_projects.py`
- `tests/test_assets.py`
- `tests/test_asset_acceptance.py`
- `tests/test_video_tasks.py`
- `tests/test_executions.py`
- `tests/test_archive_locks.py`
- `tests/test_init_workspace.py`

也没有重新做浏览器点击。桌面和移动布局只保留 6D-3C 实施报告中的历史记录，加上当前 CSS 在 900px 以下改为单列。

### 历史结果，仅作出处

- 6D-3A 实施报告：当时完整 pytest 166 passed。其中包含工作室库用例。
- B2-1 实施报告：四个新测试文件 30 passed；另有当时的回归数字。
- B2-2 实施报告：`test_workflow_step_runs.py` 12 passed；当时相关回归 234 passed。
- B2-3 实施报告：`test_artifact_reviews.py` 9 passed；排除两个 Alembic 文件后的相关回归 243 passed。同一次曾有提示词替换用例偶发失败，重跑后通过。
- 6D-3C 实施报告：当时 `npm test` 12 passed，构建通过。

本次 119 是另一组文件，不能和 243 直接相加或互相替代。

## 8. 6D-3C 独立验收

结论：**有条件通过。**

通过的部分：七个导航和执行页使用真实 API；项目失败会清空并显示错误；成果翻页失败会恢复原页码。修订前的 Vitest 是 12 项。本次前端修复后是 20 项，生产构建通过。加载序号只保护了部分写入点，不能算通过。

仓库里没有单独的 B2-3 或 6D-3C 独立审查 Markdown。`6D-3_GIT_COMMIT_MANIFEST.md` 也写明 B2-3 ZIP 和 6D-3C ZIP 没有单独的审查报告。这两批的独立审查结论本次未能验证，不能把实施报告里的自述当成已核对的外部审查。

条件：

- 成果历史和类型筛选仍只覆盖当前接口页。工作流列表没有第 2 页。选题选择、审核扫描和项目选择都有固定上限。
- 素材登记调用真实接口，但没有重新完成一次成功写入。上传接口不存在。
- 桌面和移动布局没有在本次重新打开浏览器。
- 工作区切换、全库统计和模板编辑页仍然没有。
- 已提交代码在项目、选题、成果和工作流切换时仍可能被旧响应覆盖。工作区里的未提交修复另计。

这些条件不要求改已提交代码才能归档本结论，但不能写成控制台已经覆盖全库分页、文件上传，或所有页面都丢掉了过期响应。

## 9. 缺陷统计

详细条目在 `docs/architecture/6D-3_OPEN_ITEMS.md`。

数量以 `docs/architecture/6D-3_OPEN_ITEMS.md` 的未关闭行重新点数。修订前正文写 P2 为 8，当时表里 OI-06 到 OI-15 已经是 10 条。模板版本并发 409 从 P1 降为 P2，仍保留为改进项。`@types/node` 被 `apps/web/tsconfig.node.json` 的 `types: ["node"]` 使用，不再算疑似冗余。提示词 HTTP 读取接口单列为 P1。

| 级别 | 未关闭数量 | 说明 |
| --- | --- | --- |
| P0 | 0 | 没有新的数据破坏或密钥进入历史 |
| P1 | 5 | 重试幂等语义、提示词祖先符号链接与可信根、取消、超时恢复、提示词 HTTP 读取尚未实现 |
| P2 | 29 | 含版本号并发 409、执行与分页缺口、B1 回滚失败边界，以及拆开的 B2-2 回归缺口 |
| P3 | 10 | 重复工具、未引用组件、旧首页、审查 ZIP、锁与提示词的低优先级边界、B2-3 与 6D-3C 缺少仓库内独立审查 |

P1 不阻断已提交批次的归档。它们阻断“6D-3B 正式计划已经全部完成”，也阻断把真实模型调用接进来。它们不阻断开始 6D-4 可靠性设计；6D-4 就是来做这些能力的。

## 10. 整体结论

**有条件通过。**

已提交的 6D-3A、B1、B2-1、B2-2、B2-3 和 6D-3C 与清单一致。隔离 pytest 119 项是修订前的运行，本次没有重跑。本次重新跑过的是前端 20 项和生产构建。正式计划中的取消、超时恢复、成功步骤显式重跑和提示词 HTTP 没有实现。模板版本并发 409 仍在，优先级改为 P2。提示词祖先符号链接仍在。同键并发领取、插入后的成果回滚和前端过期响应，都不能沿用修订前的“已解决”结论。

下一阶段可以开始，前提是：

- 不把上述未实现项写成已完成。
- 不修改已验收的 `workflow_locks.py`，除非单独立项。
- 不在工作室库上执行 6D-3A 迁移，除非另有批准。
- 8 个 ZIP 仍先留在仓库根。移动或删除要单独批准。
- 新修复单独提交，不改写这 9 个提交。
