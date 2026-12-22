# UI-01 + UI-02 + R4 第五轮独立审查报告

审查日期：2026-12-22（Asia/Shanghai）

审查角色：独立代码审查员。本轮只读实现并运行验证；除新增本审查报告外，没有修改任何项目文件，没有暂存、提交、推送、切换分支或清理工作区。

## 1. 审查对象、分支、HEAD 与 ZIP

| 项目 | 核对结果 |
| --- | --- |
| 项目路径 | `/Users/mali/Desktop/ai-media-studio` |
| 审查分支 | `cursor/oi-05-leases-5ec5`（与预期一致） |
| 实际 HEAD | `6ee427a28ce32d42590325e01447291b6e603dab`（与预期一致） |
| 本轮审查 ZIP | `ai-media-studio-UI-02-R4-review.zip` |
| ZIP 大小 | `161510` bytes |
| ZIP SHA-256 | `4f585e5bf762e07921c4d53ad313cb6a8e0f821000b4ac088c0cf62f191fbe25`（与预期一致） |

## 2. ZIP 完整性与审查范围确认

- `unzip -t ai-media-studio-UI-02-R4-review.zip`：无错误。
- ZIP 共 42 个文件：41 个 `MANIFEST.txt` 条目和 `MANIFEST.txt` 本身；无缺失条目、无清单外文件。
- `MANIFEST.txt` 的 41 个文件逐项重新计算 SHA-256，全部一致。
- ZIP 与当前工作区逐文件比对：36 个快照文件字节一致；唯一差异是 `docs/architecture/UI-02-R4_IMPLEMENTATION.md`。ZIP 内报告缺少当前工作区第 105-109 行的文件大小、SHA-256、完整性检查和打包说明，符合任务对 ZIP 可能缺少末尾实测值的提示。
- 本次以当前工作区代码为主要审查对象，同时核对了 ZIP 内快照、实施报告和 `TEST_EVIDENCE.md`。

