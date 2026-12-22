# UI-01 + UI-02 + UI-02-R1 第二轮独立审查报告

审查日期：2026-12-22（Asia/Shanghai）

审查角色：独立代码审查员。本轮只读实现并运行验证，没有修改项目代码，没有提交、推送或切换分支。

## 1. 审查对象与完整性

| 项目 | 核对结果 |
| --- | --- |
| 项目路径 | `/Users/mali/Desktop/ai-media-studio` |
| 审查分支 | `cursor/oi-05-leases-5ec5` |
| 实际 HEAD | `6ee427a28ce32d42590325e01447291b6e603dab`（与预期一致） |
| 审查包 | `ai-media-studio-UI-02-R1-review.zip` |
| 审查包 SHA-256 | `bc6d4f78e1f18921b31e2f63987dd15e201104e1bb3063713a4e2fe6d653daa7`（与预期一致） |

审查包完整性核验：`MANIFEST.txt` 内的 43 个工作区文件均能读取，逐文件 SHA-256 与审查包内容一致；这 43 个文件与当前工作区对应文件逐字节一致，无缺失、无不一致。审查对象是预期 HEAD 加工作区中未提交的 UI-01、UI-02 与 UI-02-R1 改动。

## 2. 三个 P2 结论

| 项目 | 结论 | 核心判断 |
| --- | --- | --- |
| P2-1 成片统计完整性 | **有条件通过** | 正常分页、归档排除、筛选口径、错误时不报部分合计均已实现；但项目分页使用偏移量且不检查重复/漂移，分页期间项目集合变化时仍会静默重复或漏计。大量项目时逐项目串行请求，扩展性差。 |
| P2-2 审核深链定位 | **不通过** | 初始按 ID 定位跨页项目、跨页选题、跨页成果及目标缺失时不再误开其他成果均已实现；但深链打开后切换项目会被旧 URL 查询参数立即改回，且被淘汰请求可覆写当前页的 `partial` 状态。两项均已独立复现。 |
| P2-3 统计卡片响应式布局 | **有条件通过** | 静态 CSS 符合三卡/四卡自适应和 900px 以下单列要求；但现有测试只断言 CSS 文本与卡片数量，没有验证计算后的列数、换行或溢出。当前无浏览器工具，仍待人工视口验收。 |

## 3. 关键代码证据

### 3.1 P2-1：成片统计

- `apps/web/src/api/resources.ts:68-82`，`listAllProjects()`：第一页按 `page_size=100` 请求，按 `total/page_size` 继续翻页；最后只检查 `items.length < total`。
- `apps/api/app/services/projects.py:103-107,118-124`：项目列表未传 `status` 时追加 `Project.status != "archived"`，并按 `created_at DESC, id DESC` 使用 `offset/limit` 排序。因此当前请求确实排除归档项目。
- `apps/web/src/views/DashboardView.vue:165-204`，`loadFilmCard()`：调用 `listAllProjects()` 后，逐项目请求
  `GET /api/v1/projects/{id}/assets?page=1&page_size=1&kind=video&status=active`，只累加响应的 `assets.total`。
- `apps/api/app/api/v1/assets.py:230-257` 与 `apps/api/app/services/assets.py:299-332`：服务端校验 `kind`、`status`，筛选条件与 `total` 的计数条件一致；`kind=video`、`status=active` 合法。
- `apps/web/src/views/DashboardView.vue:193-203`：分页或任一项目素材请求抛错时，`filmCard` 进入 `error`，`value` 被清空，不展示部分合计；其余卡片独立保留。
- 请求竞态：`DashboardView.vue:76-82,102,166-177` 使用 `createRequestGuard()`，每个 `await` 后检查 token；`apps/web/src/state/requestGuard.ts:10-33` 在组件作用域销毁时使 guard 失效，防止迟到响应更新页面状态。但 `listAllProjects()` 本身不接收中断信号，组件卸载后仍在进行的项目分页请求会继续到本轮结束。

未通过的残余点：

- `listAllProjects()` 只在 `items.length < total` 时抛错，没有检查 `items.length !== total`、后续页 `total` 是否变化，也没有按项目 ID 去重。服务端按偏移量分页时，如果翻页过程中有项目在排序头部新增或归档，后续页会前移/后移，返回重复项或漏项；只要总条数不小于最初 `total`，客户端仍会把带重复/漏项的结果当作完整统计。
- 对每个项目串行执行一次素材总数请求。项目数为数百至数千时会产生同数量级的串行往返，成片卡长时间停留在 loading，未设置并发上限或批量策略。

