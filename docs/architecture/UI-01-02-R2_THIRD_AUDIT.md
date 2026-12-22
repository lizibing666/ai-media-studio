# UI-01 + UI-02 + R1 + R2 第三轮独立审查报告

审查日期：2026-12-22（Asia/Shanghai）

审查角色：独立代码审查员。本轮只读实现并运行验证，没有修改项目代码，没有暂存、提交、推送、切换分支或清理工作区。

## 1. 审查对象与完整性

| 项目 | 核对结果 |
| --- | --- |
| 项目路径 | `/Users/mali/Desktop/ai-media-studio` |
| 审查分支 | `cursor/oi-05-leases-5ec5`（与预期一致） |
| 实际 HEAD | `6ee427a28ce32d42590325e01447291b6e603dab`（与预期一致） |
| 最新审查 ZIP | `ai-media-studio-UI-02-R2-review.zip` |
| ZIP 大小 | `126205` bytes（与预期一致） |
| ZIP SHA-256 | `549a4029fd4fc10f5f6ecc60cc735362ac75d1adf03a2ee01080656d9d83b639`（与预期一致） |

审查包校验结果：

- `unzip -t ai-media-studio-UI-02-R2-review.zip`：无错误。
- ZIP 内共 38 个文件：37 个 `MANIFEST.txt` 条目和 `MANIFEST.txt` 本身；无缺失条目、无清单外文件。
- `MANIFEST.txt` 的 37 个文件逐项重新计算 SHA-256，全部与清单一致。
- ZIP 与当前工作区逐文件比对：32 个快照文件字节一致；唯一差异是 `docs/architecture/UI-02-R2_IMPLEMENTATION.md`。ZIP 内报告缺少当前工作区第 117-121 行的文件大小、SHA-256、完整性检查及打包前说明，符合任务给出的“最后两行实测值尚未写入”提醒。当前工作区报告包含这些实测值，并且与 ZIP 实测大小、SHA-256 一致。
- 按任务要求，本次审查以当前工作区代码为主要依据，并同时核对了 ZIP 内快照与实施报告。

R1 到 R2 的实际产品代码变化只涉及四份前端文件：