R3 到 R4 的实际产品代码变化只有：

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`

另有实施报告和上一轮审查报告变更。R4 没有后端、数据库迁移、分页策略、UI-01 样式或其它页面实现改动。

## 3. R4 两项问题结论

| 项目 | 结论 | 核心判断 |
| --- | --- | --- |
| R4 P2 审核成功后必须刷新当前项目队列 | **FAIL** | 从 `artifact=art-1` 深链改选并审核 `art-2` 后，队列刷新已修复；只清理匹配的 `artifact`、保留 `art-1` 参数、失败保持 URL、旧项目切换保护均正确。但同一项目内若旧审核请求仍在途、浏览器已跳转到新 `artifact=art-3` 深链且新深链加载尚未完成，旧审核成功会调用 `load(false)`，使新深链加载失效并把页面刷新成队列首项 `art-1`；URL 仍为 `art-3`。旧审核失败还会把旧错误提示带入 `art-3`。独立探针已复现。 |
| R4 P3 重复查询参数完整保留 | **PASS** | `preservedQuery()` 使用 `LocationQueryRaw` 原样复制字符串、数组和 `null`；重复参数按原顺序完整保留，项目参数写回，`artifact` 被移除。仓库测试和独立探针均验证通过。 |

## 4. 关键代码证据与复现路径

### 4.1 R4 P2：队列刷新与 URL 清理

- `apps/web/src/views/ReviewsView.vue:306-333`，`decide()`：
  - 审核 POST 成功后执行 `sameReview()`，再执行 `consumeReviewedArtifact()`。
  - 之后检查 `actionGuard.active(token)` 和 `projectId.value === project`，再执行：
    `await load(!queryValue("artifact"))`。
  - 若 URL 仍有不同成果参数（例如用户从 `art-1` 深链改选并审核 `art-2`），`consumeReviewedArtifact()` 不会清理 `art-1`；`load(false)` 忽略 URL 参数刷新当前项目队列。这一路径修复了上一轮“审核成功但队列不刷新”的问题。
  - 审核失败进入 catch，仅在 URL 无 `artifact` 或 `artifact` 等于本次成果时调用 `load(true)`，不会清理另一条成果的 URL。
- `apps/web/src/views/ReviewsView.vue:181-203`，`consumeReviewedArtifact()`：
  - 先校验 `actionGuard`、当前项目、URL `project` 和 `artifact`。
  - 仅当 `currentArtifact === artifactId` 时调用 `router.replace({ path: "/reviews", query: preservedQuery(project) })`。
  - 不匹配另一条成果参数时返回 `false`，不会清除新参数。
- `apps/web/src/views/ReviewsView.vue:69-74`，`sameReview()`：
  - 检查 `actionGuard.active(token)`、项目 ID、当前选中成果和 `pending` 中是否仍存在该成果。
  - **没有检查路由导航身份或当前 URL 所代表的深链目标。**
- `apps/web/src/views/ReviewsView.vue:205-303`，`load(honorQuery)`：
  - `load(true)` 按 URL 的 `project/artifact` 直接定位目标。
  - `load(false)` 完全忽略 URL `artifact`，加载当前项目队列并默认选中 `queue[0]`。

**P2 缺陷 1：旧审核成功会覆盖新成果深链。**

复现步骤：

1. 打开 `/reviews?project=project-1&artifact=art-1`；
2. 点击同项目队列中的 `art-2`，发起“通过”请求，但让 POST 保持未返回；
3. 在后端尚未返回时，通过路由跳转到 `/reviews?project=project-1&artifact=art-3`，并让 `GET /artifact-versions/art-3` 延迟返回；
4. 此时 URL 已更新为 `art-3`，新深链加载正在等待，旧选中项仍是 `art-2`；
5. 让旧 `art-2` 审核 POST 成功返回。

实际结果：

- `sameReview()` 因 `selected` 仍为 `art-2`、项目未变而通过；
- `consumeReviewedArtifact()` 看到当前 URL 的 `artifact=art-3`，不清理 URL，返回 `false`；
- `decide()` 继续执行 `load(!queryValue("artifact"))`，由于 URL 的 `artifact` 为真，调用 `load(false)`；
- `load(false)` 增加 `pageGuard` token，使正在等待 `art-3` 的新深链加载失效，并加载当前项目队列、选中首项 `art-1`；
- 最终 URL 是 `artifact=art-3`，页面却显示“项目甲成果”（`art-1`）。

独立探针断言：

```text
FAIL: does not let an older review success displace a newer artifact deep link
Expected: "项目甲第三成果"
Received: "项目甲成果"
```

**P2 缺陷 2：旧审核失败会把错误提示带到新成果深链。**

同一时序下，如果旧 `art-2` 审核 POST 失败：

- `sameReview()` 仍通过；
- catch 写入“网络异常，已清除当前页面上的旧数据。”；
- 因为 URL 的 `artifact=art-3` 与失败的 `art-2` 不同，catch 不调用 `load(true)`，也没有阻止新 `art-3` 的加载；
- 新 `art-3` 最终成功显示，但页面保留旧审核失败提示。

独立探针断言：

```text
FAIL: does not leak an older review failure into a newer artifact deep link
页面包含：“网络异常，已清除当前页面上的旧数据。”
```

根因是：新成果路由变化只通过 `watch(route)` 启动新的 `load(true)`，没有使旧审核的 `actionGuard` 失效；`sameReview()` 也没有识别“当前 URL 已经切换到新的深链目标”。因此旧审核请求仍被当作当前有效操作。

### 4.2 R4 P3：重复查询参数完整保留

- `apps/web/src/views/ReviewsView.vue:162-169`，`preservedQuery(project: string): LocationQueryRaw`：
  - 遍历 `route.query`，跳过 `artifact` 和旧 `project`。
  - `Array.isArray(value) ? [...value] : value` 原样保留字符串、数组和 `null`。
  - 数组通过展开复制，保留全部值和原顺序。
  - 写回当前 `project`。
- `apps/web/src/reviews.test.ts:717-766`：`tag=alpha&tag=beta&tag=gamma` 在清理 `artifact` 后仍为相同数组。
- 独立探针 `/private/tmp/ui02-r3-audit/reviews.r3.test.ts` 对 `tag=alpha&tag=beta` 也通过；`from=queue` 和 `project=project-1` 均保留。
- 对 Vue Router 约定：字符串保持字符串，数组保持数组及顺序，`null` 保持 null（由 Router 按无值参数处理），`undefined` 透传后在序列化时按 Vue Router 约定移除；没有发现额外丢弃或重排。

### 4.3 上一轮 R4 修复覆盖

- `apps/web/src/reviews.test.ts:658-715`：从 `art-1` 深链进入后改选并审核 `art-2`，测试断言队列重新加载、`art-2` 消失、页面显示仍在待审核的 `art-1`、URL 保留 `artifact=art-1`。该用例在当前仓库测试中通过，上一轮队列不刷新问题已修复。
- `apps/web/src/reviews.test.ts:717-766`：重复参数测试通过。
- `apps/web/src/reviews.test.ts:768-815`：审核失败时 URL 和选中成果保持不变，测试通过。

## 5. R1/R2/R3 回归审查

| 审查项 | 结果 | 证据 |
| --- | --- | --- |
| R1-01 成片统计分页完整性 | 无回归 | `apps/web/src/api/resources.ts:68-107` 与 R2/R3 一致；R2 分页边界探针 5 项继续通过。 |
| R1-02 审核深链定位 | 无回归 | 按项目/成果 ID 获取与跨页定位测试继续通过；但 R4 新发现的“旧审核成功覆盖新成果深链”见 P2-N1。 |
| R1-03 统计卡布局 | 无回归（自动化范围） | `style.css`、`metricsLayout.test.ts` 未改，全量测试通过；真实浏览器视口仍未验收。 |
| R2-01 项目集合完整性校验 | 无回归 | 页码、各页 total、重复 ID、最终数量等检查未改；`projectsPaging.test.ts` 通过。 |
| R2-02 主动切换项目/URL 历史 | 无回归 | 项目切换测试、前进后退测试、页内/顶栏切换探针继续通过。 |
| R2-03 异步请求有效性 | 部分符合 | `ideas/partial/pending/selected/loading/error/locateError` 继续受 token 保护；R2 的 11 项回归探针全部通过。但 R4 的旧审核请求未在“新成果深链加载中”失效，属于本轮新 P2，不是既有测试回归。 |
| R3 审核成功后的 URL 清理 | 无回归（原路径） | 审核深链目标本身成功后清 `artifact`、保留 `project`/单值参数、刷新后不报错，原测试通过。 |
| R3 旧 notice/审核历史竞态 | 无回归（原路径） | 项目切换清 notice、旧审核历史失败不污染新项目、成功/失败同 guard；R3 的 3 项探针全部通过。 |

## 6. P0 / P1 / P2 / P3 问题清单

### P0

无。

### P1

无。

### P2

1. **P2-N1：旧审核请求可覆盖更晚的新成果深链。**
   - 位置：`apps/web/src/views/ReviewsView.vue:69-74,206-207,318-324,354-359`。
   - 触发：旧审核 POST 未返回时，同一项目跳转到新的 `artifact=art-3` 深链且该深链的读取请求仍在进行；随后旧审核成功返回。
   - 现象：旧 `sameReview()` 通过，`load(false)` 增加新 pageGuard token，使新深链的 `load(true)` 失效；URL 仍为 `art-3`，页面显示队列首项 `art-1`。
   - 影响：用户看到错误成果，当前 URL 与实际内容不一致；旧请求晚于新路由返回时不能满足“不得影响新选中成果”的要求。
   - 最小整改建议：为审核操作记录开始时的路由目标/导航代次，或在路由切到新的 `artifact` 深链时使旧的审核 `actionGuard` 失效（内部 `consumeReviewedArtifact` 的 replace 需要单独标记处理）。至少在 `decide()` 调用 `load()` 前确认当前路由目标仍属于本次操作上下文；发现已被新深链取代时直接返回，不刷新、不覆盖新加载。

### P3

1. **P3-N1：旧审核失败提示会泄漏到已经切到的新成果深链。**
   - 位置：`apps/web/src/views/ReviewsView.vue:324-329`。
   - 触发：与 P2-N1 相同的“旧 POST 在途 + 新 `artifact=art-3` 深链加载中”时序，但旧 POST 失败。
   - 现象：旧 catch 通过 `sameReview()`，写入 `notice`，最终 `art-3` 页面保留“网络异常，已清除当前页面上的旧数据。”。
   - 最小整改建议：catch 在写 `notice` 前使用与 P2-N1 相同的路由目标/导航代次有效性判定，确认旧审核未被新深链取代。
2. **P3-N2：仓库测试未覆盖新深链加载尚未完成时的旧审核返回。**
   - 位置：`apps/web/src/reviews.test.ts:459-572,658-815`。
   - 现有测试覆盖“新深链加载完成后再返回旧审核”和“改选同项目成果后审核”，但没有在 `GET /artifact-versions/art-3` 延迟、旧 POST 延迟的夹缝时序下断言最终选中成果和 notice。建议补充成功/失败两条确定性用例。

## 7. 实际执行的测试命令与真实结果

工作目录：`/Users/mali/Desktop/ai-media-studio/apps/web`。

### 7.1 本轮正式定向测试

```text
$ npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  5 passed (5)
      Tests  60 passed (60)
   Duration  3.03s
