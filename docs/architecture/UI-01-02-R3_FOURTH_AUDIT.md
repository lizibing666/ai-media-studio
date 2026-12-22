# UI-01 + UI-02 + R1/R2/R3 第四轮独立审查报告

审查日期：2026-12-22（Asia/Shanghai）

审查角色：独立代码审查员。本轮只读实现并运行验证，没有修改项目代码，没有暂存、提交、推送、切换分支或清理工作区。

## 1. 审查对象与完整性

| 项目 | 核对结果 |
| --- | --- |
| 项目路径 | `/Users/mali/Desktop/ai-media-studio` |
| 审查分支 | `cursor/oi-05-leases-5ec5`（与预期一致） |
| 实际 HEAD | `6ee427a28ce32d42590325e01447291b6e603dab`（与预期一致） |
| 最新审查 ZIP | `ai-media-studio-UI-02-R3-review.zip` |
| ZIP 大小 | `145775` bytes（与预期一致） |
| ZIP SHA-256 | `423f45b798eac9d731706288f215a01c75bcf9114c6c7791774fb82f24b6bfbf`（与预期一致） |

审查包校验结果：

- `unzip -t ai-media-studio-UI-02-R3-review.zip`：无错误。
- ZIP 共 40 个文件：39 个 `MANIFEST.txt` 条目和 `MANIFEST.txt` 本身；无缺失条目、无清单外文件。
- `MANIFEST.txt` 的 39 个文件逐项重新计算 SHA-256，全部一致。
- ZIP 与当前工作区逐文件比对：34 个快照文件字节一致；唯一差异是 `docs/architecture/UI-02-R3_IMPLEMENTATION.md`。ZIP 内报告止于打包命令说明，缺少当前工作区第 108-112 行的文件大小、SHA-256、完整性检查与打包说明，符合任务给出的“ZIP 可能缺少最后几行实测值”提醒。
- 本次审查以当前工作区代码为主要依据，同时核对了 ZIP 内快照与实施报告。

