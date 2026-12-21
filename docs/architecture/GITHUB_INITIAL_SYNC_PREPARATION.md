# GitHub 首次同步准备报告

日期：2026-12-21（更新 2026-12-19 版本）。执行角色：Cursor Agent。本文只记录本地检查和准备工作，不是独立审查，也不是推送授权。

2026-12-21 共三轮操作：

1. 在根目录 `.gitignore` 末尾追加 `/*.zip` 规则，并更新本报告。
2. 运行完整测试，按五组显式路径暂存。经用户批准，修复 `apps/web/src/staleResponse.test.ts` 的一处测试类型标注（第 10 节）。
3. 经用户批准，把测试结果写入本报告，并按五组创建本地提交。

三轮都没有执行 `git push`、`git reset`、`git clean`、`git checkout`、`git stash`，没有删除、移动或覆盖文件，没有修改业务代码、`workflow_locks.py`，也没有迁移工作室数据库。

项目版本不能只看 HEAD。HEAD 仍是 6D-3 阶段的提交，6D-4A 和 6D-4C 的已验收实现、测试和报告都在工作区，尚未提交。首次同步必须以当前工作区真实内容为准。

## 1. GitHub 连接状态

| 项 | 结果 |
| --- | --- |
| `origin` | `https://github.com/lizibing666/ai-media-studio.git`（fetch 与 push 相同） |
| 认证账号 | `lizibing666`（通过 `gh` 凭据助手） |
| `git ls-remote origin` | 退出码 0，无任何引用输出 |

结论：认证成功，远程仓库存在且为空，没有任何分支或标签。首次 push 不会与远程历史冲突，也不需要强制推送。

`ls-remote` 同时输出一条警告：当前 git 版本低于 2.46，无法把 `gh` 下发的临时令牌标记为不可缓存。这不影响本次检查，但如果本机还配置了其他凭据缓存助手，过期令牌可能被复用，届时需要重新登录 `gh`。

## 2. 首轮检查时的本地仓库状态

本节是暂存前的状态快照。暂存和提交结果见第 10.4 节。

| 项 | 结果 |
| --- | --- |
| 分支 | `main` |
| HEAD | `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`（`docs: record 6D-3 staged submission history`） |
| 本地提交数 | 19 |
| 暂存区 | 空 |
| 已跟踪文件数 | 187 |
| 已跟踪修改 | 22 个（原 21 个业务和文档文件，加本轮 `.gitignore`），合计 2943 行新增、241 行删除 |
| 未跟踪文件 | 19 个（4 个代码和测试，15 个文档含本报告）；15 个审查 ZIP 已被忽略，不再出现 |
| `workflow_locks.py` SHA-256 | `a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，与 2026-12-19 记录一致，无工作区差异 |

已跟踪修改：

- `.gitignore`（本轮）
- `.env.example`
- `apps/api/app/api/v1/router.py`
- `apps/api/app/api/v1/workflow_step_runs.py`
- `apps/api/app/core/config.py`
- `apps/api/app/main.py`
- `apps/api/app/services/prompt_files.py`
- `apps/api/app/services/workflow_step_runs.py`
- `apps/api/tests/test_prompt_files.py`
- `apps/api/tests/test_workflow_step_runs.py`
- `apps/web/src/api/workflows.ts`
- `apps/web/src/state/projects.ts`
- `apps/web/src/views/ArtifactsView.vue`
- `apps/web/src/views/AssetsView.vue`
- `apps/web/src/views/DashboardView.vue`
- `apps/web/src/views/IdeasView.vue`
- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/views/SettingsView.vue`
- `apps/web/src/views/WorkflowConsoleView.vue`
- `apps/web/src/views/WorkflowListView.vue`
- `apps/web/src/workflowConsole.test.ts`
- `docs/TECHNICAL_ARCHITECTURE.md`

未跟踪的代码和测试：