exit=0
```

### 7.2 本轮正式全量测试

```text
$ npm test

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  9 passed (9)
      Tests  93 passed (93)
   Duration  3.46s
exit=0
```

### 7.3 类型检查与生产构建

```text
$ npm run build

> ai-media-studio-web@0.0.0 build
> vue-tsc -b && vite build

vite v8.4.4 building client environment for production...
✓ 71 modules transformed.
dist/index.html                   0.47 kB │ gzip:  0.33 kB
dist/assets/index-DpU2cyS_.css   12.26 kB │ gzip:  3.51 kB
dist/assets/index-BJOvmN_o.js   162.32 kB │ gzip: 55.89 kB
✓ built in 129ms
exit=0
```

实施报告中的“5 files, 60 passed”“9 files, 93 passed”和构建通过均已复现；耗时不同属于运行差异。

### 7.4 历史探针回归

- `/private/tmp/ui02-r3-audit/reviews.r3.test.ts`：3 passed。
- `/private/tmp/ui02-r2-audit/reviews.races.test.ts paging.edges.test.ts`：11 passed。

### 7.5 本轮新独立探针

`/private/tmp/ui02-r4-audit/reviews.race.test.ts`：2 tests failed，分别复现：

```text
FAIL: does not let an older review success displace a newer artifact deep link
Expected: "项目甲第三成果"
Received: "项目甲成果"