R2 到 R3 的实际产品代码变化仅涉及：

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`

另新增 `docs/architecture/UI-02-R3_IMPLEMENTATION.md` 与上一轮审查报告。R3 没有后端代码、分页策略、UI-01 样式或其它页面实现变化。

## 2. R3 两项结论

| 项目 | 结论 | 核心判断 |
| --- | --- | --- |
| R3 P2 审核成功后清理 artifact URL 参数 | **CONDITIONAL PASS** | 审核深链本身的成果后，能仅清除匹配的 `artifact`、保留 `project` 和单个无关查询参数，队列正常刷新；审核失败不清 URL；旧审核请求晚于项目或新成果返回时不会清理新 URL。但从深链页面改选同项目另一条队列成果并审核时，会因 URL 的 `artifact` 与已审核 ID 不同而直接跳过队列刷新，页面保留过期状态。重复查询参数也只保留首个值。 |
| R3 P3 项目切换后的旧 notice | **PASS** | 项目切换立即清空 `notice` 并失效 `reviewGuard`；`openItem()` 成功和失败分支使用同一套身份、项目、选中成果判定；旧项目审核历史失败晚于切换返回时不再写入新项目，当前项目有效提示仍正常显示。 |

## 3. R2 三个问题回归检查

| 项目 | 结论 | 核对结果 |
| --- | --- | --- |
| R2-01 项目分页漂移 | **无回归** | `resources.ts` 与 R2 快照字节一致，`takeProjectPage()` 的页码、total、重复 ID 检查和 `listAllProjects()` 的最终数量检查仍存在；正式测试与独立分页边界探针通过。 |
| R2-02 深链与主动切换项目 | **无回归** | 首次深链定位、页内/顶栏切换、URL 项目同步与 `artifact` 清理、浏览器前进后退测试全部通过；R3 新增的 `reviewGuard` 失效与 notice 清理未破坏该路径。 |
| R2-03 异步请求竞态 | **无回归** | `ideas`、`partial`、`pending`、`selected`、`loading`、`error`、`locateError` 仍只在对应 token 有效时提交；上一轮三个旧探针及 R2 的 8 个补充竞态/边界探针均通过。 |

## 4. 关键代码证据

### 4.1 R3 P2：审核成功后的 URL 清理

- `apps/web/src/views/ReviewsView.vue:162-171`，`preservedQuery(project)`：
  - 丢弃旧的 `artifact`、`project` 键。
  - 保留其它字符串查询参数，并把当前项目写回 `project`。
  - 对数组型查询参数只取 `value[0]`，因此重复同名参数只保留第一个值。
- `apps/web/src/views/ReviewsView.vue:182-204`，`consumeReviewedArtifact(token, project, artifactId)`：
  - 先检查 `actionGuard` 和当前项目，再检查 URL `project`、`artifact` 是否已被新目标替换。
  - 仅当 `currentArtifact === artifactId` 时调用
    `router.replace({ path: "/reviews", query: preservedQuery(project) })`。
  - `router.replace` 后再次检查 actionGuard 与项目；若等待期间项目切换且旧 replace 落回旧项目，会尝试把查询改回当前项目。
  - `currentArtifact` 非空且不等于已审核 ID 时返回 `false`，不会清除新成果参数。
  - `currentArtifact` 为空时返回 `true`，允许后续队列刷新。
- `apps/web/src/views/ReviewsView.vue:307-332`，`decide()`：
  - `reviewArtifact()` 成功后，先执行 `sameReview()`，再执行 `consumeReviewedArtifact()`。
  - `consumeReviewedArtifact()` 返回 `true` 后调用 `load(true)` 刷新队列。
  - 失败分支不调用 `consumeReviewedArtifact()`，因此不会清理 URL；失败提示仍写入 `notice` 并重新加载当前目标。
- `apps/web/src/views/ReviewsView.vue:206-305`，`load()`：
  - 从 URL 读取项目与成果，直接按 ID 获取并校验，仍保留 R2 深链定位逻辑。
  - 审核成功清掉 `artifact` 后，刷新页面走无 `artifact` 的队列加载路径，不再触发“不是待审核状态”错误。
- `apps/web/src/reviews.test.ts:400-457`：覆盖深链成果审核成功、清除 `artifact`、保留 `project`/`from=queue`、队列切换到剩余成果，以及按清理后的 URL 重新挂载。
- `apps/web/src/reviews.test.ts:459-572`：覆盖旧审核成功晚于项目切换、晚于新成果深链返回时不得清理新 URL。

发现的关键缺口：

- 在 `ReviewsView.vue:187,322-324`，若用户从深链 `artifact=art-1` 进入后，在队列里改选并审核同项目的 `art-2`，URL 仍保留 `art-1`。`consumeReviewedArtifact()` 正确决定不清除不匹配的 `art-1`，但返回 `false`，`decide()` 随即 `return`，跳过 `load(true)`。审核 POST 已成功，页面却不刷新，`art-2` 仍以旧的 `submitted` 状态留在列表和详情中。

### 4.2 R3 P3：旧 notice 与审核历史 guard

- `ReviewsView.vue:85-89`，`sameOpenItem(token, project, artifactId)` 同时检查：
  - `reviewGuard.active(token)`
  - `project === projectId.value`
  - `selected.value?.id === artifactId`
- `ReviewsView.vue:91-106`，`openItem()`：
  - 成功分支和 catch 分支均使用 `sameOpenItem(token, project, item.id)`。
  - 旧项目或旧选中成果的 `listReviews` 失败不会再写入 `reviews` 或 `notice`。
- `ReviewsView.vue:337-352`，`watch(projectId)`：
  - 项目变化时立即执行 `actionGuard.invalidate()`、`reviewGuard.invalidate()`。
  - 清空 `selected`、`reviews`、`pending`、`comment` 和 `notice`。
- `ReviewsView.vue:307-332`，`decide()` 的 catch 使用 `sameReview()`，不会在项目或选中成果已变化时写入旧失败提示。
- `apps/web/src/reviews.test.ts:574-615`：旧项目 `listReviews` 在切换项目后 reject，新项目页面不含“网络异常，已清除当前页面上的旧数据。”。
- `apps/web/src/reviews.test.ts:617-658`：项目甲产生“要求修改时必须填写意见。”后切到项目乙，旧提示被清除。

### 4.3 R3 异步状态回归

- `ReviewsView.vue:108-159`：`loadProjectQueue()`、`listAllIdeasFrom()`、`failLocate()` 继续在每个 `await` 后检查 `pageGuard`。
- `ReviewsView.vue:273-303`：`ideas`、`partial`、`pending` 只在 loaded 且 token/项目有效时提交；catch 与 finally 同样先检查 token。
- R3 新增的 `reviewGuard.invalidate()` 和 `sameOpenItem()` 补上了上一轮唯一的审核历史 catch 缺口；没有发现其它绕过 guard 写入 `notice` 的路径。

## 5. 实际执行的测试及原始结果

工作目录：`/Users/mali/Desktop/ai-media-studio/apps/web`。

### 5.1 本轮正式定向测试

```text
$ npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  5 passed (5)
      Tests  57 passed (57)
   Duration  2.89s