- `apps/web/src/api/resources.ts`
- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/dashboard.test.ts`
- `apps/web/src/reviews.test.ts`

另新增 `apps/web/src/projectsPaging.test.ts`。R2 没有后端实现变化。

## 2. R2 三项结论

| 项目 | 结论 | 核心判断 |
| --- | --- | --- |
| R2-01 项目分页漂移 | **PASS** | 页码、各页 total、重复 ID、最终项目数/唯一 ID 数均已检查；重复或总数变化时明确抛错，成片卡进入 error 且不展示部分合计。上一轮“102 行/101 个唯一 ID”探针不再复现。 |
| R2-02 深链与主动切换项目 | **有条件通过** | 上一轮“切换 project-2 被旧 query 改回 project-1”的缺陷已消除；页内下拉与顶栏切换、URL 清理、直接打开及前进/后退均通过。但深链成果审核成功后仍会因保留 `artifact` 查询参数而显示“不再待审核”错误；旧项目的 notice 也可能跨项目残留。 |
| R2-03 异步请求竞态 | **有条件通过** | `ideas`、`partial`、`pending`、`selected`、`loading`、`error`、`locateError` 的写入已由 token guard 保护，上一轮旧请求覆写 `partial` 不再复现。但 `openItem()` 的 catch 分支只检查 `reviewGuard`，且项目切换不清空 `notice`，仍存在陈旧错误提示写入新项目的边界。 |

## 3. 关键代码证据

### 3.1 R2-01：项目分页漂移

- `apps/web/src/api/resources.ts:68-88`，`takeProjectPage()`：
  - 校验响应 `page.page === pageNumber`，不一致立即抛错。
  - 校验 `page.total` 始终等于第一页 `expectedTotal`，总数变化立即抛错。
  - 使用 `Set<string>` 检测同一页和跨页重复项目 ID，发现重复立即抛错，不做去重后继续统计。
- `apps/web/src/api/resources.ts:90-107`，`listAllProjects()`：
  - 固定请求 `page_size=100`，按第一页 `total/page_size` 计算页数并逐页请求。
  - 每页调用 `takeProjectPage()`。
  - 最终同时校验 `items.length === expectedTotal` 和 `seen.size === expectedTotal`。
  - 未传 `status` 时由后端 `apps/api/app/services/projects.py:103-107` 默认排除归档项目。
- `apps/web/src/views/DashboardView.vue:165-204`，`loadFilmCard()`：
  - 仅在 `listAllProjects()` 成功返回后逐项目累加 `kind=video&status=active` 的素材 `total`。
  - `listAllProjects()` 或任一素材请求抛错时，卡片进入 `error`，`value` 置空；`DashboardView.vue:199-201` 保留具体分页错误文案。
- 测试：
  - `apps/web/src/projectsPaging.test.ts:28-70` 覆盖正常 101 项分页、重复 ID、分页中 total 变化。
  - `apps/web/src/dashboard.test.ts:248-318` 覆盖分页漂移和 total 变化时成片卡进入 error 且不显示数字。

边界说明：

- 当前 API 只有偏移分页，没有游标或快照。若分页过程中发生“删除一个旧项目并同时新增一个新项目”，且总数不变、页内无重复 ID，客户端无法仅凭现有的 page/total/items 判断集合已被替换；这是后端分页合同限制，不是本轮检测逻辑遗漏。
- 成片统计仍对每个项目串行请求一次素材总数，项目很多时耗时随项目数线性增长。该项已在实施报告中列为既有限制。

### 3.2 R2-02：深链与主动切换项目

已通过部分：

- `apps/web/src/views/ReviewsView.vue:61-63,156-163`：`queryValue()` 读取 project/artifact；`syncQueryToCurrentProject()` 在用户切换项目后把 URL 改为 `/reviews?project=<当前项目>`，清除已消费的 `artifact` 参数。
- `apps/web/src/views/ReviewsView.vue:165-264`，`load(true)`：
  - 首次打开、直接深链、路由前后退按 URL 查询参数读取项目、成果和选题。
  - 目标成果仍先按 ID 获取，再校验所属项目、`submitted` 状态及选题所属项目。
  - 目标缺失或无权限时进入 `failLocate()`，不会回退打开 `queue[0]`。
- `apps/web/src/views/ReviewsView.vue:294-314`：
  - `projectId` 变化时清除 `selected`、`reviews`、`pending`、`comment`，并在 URL 项目不同步时调用 `syncQueryToCurrentProject()`。
  - URL 的 `project|artifact` 变化时重新 `load(true)`，支持浏览器前进/后退恢复目标。
  - 顶栏选择器和页内选择器都调用同一个 `choose()`，因此使用同一套监听逻辑。
- 测试：
  - `apps/web/src/reviews.test.ts:247-291`：深链后页内下拉切到 `project-2`，断言内容、URL 项目和无 `artifact`。
  - `apps/web/src/reviews.test.ts:293-345`：直接打开深链、切项目、后退恢复 `project-1/art-1`、前进恢复 `project-2`。
  - `apps/web/src/reviews.test.ts:347-392`：顶栏切换项目时旧队列响应不覆写当前页。

仍存在的边界：

1. **深链成果审核成功后显示错误。**
   - `ReviewsView.vue:266-289` 的 `decide()` 在审核成功后调用 `load(true)`，但地址栏仍保留原 `artifact` 查询参数。
   - `load(true)` 重新按 ID 读取该成果，此时状态已变为 `accepted` 或 `rejected`，在 `ReviewsView.vue:209-211` 触发：
     “指定成果当前不是待审核状态，没有打开其他成果。”
   - 审核请求本身已成功，但用户看到的是错误提示而不是成功状态或队列中的下一条成果。
2. **旧项目的 notice 不会随项目切换清除。**
   - `ReviewsView.vue:294-307` 的 `projectId` 监听清除了 `pending`、`selected`、`reviews`、`comment`，但没有清除 `notice`。
   - 例如在项目甲点击“要求修改”但不填意见后切换项目乙，“要求修改时必须填写意见。”仍显示在项目乙页面。

### 3.3 R2-03：异步请求竞态

已修复部分：

- `ReviewsView.vue:102-127`，`loadProjectQueue()`：
  - 每次 `await listIdeas/listAllArtifacts/listArtifacts` 后立即检查 `stillCurrent(token)`，失效返回 `null`。
  - 不再直接写入 `ideas` 或 `partial`；只构造局部 `QueueLoad` 返回值。
- `ReviewsView.vue:129-144`，`listAllIdeasFrom()`：每页 `await` 后检查 token，失效返回 `null`。
- `ReviewsView.vue:146-154`，`failLocate()`：写入前检查 token。
- `ReviewsView.vue:230-263`，`load()`：
  - `ideas`、`partial`、`pending` 只在 `loaded && stillCurrent(token) && scoped === projectId.value` 后提交。
  - `catch` 只在 token 有效时清空 `pending`、`selected`、`reviews`、`partial` 并写 `error`。
  - `finally` 只在 token 有效时写 `loading=false`。
- `ReviewsView.vue:85-100`，`openItem()`：
  - 成功返回检查 `reviewGuard.active(token) && project === projectId.value && selected.id === item.id`。
  - 失败返回目前只检查 `reviewGuard.active(token)`，没有再次检查项目和当前选中成果，这是剩余 catch guard 缺口。

## 4. 上一轮三个问题是否能够再次复现

在本机保留的上一轮同型临时探针上重新运行当前工作区代码：

```text
$ vitest run --root /private/tmp/ui02-audit reviews.switch.test.ts reviews.partial.test.ts projects.race.test.ts

 Test Files  3 passed (3)
      Tests  3 passed (3)