FAIL: does not leak an older review failure into a newer artifact deep link
页面包含：“网络异常，已清除当前页面上的旧数据。”
```

### 7.6 未执行测试及限制

- 未重跑后端 `pytest`：R4 未改后端，且后端测试依赖临时 PostgreSQL 环境；本轮不做推测。
- 未执行浏览器人工验收：本轮没有浏览器工具，不能宣称真实布局、深链交互或视觉规范已通过浏览器验收。

## 8. 已知残余风险与保护边界

1. **偏移分页合同限制：** 项目列表分页无法识别同 total、无重复 ID 的集合替换；这是已知接口限制，本轮不扩大范围处理。
2. **成片统计性能：** `DashboardView.loadFilmCard()` 仍按项目串行请求素材总数，大项目量下耗时线性增长。
3. **历史测试未重跑：** 后端 pytest 与浏览器人工验收均未在本轮执行，历史结果不能替代本轮实测。
4. **保护边界核对：**
   - `workflow_step_runs.py`、`workflow_leases.py`、`workflow_reaper.py`、相关 API 与 `workflow_locks.py` 的 SHA-256 均与 HEAD 一致；OI-05 未改。
   - `apps/api/app/models/video_task.py` SHA-256 与 HEAD 一致；VideoTask 状态机未改。
   - 无新增数据库迁移，无新增首页汇总 API。
   - `apps/web/src/data/mockStudio.ts` 存在且与 HEAD 一致。
   - 未改 UI-01 `style.css`、设计文档或基础组件。
   - `ai-media-studio-UI-01-02-review.zip`、UI-02 R1/R2/R3/R4 ZIP 和两个截图目录均保留。

## 9. UI-01/UI-02 正式验收关闭建议

**不建议现在正式验收关闭。**

依据：

1. R4 P2 仍有可复现的旧审核请求覆盖新成果深链问题；这是深链交互和异步竞态的核心正确性缺陷，不是单纯视觉或覆盖问题。
2. R4 P3 的重复查询参数修复通过，R1/R2/R3 既有自动化回归和构建通过，但这些不能替代 P2 修复。
3. 浏览器人工验收仍未完成，统计卡布局、真实深链、前进后退、刷新和慢网交互不能标为已验收。

## 10. Git 状态与审查报告影响

- 分支保持 `cursor/oi-05-leases-5ec5`。
- HEAD 保持 `6ee427a28ce32d42590325e01447291b6e603dab`。
- `git diff --cached --name-status` 为空，没有暂存或提交。
- 未执行 `git commit`、`git push`、分支切换、重置或清理。
- 审查前工作区已有 21 个已跟踪修改文件和未跟踪产品/文档/截图文件；全部原样保留。
- 本次审查唯一新增文件：
  `docs/architecture/UI-01-02-R4_FIFTH_AUDIT.md`。
- 临时探针位于 `/private/tmp/ui02-r4-audit/`、`/private/tmp/ui02-r3-audit/` 和 `/private/tmp/ui02-r2-audit/`，不属于项目代码或 Git 变更。

**最终结论：不通过。** 修复 P2-N1、确认 P3-N1 不再泄漏，并完成浏览器人工验收后，再进行下一轮独立审查。