exit=0
```

### 5.2 本轮正式全量测试

```text
$ npm test

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  9 passed (9)
      Tests  90 passed (90)
   Duration  3.56s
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
dist/assets/index-2hJJeMYk.js   162.30 kB │ gzip: 55.88 kB
✓ built in 137ms
exit=0
```

实施报告中的“5 files, 57 passed”“9 files, 90 passed”和构建通过均已复现；耗时与历史报告略有差异。

### 5.4 上一轮/R2 同型探针回归

在当前工作区重新运行上一轮保留在 `/private/tmp/ui02-r2-audit/` 的探针：

```text
$ vitest run --root /private/tmp/ui02-r2-audit reviews.races.test.ts paging.edges.test.ts

 Test Files  2 passed (2)
      Tests  11 passed (11)
exit=0
```

这 11 项包含上一轮曾失败的旧审核历史失败提示、校验 notice 跨项目残留、深链成果审核后误导性错误，以及快速三项目切换、初始项目与深链项目不同、旧队列失败返回、分页边界等场景。上一轮报告的全部已知复现均已关闭。

### 5.5 本轮独立补充探针

审查员在 `/private/tmp/ui02-r3-audit/` 新增临时 Vitest 探针，未写入项目工作区。结果：

```text
FAIL: refreshes the queue after reviewing another item selected from a deep-link page
AssertionError: expected 1 to be greater than 1
  -> ideaListCalls 未增加，证实审核成功但没有重新加载队列

FAIL: preserves repeated unrelated query parameters when consuming artifact
AssertionError: expected 'alpha' to deeply equal [ 'alpha', 'beta' ]
  -> ?from=queue&tag=alpha&tag=beta 清理后只剩 tag=alpha

PASS: keeps the artifact query when the review request fails
  -> POST 409 后 URL 仍为 project=project-1&artifact=art-1&from=queue