### 3.2 P2-2：审核深链

已实现部分：

- `apps/web/src/api/resources.ts:64-66` 增加按项目 ID 获取的 `getProject()`；`apps/web/src/state/projects.ts:28-44` 在当前项目不在项目列表首页时再次按 ID 获取并保留。
- `apps/web/src/api/workflows.ts:224-238`：`getArtifact()` 按成果 ID 直接获取，`listAllArtifacts()` 根据 `total/page_size` 翻页。
- `apps/web/src/views/ReviewsView.vue:132-226`，`load()`：有 `project` 查询参数时先按 ID 读取项目；有 `artifact` 时先按 ID 读取成果，再按成果的 `content_idea_id` 读取选题，不依赖首页列表碰巧包含目标。
- `apps/web/src/views/ReviewsView.vue:171-189`：校验成果所属项目、成果状态是否仍为 `submitted`、选题所属项目；不符合时进入 `failLocate()`，不打开其他成果。
- `apps/web/src/views/ReviewsView.vue:196-216`：有 `wanted` 时只从队列定位该 ID，找不到即报错；只有没有深链目标时才使用 `queue[0]`。因此初始定位路径已消除“回退打开第一个成果”的行为。
- `apps/web/src/views/ReviewsView.vue:125-130,276-284`：定位失败会清空 `pending`、`selected`、`reviews`，显示错误；保留 `RouterLink to="/"` 与 `RouterLink to="/reviews"` 两个返回入口。
- 后端权限/存在性：`apps/api/app/services/artifact_versions.py:177-190`、`apps/api/app/services/projects.py:54-63`、`apps/api/app/services/content_ideas.py:105-114` 都按当前工作区过滤；目标不存在或无权限会返回 404，前端进入明确错误状态。

未通过点：

1. **深链后项目下拉切换会被 URL 参数改回。**
   - `apps/web/src/views/ReviewsView.vue:290` 的下拉变更调用 `choose()`；`ReviewsView.vue:254-262` 监听 `projectId` 并再次调用 `load()`。
   - `load()` 在 `ReviewsView.vue:139-145` 无条件优先读取仍留在地址栏的旧 `route.query.project`，重新 `choose()` 旧项目。用户在深链页面选择新项目后，选择会立即被改回旧项目，除非先点击“返回审核中心”清空 query。
2. **被淘汰的加载请求可在 guard 检查前覆写 `partial`。**
   - `loadProjectQueue()` 在 `ReviewsView.vue:90-91` 直接写入 `ideas.value` 和 `partial.value`；而 `pageGuard.active(token)` 的检查发生在辅助函数返回之后的 `ReviewsView.vue:197`。
   - 当路由 query 变化触发新加载、旧请求随后返回时，旧请求虽不会覆盖 `pending`/`selected`，却会在返回前先把当前页的 `partial` 覆写成自己的旧值，导致“还有未加载的数据”提示错误显示或消失。

### 3.3 P2-3：统计卡片布局

- `apps/web/src/style.css:352-356`：
  `.metrics` 使用 `display: grid`、`grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr))` 和原有 `gap: var(--space-4)`。
- `apps/web/src/style.css:597-615`：`@media (max-width: 900px)` 中仍设置 `.metrics, .split { grid-template-columns: 1fr; }`，900px 及以下保持单列。
- 页面使用点：
  - 工作台四卡：`apps/web/src/views/DashboardView.vue:358-386`。
  - 执行控制台三卡：`apps/web/src/views/WorkflowConsoleView.vue:457-473`。
  - 旧 `HomeView` 三卡：`apps/web/src/views/HomeView.vue:21-27`（当前 router 未挂载该页面）。
- 静态规则分析：在 4 张卡和容器宽度足够（约 4×14rem + 3×gap）时，`auto-fit` 会生成四列并由 `1fr` 铺满；3 张卡时多余空轨道被 `auto-fit` 折叠，三卡铺满可用宽度。900px 以下由媒体查询覆盖为单列。
- 测试缺口：`apps/web/src/metricsLayout.test.ts:25-32` 只是查找样式文本
  `repeat(auto-fit, minmax(min(100%, 14rem), 1fr))`；`metricsLayout.test.ts:34-94` 只检查 DOM 中有 4/3 个 `.metric`。二者都没有验证实际计算列数、三卡/四卡换行、900px 边界、间距或溢出。