exit=0
```

逐项结论：

| 上一轮问题 | 本轮结果 | 说明 |
| --- | --- | --- |
| R1-01 分页偏移漂移返回 102 行/101 个唯一 ID 且不报错 | 不再复现 | `listAllProjects()` 检测到重复项目后拒绝，成片卡进入 error。 |
| R1-02 深链后切换到 project-2 被旧 query 改回 project-1 | 不再复现 | 切项目后保持 project-2，URL 更新为 `?project=project-2`，`artifact` 被清除。 |
| R1-03 被淘汰请求在 guard 前覆写 `partial` | 不再复现 | 旧项目队列响应返回后，当前项目成果和 `partial` 提示均保持不变。 |

结论：上一轮三个已复现问题均已关闭，当前代码不能再次复现。

## 5. 实际执行的测试及原始结果

工作目录：`/Users/mali/Desktop/ai-media-studio/apps/web`。

### 5.1 本轮正式定向测试

```text
$ npm test -- src/projectsPaging.test.ts src/dashboard.test.ts src/reviews.test.ts src/staleResponse.test.ts src/home.test.ts

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  5 passed (5)
      Tests  53 passed (53)
   Duration  3.23s
exit=0
```

### 5.2 本轮正式全量测试

```text
$ npm test

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  9 passed (9)
      Tests  86 passed (86)
   Duration  3.46s
exit=0
```

### 5.3 类型检查与生产构建

```text
$ npm run build

> ai-media-studio-web@0.0.0 build
> vue-tsc -b && vite build

vite v8.4.4 building client environment for production...
✓ 71 modules transformed.
dist/index.html                   0.47 kB │ gzip:  0.33 kB
dist/assets/index-DpU2cyS_.css   12.26 kB │ gzip:  3.51 kB
dist/assets/index-CbsfwACZ.js   161.60 kB │ gzip: 55.68 kB
✓ built in 126ms
exit=0
```

实施报告中的“5 files, 53 passed”“9 files, 86 passed”和构建通过均已复现；耗时因运行环境不同略有差异。

### 5.4 独立补充探针

审查员在 `/private/tmp/ui02-r2-audit/` 创建了临时 Vitest 探针，未写入项目工作区：

- 分页边界探针 5 项全部通过：响应页码不一致、短页缺项、额外唯一条目、0/100 边界、每页 page/page_size/status 参数一致。
- 审核页补充探针结果：
  - 通过：p1→p2→p3 快速切换且 p2 延迟返回；会话项目与深链项目不同；项目切换后旧队列请求 reject；顶栏切换 URL 更新。
  - 失败：

```text
FAIL: old review-history failure leaks notice into the newly selected project
Received page contains: “网络异常，已清除当前页面上的旧数据。”

FAIL: project-local validation notice persists after switching projects
Received page contains: “要求修改时必须填写意见。”