```

### 5.6 未执行项

- 未重跑后端 `pytest`。R3 没有后端代码变化，后端测试仍依赖临时 PostgreSQL 环境；本轮只做静态界面对照，不将历史后端结果算作本轮结果。
- 未执行真实浏览器人工验收；本轮不将实际布局和真实浏览器交互判定为通过。

## 6. 新发现的 P0 / P1 / P2 / P3

### P0

无。

### P1

无。

### P2

1. **深链页面改选另一条队列成果并审核成功后未刷新队列（P2-N1）。**
   - 位置：`apps/web/src/views/ReviewsView.vue:182-204,307-324`。
   - 触发：
     1. 打开 `/reviews?project=project-1&artifact=art-1`；
     2. 在左侧队列点击同项目的 `art-2`；
     3. 对 `art-2` 执行“通过”或“要求修改”并成功。
   - 现象：`consumeReviewedArtifact()` 检测到 URL 仍是 `art-1`、不等于已审核的 `art-2`，按设计不清除 `art-1`，但返回 `false`；`decide()` 直接返回，未调用 `load(true)`。审核请求已成功，页面仍显示旧的 `art-2` 待审核列表和详情，随后再次点击会进入失败路径。
   - 影响：成功操作无刷新、状态陈旧，用户可能重复提交或误认为审核失败。
   - 最小整改建议：拆分“URL 是否可清理”和“成功后是否刷新队列”两个判断。仅在 URL 指向另一新目标时不清理 URL，但审核成功后仍应按当前/最新项目刷新当前队列或重新读取当前选中成果，不能因无需清理 URL 而跳过刷新。

### P3

1. **`preservedQuery()` 会丢失重复无关查询参数的后续值。**
   - 位置：`apps/web/src/views/ReviewsView.vue:162-171`。
   - `route.query` 为数组时只保留 `value[0]`；例如 `?from=queue&tag=alpha&tag=beta` 清理 `artifact` 后只剩 `tag=alpha`。值类型为 `null`/空字符串的无关参数也会被丢弃。
   - 影响：通常应用生成的链接只有单值查询参数时不受影响，但无法满足“保留无关查询参数”的完整语义。
   - 最小整改建议：除 `artifact`/`project` 外直接克隆原始查询值数组，保留全部值和合法的 `null` 参数。
2. **R3 新增测试未覆盖上述两条路径。**
   - `reviews.test.ts:400-572` 覆盖了 URL 清理和旧成功请求，但未覆盖“深链后改选另一成果再审核”和“重复查询参数”。
   - 建议为这两个用户/协议边界补充确定性回归测试，同时可补充审核失败保持 URL 的用例（本次独立探针已验证实现正确）。

## 7. 已知残余风险

1. **偏移分页合同限制：** 当前项目列表仍只能通过页码、total、重复 ID 和最终数量识别漂移；若分页期间发生同总数、无重复 ID 的集合替换，客户端无法判断。该限制已按要求记录，不扩展本轮后端范围。
2. **成片统计性能：** `DashboardView.loadFilmCard()` 仍逐项目串行请求素材总数，项目数很大时请求耗时随项目数线性增长。
3. **深链加载完整性：** `loadProjectQueue()` 的选题/成果分页仍未像项目分页一样逐页校验 total 和重复 ID；目标成果本身按 ID 获取并可补入队列，因此初始深链目标不受影响，但非目标队列可能出现不完整而不报错。该项为既有实现范围，未在 R3 扩大。

## 8. 浏览器人工验收待办

以下事项本轮未执行，仍待真实浏览器验收：

1. 工作台四张统计卡、执行控制台三张统计卡的实际列数、铺满、换行、对齐和溢出。
2. 900px 断点及前后临界宽度的单列规则。
3. 顶栏项目选择器与审核页内选择器在真实浏览器中的同步行为。
4. 深链的刷新、前进/后退、切换项目及 URL 查询参数保留。
5. 从深链进入后改选另一条队列成果并审核的完整刷新流程。
6. 慢网/断网时旧项目提示、loading、notice 和队列切换是否无闪烁或串项目。
7. UI-01 蓝黑视觉规范、焦点环、弹窗层级和既有页面视觉回归。

## 9. Git 状态及工作区是否被修改

- 分支保持 `cursor/oi-05-leases-5ec5`。
- HEAD 保持 `6ee427a28ce32d42590325e01447291b6e603dab`。
- `git diff --cached --name-status` 为空，没有暂存或提交。
- 没有执行 `git commit`、`git push`、分支切换、重置或清理命令。
- 审查开始前工作区已有 21 个已跟踪修改文件和多项未跟踪产品/文档/截图文件；本轮全部保留，没有覆盖或清理。
- `ai-media-studio-UI-01-02-review.zip`、UI-02 R1/R2/R3 ZIP 和两个截图目录均保持存在，未被 Git 跟踪或暂存。
- 本次审查唯一新增的项目文件是：
  `docs/architecture/UI-01-02-R3_FOURTH_AUDIT.md`。
- 临时复现探针位于 `/private/tmp/ui02-r3-audit/` 和 `/private/tmp/ui02-r2-audit/`，不属于项目代码或 Git 变更。

## 10. 最终结论

**有条件通过。**

R3 的主要目标已经实现：

- 直接审核深链目标成果成功后，会清除匹配的 `artifact` 参数、保留 `project` 和单个无关参数，刷新后不再出现误导性错误；
- 审核失败不会错误清理 URL；
- 旧项目 notice 与审核历史失败不再污染新项目；
- 上一轮全部已知探针已关闭，R2-01/R2-02/R2-03 无回归，正式测试与构建均通过。

仍存在一个可复现的 P2 流程缺口（深链页面改选另一队列成果审核成功后不刷新队列）和一个 P3 查询参数边界（重复参数只保留首个值），因此不能无条件签收。建议完成以下条件后最终通过：

1. 修复 P2-N1：审核成功后始终刷新当前队列/成果状态；URL 清理仍只在 `artifact` 对应本次已审核成果时执行。
2. 修复 P3-N1：完整保留无关查询参数的值数组。
3. 完成第 8 节真实浏览器人工验收。