- 视口注意：侧栏 240px、canvas 水平内边距 56px 后，常见 1200px 视口只有约 904px 内容宽度，四张 14rem 卡片会变成 3+1 排列而不是单行四列；这是否符合“铺满”的产品视觉预期需要浏览器人工确认。

## 4. 实际执行的测试及原始结果

### 4.1 本轮正式仓库测试

工作目录：`/Users/mali/Desktop/ai-media-studio/apps/web`。

定向核验新增的分页、深链和布局测试：

```text
$ npm test -- src/dashboard.test.ts src/reviews.test.ts src/metricsLayout.test.ts

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  3 passed (3)
      Tests  12 passed (12)
   Duration  908ms
exit=0
```

前端全量测试：

```text
$ npm test

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  8 passed (8)
      Tests  78 passed (78)
   Duration  3.31s
exit=0
```

类型检查和生产构建：

```text
$ npm run build

> ai-media-studio-web@0.0.0 build
> vue-tsc -b && vite build

vite v8.4.4 building client environment for production...
✓ 71 modules transformed.
dist/index.html                   0.47 kB │ gzip:  0.33 kB
dist/assets/index-DpU2cyS_.css   12.26 kB │ gzip:  3.51 kB
dist/assets/index-DYX6A4uE.js   160.75 kB │ gzip: 55.41 kB
✓ built in 126ms
exit=0
```

结论：实施报告中的“前端 8 files、78 passed”和 `vue-tsc -b && vite build` 均在本轮复现。

### 4.2 独立复现测试（仅位于 `/private/tmp`，未写入项目）

为验证静态审查发现的边界，审查员在 `/private/tmp/ui02-audit/` 编写了临时 Vitest 探针，没有改动工作区源代码：

1. 深链后项目切换：

```text
FAIL reviews.switch.test.ts > audit repro > keeps a deep-link project switch ...
AssertionError: expected 'project-1' to be 'project-2'
```

2. 陈旧的 `loadProjectQueue()` 覆写 `partial`：

```text
FAIL reviews.partial.test.ts > audit repro > does not let a stale load clear the current partial marker
AssertionError: expected ... not to contain '还有未加载的数据'
实际返回文本中包含：“还有未加载的数据，这里不是全库清单。”
```

3. 项目分页发生偏移漂移：

```text
FAIL projects.race.test.ts > audit repro > rejects offset drift ...
AssertionError: promise resolved "[ { id: 'project-2', …(7) }, …(101) ]" instead of rejecting
```

该探针模拟第一页 100 条、第二页因头部插入发生偏移返回重复项目；`listAllProjects()` 最终解析出 102 条记录但只有 101 个唯一项目 ID，没有抛错。

### 4.3 未执行的后端测试

未重跑后端 `pytest`。R1 审查包声明本轮未改后端，且 `apps/api/tests/test_ui02_review_queue.py` 依赖 `workflow_pg`/临时 PostgreSQL 环境；本轮只对后端差异做了静态核对，未把历史后端测试结果算作本轮实测。