- `apps/api/app/api/v1/prompt_files.py`
- `apps/api/tests/test_prompt_http.py`
- `apps/web/src/state/requestGuard.ts`
- `apps/web/src/staleResponse.test.ts`

未跟踪的架构文档和验收报告：

- `docs/architecture/6D-3C-R2_6D-4_SECOND_AUDIT.md`
- `docs/architecture/6D-3C_FRONTEND_R3_REPORT.md`
- `docs/architecture/6D-3C_FRONTEND_RACE_FIX_R2_REPORT.md`
- `docs/architecture/6D-3C_FRONTEND_RACE_FIX_REPORT.md`
- `docs/architecture/6D-3C_R3_6D-4_FINAL_ADMISSION_AUDIT.md`
- `docs/architecture/6D-3C_R3_FINAL_6D-4C_IMPLEMENTATION_REPORT.md`
- `docs/architecture/6D-3_6D-4_INDEPENDENT_AUDIT.md`
- `docs/architecture/6D-3_FINAL_ACCEPTANCE_REPORT.md`
- `docs/architecture/6D-3_OPEN_ITEMS.md`
- `docs/architecture/6D-4A_4C_CONSOLIDATED_INDEPENDENT_AUDIT.md`
- `docs/architecture/6D-4A_4C_CONSOLIDATED_REMEDIATION_REPORT.md`
- `docs/architecture/6D-4A_4C_R3_INDEPENDENT_AUDIT.md`
- `docs/architecture/6D-4A_IMPLEMENTATION_REPORT.md`
- `docs/architecture/6D-4_RELIABILITY_IMPLEMENTATION_PLAN.md`
- `docs/architecture/GITHUB_INITIAL_SYNC_PREPARATION.md`（本报告）

## 3. `.gitignore` 修改内容

修改前读取了全部现有规则。根目录和 `apps/web/.gitignore` 中都没有任何 ZIP 相关规则。只在文件末尾追加，未改动其他规则：

```gitignore

# Local review archives in the repository root only.
/*.zip
```

前导 `/` 让规则只匹配仓库根目录。

## 4. ZIP 忽略规则验证

| 检查 | 结果 |
| --- | --- |
| 根目录 ZIP 数量 | 15 |
| `git check-ignore` 判定为忽略 | 15 / 15，规则来源 `.gitignore:58:/*.zip` |
| `git status` 中的 ZIP 条目 | 0 |
| 子目录 ZIP（`docs/sample.zip`、`apps/web/x.zip`，`--no-index` 模拟） | 不被忽略，符合预期 |
| 仓库内其他目录的真实 ZIP | 无 |
| 历史提交中的 ZIP | 无 |

15 个 ZIP 均原地保留，未删除、未移动。

## 5. 敏感信息扫描结论

扫描范围：当前所有将会进入 Git 的文件（已跟踪加未跟踪且未被忽略，共 206 个，排除 ZIP），以及全部 19 个历史提交的新增内容。只记录路径、行号和风险类型，不记录任何值。

扫描模式：私钥块、GitHub Token、`sk-` 类 API Key、云厂商 AccessKey、JWT、带密码的数据库连接串、`api_key / secret / token / password` 类赋值、邮箱和手机号。

| 位置 | 命中原因 | 结论 |
| --- | --- | --- |
| `.env.example:4`、`:6`、`:11`、`:24` | 密码、连接串、加密密钥、API Key 字段 | 全部是 `change-me` / `replace-with-...` 占位符，可以提交 |
| `docker-compose.yml:16`、`:36` | 密码和加密密钥字段 | 只引用 `${...:?set in .env}` 环境变量，无明文值 |
| `docs/architecture/6D-3B-B1-R1-P2-1_IMPLEMENTATION_AUDIT.md:64` | 数据库连接串 | 不可达哨兵地址说明，非真实凭据 |
| `apps/api/app/services/workflow_step_runs.py:55` | 含 `secret` 字样 | 脱敏用正则，不是密钥 |
| `apps/web/src/**`、`docs/architecture/6D-3C_R3_6D-4_FINAL_ADMISSION_AUDIT.md:124` | `token` 赋值 | 前端请求守卫的递增序号变量 |
| `apps/web/package-lock.json:1428` | 邮箱模式 | npm 包弃用说明文本，非个人信息 |