FAIL: approving a deep-linked artifact shows a post-action error
Received page contains: “指定成果当前不是待审核状态，没有打开其他成果。”
```

### 5.5 未执行的后端与浏览器测试

- 本轮未重跑后端 `pytest`。R2 没有后端代码变化，且 `apps/api/tests/test_ui02_review_queue.py` 依赖临时 PostgreSQL 环境；本次只做静态核对，不将历史后端结果计作本轮实测。
- 本轮没有浏览器工具，未执行真实页面的浏览器点击和视口验收；不将视觉布局判定为通过。

## 6. UI-01 / UI-02 兼容性检查

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| UI-01 设计规范和组件未回归 | 通过（静态 + 单测） | R1→R2 差异未涉及 `style.css`、基础组件或设计文档；全量 Vitest 与构建通过。 |
| 工作台四张统计卡 | 通过（自动化） | `DashboardView.vue:358-386` 仍渲染四张卡；`metricsLayout.test.ts` 检查 DOM 数量。浏览器视觉验收仍待完成。 |
| 执行控制台三张统计卡 | 通过（自动化） | `WorkflowConsoleView.vue:457-473` 仍渲染三张卡；布局测试检查数量。 |
| 视频生产数量显示“未接入” | 通过 | `DashboardView.vue:380-385` 固定 `state="empty"`、`message="未接入"`。 |
| 全工作区待审核队列 | 通过 | `DashboardView.vue:206-223,396-414` 和 `ReviewsView` 深链流程保留；`reviews.test.ts`、`dashboard.test.ts` 通过。 |
| 新建项目快捷操作 | 通过 | `DashboardView.vue:298-325,388-394,455-465` 未改；`dashboard.test.ts:132-150` 通过。 |
| 项目归档入口 | 通过 | `DashboardView.vue:393` 与 `SettingsView.vue:111-156` 未改。 |
| 最近活动 | 通过 | `DashboardView.vue:225-264,416-434` 未改；`home.test.ts`、`staleResponse.test.ts` 通过。 |
| 每张统计卡独立 loading/error/empty | 通过 | `DashboardView.vue:37-82` 独立 ref/guard；`dashboard.test.ts:107-130` 与 `statCard.test.ts` 通过。 |
| OI-05 租约、心跳、回收器、步骤执行未修改 | 通过 | `workflow_step_runs.py`、`workflow_leases.py`、`workflow_reaper.py`、相关 API 与 `workflow_locks.py` 的 SHA-256 均与 HEAD 一致。 |
| VideoTask 状态机未修改 | 通过 | `apps/api/app/models/video_task.py` SHA-256 与 HEAD 一致。 |
| 不删除 `mockStudio` | 通过 | `apps/web/src/data/mockStudio.ts` 存在且 SHA-256 与 HEAD 一致。 |
| 不新增数据库迁移 | 通过 | `git diff --name-only` 无 `apps/api/alembic` 变更。 |
| 不新增首页汇总 API | 通过 | R2 无后端变化；API 路由集合未新增首页汇总 endpoint。 |
| 不修改 UI-01 设计规范 | 通过 | R1→R2 未改 `style.css`、`docs/architecture/UI-01_DESIGN_SYSTEM.md` 或基础组件。 |
| 截图目录与历史审查 ZIP 保留 | 通过 | `.cursor-ui01-visual/`、`.cursor-ui02-visual/`、UI-01-02、R1、R2 三个 ZIP 均存在；未纳入 Git 跟踪或暂存。 |

## 7. 新发现的 P0 / P1 / P2 / P3

### P0

无。

### P1

无。

### P2

1. **深链成果审核成功后显示误导性错误（P2-N1）。**
   - 位置：`apps/web/src/views/ReviewsView.vue:266-289,201-211`。
   - 触发：直接打开 `/reviews?project=p1&artifact=a1`，点击“通过”或“要求修改”。
   - 现象：审核请求成功、成果状态变为 `accepted/rejected` 后，`decide()` 调用 `load(true)` 仍以旧 `artifact` 查询参数查找目标；`load()` 在状态检查处判定其不再是 `submitted`，页面切换为
     “指定成果当前不是待审核状态，没有打开其他成果。”
   - 影响：成功的审核操作被展示为错误，用户无法直接看到成功反馈或当前队列下一条成果。
   - 最小整改建议：审核成功后导航到 `/reviews?project=<当前项目>`（或不带 `artifact` 重新加载当前项目队列），将本次成果视为已消费参数，同时保留失败时的明确错误语义。

### P3

1. **`openItem()` catch 分支缺少项目/当前成果复核，且项目切换不清空 `notice`。**
   - 位置：`apps/web/src/views/ReviewsView.vue:85-100,294-307`。
   - 现象一：审核历史请求在项目切换窗口内 reject 时，`reviewGuard` 尚未被新 `load()` 失效，旧 catch 可把“网络异常…”写入新项目的 `notice`。已由临时探针复现。
   - 现象二：即使在普通项目切换前存在本地校验提示（如“要求修改时必须填写意见”），新项目仍会显示旧提示，因为 `projectId` 监听和 `load()` 都没有清空 `notice`。已复现。
   - 最小整改建议：`openItem()` 的 catch 与成功分支使用相同的 `reviewGuard.active(token) && project === projectId.value && selected.id === item.id` 判定；项目切换时同步清空 `notice`。
2. **项目切换只同步清除部分页面状态。**
   - 位置：`ReviewsView.vue:294-307`。
   - `pending/selected/reviews/comment` 被清除，但 `ideas`、`partial`、`error`、`locateError`、`notice` 要等新的 `load()` 或辅助函数执行后才重置。正常的 `router.push` 很快开始新加载，因此通常只是一帧级过渡；若路由导航变慢，可能短暂显示旧项目的非空/部分数据提示。建议在项目变化时立即重置这些项目级状态。
3. **项目分页漂移检测仍受偏移分页合同限制，且大项目数下为串行请求。**
   - 位置：`apps/web/src/api/resources.ts:90-107`、`DashboardView.vue:171-176`。
   - 现有检查只能识别页码、total、重复 ID 和数量不一致；无法识别“同总数、无重复 ID 的集合替换”。这不是前端当前信息可解决的问题，需要后端游标/快照接口。
   - 逐项目串行请求素材总数会随项目数量线性增加，属于已知性能限制。
4. **自动化测试覆盖仍有小缺口。**
   - `projectsPaging.test.ts` 未直接覆盖响应页码不一致、短页缺项、额外唯一条目和 page_size 参数一致性；本次独立探针验证实现正确，建议补入仓库测试。
   - `reviews.test.ts` 未覆盖“深链审核成功后的页面行为”和“项目切换清空 notice/旧历史失败”两类场景。

## 8. 浏览器人工验收尚未完成的项目

以下项目不能由当前 jsdom 测试替代，仍待真实浏览器验收：

1. 工作台四卡、执行控制台三卡在桌面和窄屏下的实际铺满、换行、间距、对齐与溢出。
2. 900px 断点以下的单列规则，以及 900px 上下临界宽度。
3. 顶栏项目选择器与审核页内选择器在真实浏览器中的交互一致性。
4. 深链的浏览器刷新、前进、后退，以及切换项目后的地址栏内容。
5. 慢网/断网时旧项目错误提示、loading 和队列切换是否无闪烁。
6. 打开深链成果后执行“通过/要求修改”的完整用户流程与提示。
7. UI-01 蓝黑配色、焦点环、弹窗层级、侧栏/顶栏和既有页面视觉回归。

## 9. Git 状态与工作区是否被修改

- 分支保持 `cursor/oi-05-leases-5ec5`。
- HEAD 保持 `6ee427a28ce32d42590325e01447291b6e603dab`。
- `git diff --cached --name-status` 为空，没有暂存或提交。
- 没有执行 `git commit`、`git push`、分支切换、重置或清理命令。
- 审查开始前工作区已有 21 个已跟踪修改文件和多项未跟踪产品/文档/截图文件；本轮全部保留，没有覆盖或清理。
- `ai-media-studio-UI-02-R2-review.zip`、历史 UI-01-02/R1 ZIP 与两个截图目录均保持存在；未被 Git 跟踪或暂存。
- 本次审查唯一新增的项目文件是：
  `docs/architecture/UI-01-02-R2_THIRD_AUDIT.md`。
- 临时复现探针位于 `/private/tmp/ui02-r2-audit/`，不属于项目代码或 Git 变更。

## 10. 最终结论

**有条件通过。**

上一轮报告的三个阻断问题均已修复，并且无法用原复现探针再次触发；R2-01、R2-02、R2-03 的核心目标均已实现，正式测试与构建通过。未发现新的 P0/P1。

通过条件：

1. 修复 P2-N1：深链成果审核成功后应清除已消费的 `artifact` 查询参数或返回当前项目审核队列，不应显示“成果不再是待审核状态”的错误。
2. 修复 P3-N1：`openItem()` 的 catch 使用完整有效性判定，并在项目切换时清空 `notice` 等项目级状态。
3. 完成第 8 节的真实浏览器人工验收；未完成前，不将视觉布局和真实浏览器交互标记为已验收。

在上述条件完成或由项目负责人明确接受前，不建议把 UI-02-R2 标为无条件最终通过。