## 5. UI-01 / UI-02 兼容性与范围检查

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| UI-01 设计规范与基础组件未被意外破坏 | 通过（静态 + 单测） | `StatCard.vue`、`Modal.vue`、`ConfirmDialog.vue`、`UiButton.vue`、`ErrorState.vue` 存在且测试通过；全量 Vitest 与构建通过。 |
| 工作流完成数独立统计 | 通过 | `DashboardView.vue:101-131` 使用工作流实例 `status=succeeded` 的响应 `total`。 |
| 待审核数使用全工作区队列 | 通过 | `DashboardView.vue:133-163` 调用 `listReviewQueue(1,1)`；后端 `artifact_versions.py:175-211` 按工作区返回 `status=submitted`。 |
| 实际成片数按真实视频素材统计 | 有条件通过 | `DashboardView.vue:165-204` 与 `assets.py:230-257` 使用 `kind=video&status=active` 的素材 `total`；但并发分页漂移问题见 P2-1。 |
| 视频生产数量显示“未接入” | 通过 | `DashboardView.vue:380-385` 固定为 `state="empty"`、`message="未接入"`；未用工作流数代替。 |
| 快捷新建项目无回归 | 通过 | `DashboardView.vue:298-325,388-394,455-465`；`dashboard.test.ts:132-150` 覆盖打开弹窗；`createProject` 接口未变。 |
| 项目归档入口无回归 | 通过 | `DashboardView.vue:393` 指向 `/settings`；`SettingsView.vue:111-156` 保留确认弹窗并调用 `archiveProject`。 |
| 全工作区审核队列无回归 | 通过 | `DashboardView.vue:206-223,396-414` 使用独立状态与错误重试；后端队列接口和测试文件存在。 |
| 每张统计卡的 loading/error/empty 独立 | 通过 | `DashboardView.vue:37-82` 各自独立 ref/guard；`dashboard.test.ts:107-130` 验证一项失败不破坏其余页面；`StatCard.vue:19-37` 覆盖四种状态。 |
| 未引入假数据 | 通过 | Dashboard 依赖 API；`HomeView.vue` 仍使用 `mockStudio` 但 router 未挂载；`docs/architecture/UI-02_WORKBENCH.md` 与该边界一致。 |
| 无新增数据库迁移 | 通过 | `git diff --name-only` 无 `apps/api/alembic`；当前差异无新迁移文件。 |
| 无新增首页汇总 API | 通过 | 仅新增既有成果列表形态的全工作区待审核队列；未增加首页汇总 endpoint。 |
| 未修改 VideoTask 状态机 | 通过 | `apps/api/app/models/video_task.py` 的 SHA-256 与 HEAD 一致。 |
| 未修改 OI-05 租约/心跳/回收器/步骤执行逻辑 | 通过 | `workflow_step_runs.py`、`workflow_leases.py`、`workflow_reaper.py`、相关 API 与 `workflow_locks.py` 的 SHA-256 均与 HEAD 一致。`schemas/workflow_step_run.py` 仅增加 `started_at`、`finished_at`、`updated_at` 到列表项，属于 UI-02 已批准实例展示字段。 |
| `mockStudio` 保留 | 通过 | `apps/web/src/data/mockStudio.ts` 仍存在，未被删除或替换。 |
| 截图目录和 ZIP 未纳入 Git 变更 | 通过 | `git ls-files` 不包含 `.cursor-ui01-visual`、`.cursor-ui02-visual` 或 ZIP；ZIP 被 `.gitignore:58` 忽略，截图目录保持未跟踪，均未删除。 |

范围核对补充：`apps/api/app/api/v1/artifact_versions.py` 的差异是 UI-02 的全工作区待审核队列；`workflow_instances.py` 只向列表响应增加实例时间；`artifact_version.py` 增加时间字段和审核队列 schema。未发现新增迁移、汇总接口或 VideoTask/OI-05 逻辑改动。

## 6. 新发现的 P0 / P1 / P2 / P3

### P0

无。

### P1

无。

### P2

1. **分页偏移漂移会产生重复/漏计但仍被视为完整统计（P2-1 残余）。**
   - 位置：`apps/web/src/api/resources.ts:68-82`、`apps/web/src/views/DashboardView.vue:169-176`。
   - 触发：项目分页期间有项目在排序头部新增或归档。
   - 后果：偏移页返回重复 ID 或漏掉项；当前只判断 `items.length < total`，可能静默展示错误 total。
   - 独立复现：临时 `projects.race.test.ts` 得到 102 行、101 个唯一 ID，且未抛错。
2. **深链页面项目下拉切换会被旧查询参数改回。**
   - 位置：`apps/web/src/views/ReviewsView.vue:139-145,254-262,290`。
   - 触发：打开带 `project` 参数的审核深链后，在页面工具栏选择另一个项目。
   - 后果：`load()` 重新采用旧 `route.query.project`，用户无法直接切换项目，直到先回到无 query 的审核中心。
   - 独立复现：临时 `reviews.switch.test.ts` 断言 `project-2`，实际保持 `project-1`。

### P3

1. **被淘汰的审核队列请求会在 guard 检查前写入 `partial`。**
   - 位置：`apps/web/src/views/ReviewsView.vue:90-91,197`。
   - 后果：路由 query 切换时，旧请求可能把当前页的“还有未加载的数据”提示改成旧值；不会覆盖主队列或选中成果。已由临时 `reviews.partial.test.ts` 复现。
2. **成片统计对每个项目串行请求素材总数。**
   - 位置：`apps/web/src/views/DashboardView.vue:171-176`。
   - 后果：项目数为数百/数千时，成片卡需要等同等数量的串行网络往返，扩展性差；属于性能风险，不影响小数据集正确性。