结论：将进入首次提交的文件和已有提交历史中，都没有发现真实密钥、Token、密码或个人隐私。历史提交中从未出现 `.env`、ZIP、数据库文件或私钥文件。

### `.env` 状态

- `.env` 存在于根目录，权限 `600`。
- 被 `.gitignore:2:.env` 忽略。
- 未被跟踪，历史中也从未出现。
- 与 `.env.example` 逐键比对（不输出值）：第 4 行 `POSTGRES_PASSWORD`、第 6 行 `DATABASE_URL`、第 11 行 `N8N_ENCRYPTION_KEY` 是本地真实值；第 22 行 `AI_API_KEY` 仍是占位符。
- 已跟踪的环境文件只有 `.env.example` 和 `apps/web/.env.example`。

### 其他不应提交的文件

当前被忽略、不会进入提交的本地文件：`.env`、`.DS_Store`、`apps/api/.venv/`、`apps/api/.pytest_cache/`、`apps/api/ai_media_studio_api.egg-info/`、各级 `__pycache__/`、`apps/web/node_modules/`、`apps/web/dist/`、15 个根目录 ZIP。

将进入提交的文件中没有数据库文件、日志、缓存、构建产物，也没有大于 1 MB 的文件。历史中最大的对象是 `apps/web/package-lock.json`，约 100 KB。

本机还配置了全局忽略文件 `~/.gitignore_global`。上面的忽略列表都能由仓库自身规则解释，没有依赖全局规则才被排除的敏感文件。

## 6. 6D-4A、6D-4C 成果保留情况

两阶段的已验收成果全部在工作区，未丢失，也都不在忽略范围内。

- 6D-4A（重试幂等、事务收尾、历史回归）：`apps/api/app/services/workflow_step_runs.py`、`apps/api/app/api/v1/workflow_step_runs.py`、`apps/api/tests/test_workflow_step_runs.py`。
- 6D-4C 后端（提示词根目录和只读接口）：`apps/api/app/core/config.py`、`apps/api/app/main.py`、`apps/api/app/services/prompt_files.py`、`apps/api/app/api/v1/prompt_files.py`、`apps/api/app/api/v1/router.py`、`apps/api/tests/test_prompt_files.py`、`apps/api/tests/test_prompt_http.py`、`.env.example` 的 `PROMPT_ROOT` 注释。
- 6D-4C 前端（工作流控制台过期响应防护）：`apps/web/src/state/requestGuard.ts`、`apps/web/src/state/projects.ts`、`apps/web/src/api/workflows.ts`、8 个 `views/*.vue`、`apps/web/src/workflowConsole.test.ts`、`apps/web/src/staleResponse.test.ts`。
- 之前已验收的工作流引擎、制品版本、人工审阅和控制台基础代码已在 HEAD 的历史提交中，`workflow_locks.py` 未被修改。

验收结论以 `docs/architecture/6D-4A_4C_CONSOLIDATED_INDEPENDENT_AUDIT.md` 为准。首次提交前的测试结果见第 10 节。

## 7. 首次提交分组建议

用户已确认按以下五组提交。每组都按显式路径暂存，不使用 `git add .` 或 `git add -A`。实际提交说明以第 10 节为准。

1. `chore: ignore root review archives`
   - `.gitignore`
2. `feat: add accepted 6D-4A retry idempotency and execution regressions`
   - `apps/api/app/services/workflow_step_runs.py`
   - `apps/api/app/api/v1/workflow_step_runs.py`
   - `apps/api/tests/test_workflow_step_runs.py`
3. `feat: add accepted 6D-4C prompt root and read API`
   - `.env.example`
   - `apps/api/app/core/config.py`
   - `apps/api/app/main.py`
   - `apps/api/app/services/prompt_files.py`
   - `apps/api/app/api/v1/prompt_files.py`
   - `apps/api/app/api/v1/router.py`
   - `apps/api/tests/test_prompt_files.py`
   - `apps/api/tests/test_prompt_http.py`
4. `fix: keep workflow console actions from applying stale responses`
   - `apps/web/src/state/requestGuard.ts`
   - `apps/web/src/state/projects.ts`
   - `apps/web/src/api/workflows.ts`
   - `apps/web/src/views/*.vue` 中已修改的 8 个文件
   - `apps/web/src/workflowConsole.test.ts`
   - `apps/web/src/staleResponse.test.ts`
5. `docs: record 6D-4 reliability plan, acceptance and audit reports`
   - `docs/TECHNICAL_ARCHITECTURE.md`
   - 第 2 节列出的 15 个未跟踪 `docs/architecture/*.md`，含本报告

第 2 组和第 3 组如果在同一文件中有交叉修改（例如 `router.py` 同时注册两类路由），需要在暂存前用 `git diff` 确认，必要时合并为一组，不要用部分暂存拆出不可运行的中间状态。

如果用户希望首次同步只有一个提交，也可以把上述 22 个修改和 19 个未跟踪文件合成一次提交，前提同样是显式列出路径。

每组暂存后、提交前，都应确认 `git diff --cached --name-only` 中没有 `.env` 和任何 `.zip`。

## 8. 仍然存在的风险

1. 首次 push 会把本地全部 19 个历史提交一起推上 GitHub。本轮已扫描历史，未发现敏感内容。
2. `.env` 含真实本地数据库密码、连接串和 n8n 加密密钥。它被忽略，但 `git add -f .env` 仍会造成泄露。
3. 仓库可见性：`gh repo view` 确认为 Private，用户已确认保持 Private。如果以后改为公开，文档中的内部审查过程会对外可见。
4. git 版本低于 2.46，`gh` 临时令牌可能被其他凭据缓存助手缓存。
5. 独立审查记录的 P3 遗留项仍未关闭：测试顺序依赖、提前只读拒绝留下只读事务、整改审查包未包含全部 4C 文件。首次同步不应把它们描述为已关闭。
6. `docs/architecture/6D-3_OPEN_ITEMS.md` 中 OI-19 把“ZIP 留在仓库根”列为未关闭事项。本轮只做了忽略，ZIP 仍在根目录。用户已确认 OI-19 暂不关闭。
7. 两个迁移测试文件有 4 个已知失败，未修复，见第 10 节。
8. 前端根 `tsconfig.json` 是 `"files": []`，单独执行 `npx vue-tsc --noEmit` 不检查任何文件。此前审计报告中“vue-tsc 退出码 0”的证据因此不能证明类型正确。应按 `-p tsconfig.app.json` 和 `-p tsconfig.node.json` 检查，或执行 `vue-tsc -b`。

## 9. 用户确认结果

1. 按第 7 节五组分别提交。
2. 提交前运行完整测试，结果见第 10 节。
3. GitHub 仓库保持 Private。
4. 本报告纳入第 5 组提交。
5. 本地 `main` 推送为远程 `main`。远程当前为空，无需强制推送。**push 仍需用户单独批准。**
6. OI-19 暂不关闭。
7. 接受两个迁移测试文件中的 4 个失败，作为已知遗留问题记录，不视为已修复。

## 10. 首次提交前测试结果

测试于 2026-12-21 在当前工作区执行。后端使用 `apps/api/.venv`（Python 3.12.16），设置 `PYTHONDONTWRITEBYTECODE=1`、临时 pycache 目录和 `-p no:cacheprovider`，没有向工作区写入缓存。