3. **统计卡布局测试只做 CSS 文本与 DOM 数量断言。**
   - 位置：`apps/web/src/metricsLayout.test.ts:25-94`。
   - 后果：即使 CSS 规则被错误覆盖、媒体查询失效或卡片溢出，现有测试也不一定能发现；需要浏览器或计算样式级断言补充。
4. **前端 `ArtifactVersion` 将服务端必返的关联字段声明为可选。**
   - 位置：`apps/web/src/api/workflows.ts:70-85`，`project_id` / `content_idea_id` 为可选；后端 `apps/api/app/schemas/artifact_version.py:36-52` 为必填 UUID。
   - 后果：若未来响应退化，`ReviewsView.vue:171,180` 的跨项目校验可能被跳过，而不是在类型/运行时边界失败；当前真实 API 未触发此问题。

## 7. 尚未覆盖的风险和人工验收事项

1. **视觉布局必须在真实浏览器验收。** 当前环境没有可用浏览器工具；自动化测试无法确认：
   - 工作台 4 卡、执行控制台 3 卡在不同视口下是否视觉铺满；
   - 1200px 左右视口出现 3+1 排列是否可接受；
   - 900px 断点、长标题、错误文案和按钮在单列/多列下是否溢出、错位；
   - `.metrics` 修改是否影响 `HomeView` 或后续页面的间距。
2. **深链交互需要浏览器/集成验收。**
   - 从全工作区队列打开第 101 个项目、第 101 个选题、第二页成果；
   - 打开后切换项目、返回审核中心、返回工作台、点击“通过/要求修改”后的状态；
   - URL 查询参数与项目选择器的同步行为。
3. **真实 API/数据库联调未在本轮执行。** 审核队列、归档排除、素材过滤和接口字段通过静态代码与 mock 测试核验；本轮未运行依赖 PostgreSQL 的后端 pytest，也不把实施报告中的后端历史结果冒充实测。
4. **大数据量/并发验收未执行。** 建议人工或后续回归覆盖：
   - 成片统计在 101、1000+ 项目下的耗时与请求数量；
   - 分页期间新增/归档项目时的统计行为；
   - 深链完整队列在大量选题/成果下的首屏耗时。
5. **UI-01 整体视觉回归。** 组件单测和生产构建通过，但蓝黑配色、焦点环、弹窗层级、间距与响应式仍需人工视觉验收。

## 8. Git 状态与审查边界

- 分支保持 `cursor/oi-05-leases-5ec5`。
- HEAD 保持 `6ee427a28ce32d42590325e01447291b6e603dab`。
- 没有执行 `git commit`、`git push`、分支切换、重置或清理操作。
- 审查开始前工作区已有 21 个已跟踪修改文件和若干未跟踪产品/文档/截图文件；本次审查没有覆盖或清理它们。
- `git diff --cached --name-status` 为空，没有暂存或提交。
- 审查包 `ai-media-studio-UI-02-R1-review.zip` 与两个截图目录均保持存在；ZIP 被忽略，截图目录保持未跟踪，均未进入 Git 变更。
- 本次审查唯一新增的文件是：
  `docs/architecture/UI-01-02-R1_SECOND_AUDIT.md`。
- 临时复现测试位于 `/private/tmp/ui02-audit/`，不属于项目代码或 Git 变更。

## 9. 最终结论

**不通过。**

原因：

1. P2-2 仍有可复现的用户可见缺陷：带项目/成果 query 的深链页面无法通过项目下拉正常切换项目，旧 query 会把选择改回；同时旧加载请求能在 guard 检查前覆写 `partial`。
2. P2-1 在分页期间项目集合发生变化时可静默产生重复/漏计，未满足“成片统计完整性”的边界要求。常规稳定数据路径、失败时 error 状态和素材筛选口径是正确的，但还不能无条件关闭该 P2。
3. P2-3 的静态 CSS 实现符合方向，但现有自动化测试没有真正验证布局；需要在真实浏览器中完成三卡/四卡和 900px 断点验收。

本轮发现的问题只作报告，未自行修复。建议在关闭 UI-02-R1 前至少修复 P2-2 项目切换/查询参数同步、在 `loadProjectQueue` 中延后提交状态并纳入 guard 校验，并增强 `listAllProjects` 对分页漂移/重复页的检测。