| 检查 | 结果 |
| --- | --- |
| 后端 pytest，排除两个迁移测试文件 | **308 passed**，1 条已知 Starlette/httpx 弃用警告 |
| `tests/test_asset_status_migration.py`、`tests/test_content_workflow_schema.py` | **22 passed，4 failed**（已知遗留问题，未修复） |
| 前端 Vitest（`npm test`） | **3 个测试文件，43 passed** |
| 前端类型检查 `npx vue-tsc --noEmit -p tsconfig.app.json` | 修复前 2 个错误，修复后退出码 0 |
| 前端类型检查 `npx vue-tsc --noEmit -p tsconfig.node.json` | 退出码 0 |
| 代码和配置的 `git diff --cached --check` | 通过 |
| 文档的 `git diff --cached --check` | 4 处空白告警，见下文 |

### 10.1 已知遗留问题：4 个迁移测试失败

失败用例：

- `tests/test_asset_status_migration.py::test_alembic_version_is_asset_status_head`
- `tests/test_asset_status_migration.py::test_database_status_column_matches_model`
- `tests/test_asset_status_migration.py::test_existing_asset_becomes_active_when_migration_runs`
- `tests/test_content_workflow_schema.py::test_upgrade_downgrade_preserves_existing_business_tables`

原因：

- 这些测试写死了工作室数据库的旧迁移版本 `e6b14c9f2a73`（6D-2 资产状态阶段）。
- 工作室数据库当前处于 `9c4e7b2a1d60`（6D-3 工作流表结构迁移，已在 HEAD 历史提交 `fbc425c` 中）。
- `test_database_status_column_matches_model` 比对 `assets` 表约束集合，失败原因同样是 6D-3 迁移新增了约束。
- 两个测试文件和全部迁移脚本相对 HEAD 均无改动，失败在 HEAD 基线中已存在，与 6D-4A、6D-4C 无关。

这两个文件会用工作室数据库连接创建临时库，并在临时库上执行 Alembic 迁移，结束后删除。运行前已获用户批准。运行后确认没有残留 `wf_` 或 `migtest_` 临时库，工作室数据库版本仍为 `9c4e7b2a1d60`。

状态：**未修复**。修复需要另行授权，方向是让测试不再依赖工作室数据库的当前迁移版本。

### 10.2 前端类型修复

`staleResponse.test.ts` 中的 `revisionView()` 参数原先标注为 `ReturnType<typeof draftArtifact>`，其中 `status` 被推断为字面量 `"draft"`。第 856 行的用例传入 `status: "submitted"`，导致第 858、862 行类型错误，`vue-tsc -b`（即 `npm run build` 的类型检查步骤）会失败。

经用户批准，只把参数类型改为 `{ producing_step_run_id: string }`，这是函数实际使用的唯一字段。没有改测试逻辑和业务代码。修复后类型检查通过，Vitest 仍为 43 passed。

### 10.3 文档空白告警

- `docs/architecture/6D-3C-R2_6D-4_SECOND_AUDIT.md` 第 3、4、392 行行尾有两个空格，这是 Markdown 硬换行写法。
- `docs/architecture/6D-4A_4C_CONSOLIDATED_INDEPENDENT_AUDIT.md` 末尾多一个空行。

两份文件是审计报告原文，未修改，不影响内容。

### 10.4 暂存与提交

五组共 41 个文件，按第 7 节显式路径暂存。每组暂存后都确认过：新增暂存文件与预期清单一致；不含 `.env`、ZIP、`workflow_locks.py`、缓存、依赖或构建产物；新增内容不含私钥、Token、API Key 或带密码的数据库连接串。

提交说明：

1. `chore: add repository ignore rules`
2. `fix: harden workflow step retry handling`
3. `feat: add secure prompt file read API`
4. `fix: prevent stale workflow response updates`
5. `docs: record 6D-4 acceptance and audit results`

提交后的 SHA 以 `git log` 为准，不写入本报告。

`workflow_locks.py` SHA-256：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`，全程未变。

在用户批准之前，不执行 push。
