# UI-02-R5 第五轮审查后定点独立复核

审查日期：2026-12-22（Asia/Shanghai）

审查方式：针对 R4 第五轮审查发现的“旧审核请求干扰新成果深链”问题做定点复核，不重新审查完整 UI-01/UI-02。除新增本报告外，没有修改代码或文档，没有提交、推送、暂存、切换分支或清理工作区。

## 1. 审查对象与 ZIP 完整性

| 项目 | 核对结果 |
| --- | --- |
| 项目路径 | `/Users/mali/Desktop/ai-media-studio` |
| 审查分支 | `cursor/oi-05-leases-5ec5`（与预期一致） |
| 实际 HEAD | `6ee427a28ce32d42590325e01447291b6e603dab`（与预期一致） |
| 审查 ZIP | `ai-media-studio-UI-02-R5-review.zip` |
| ZIP SHA-256 | `3d1efaf3c5832ee7141591bf2d03c85d9b266e43fdb445f1c1e7ca2a1a12940a`（与预期一致） |

完整性检查：

- `unzip -t ai-media-studio-UI-02-R5-review.zip`：无错误。
- ZIP 共 44 个文件：43 个 `MANIFEST.txt` 条目和 `MANIFEST.txt` 本身；无缺失、无清单外文件。
- `MANIFEST.txt` 的 43 项逐文件重算 SHA-256，全部一致。
- ZIP 与当前工作区逐文件比对：39 个快照文件中，38 个字节一致；唯一差异是 `docs/architecture/UI-02-R5_IMPLEMENTATION.md` 末尾实测值行（ZIP 打包时尚未写入），与任务说明一致。
- 所有 R5 代码与测试文件在 ZIP 和工作区之间字节一致。因此以下实现核对以 ZIP 代码为准，测试运行时使用与 ZIP 一致的当前工作区对应文件。

R4 到 R5 的代码变化仅涉及：

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`

R5 没有后端、数据库迁移、UI-01 样式、Dashboard、VideoTask 或 OI-05 代码变化。

## 2. 定点复核结论

| 场景 | 结论 | 摘要 |
| --- | --- | --- |
| A 旧审核成功，新深链加载中 | **PASS** | 外部路由变化时旧审核的 `actionGuard` 被立即失效；旧审核成功不再调用 `load(false)`，只登记队列陈旧标记。新 `art-3` 加载完成后安静刷新队列，`art-3` 保持选中，旧成功不会覆盖 selected/loading/error/notice/locateError，已审核的 `art-1` 从队列移除。 |
| B 旧审核失败，新深链加载中 | **PASS** | 外部路由变化时旧审核已失效，旧失败 catch 直接返回，不写 `notice` 或其它页面错误；新的 `art-3` 深链正常完成并保持选中。 |
| C R4 两项回归 | **PASS** | 从 `art-1` 深链改选并审核 `art-2` 后队列仍正常刷新；清理匹配的 `artifact` 时，重复查询参数的全部值和顺序、`project` 及其它参数均保留；审核失败保持 URL 不变。 |

## 3. 场景 A：旧审核成功，新深链加载中

### 3.1 代码路径

- `apps/web/src/views/ReviewsView.vue:400-410`，`watch(route.query.project|artifact)`：
  - 外部查询参数变化时，如果 `suppressActionInvalidate` 为 false，立即执行 `actionGuard.invalidate()`、`busy=false`、`notice=""`。
  - 然后调用 `load(true)` 启动新深链加载。
- `apps/web/src/views/ReviewsView.vue:210-238`，`consumeReviewedArtifact()`：
  - 审核页自己清理已消费 `artifact` 时，仅在 `router.replace` 与 `nextTick` 窗口设置 `suppressActionInvalidate=true`，避免内部 URL 更新把当前审核操作误判为外部导航。
  - 这是框架 flush 处理，不是定时器或固定延迟。
- `apps/web/src/views/ReviewsView.vue:346-378`，`decide()`：
  - 审核 POST 返回后先检查 `sameReview()`；如果外部路由已使旧审核失效，不再执行 `load(false)`。
  - 只要当前仍是同一项目，就调用 `requestQueueRefresh()` 记录队列陈旧，不写页面状态。
- `apps/web/src/views/ReviewsView.vue:162-179`，`requestQueueRefresh()` / `refreshQueueQuietly()`：
  - `loading=true` 时只设置 `queueStale=true`，等待当前新深链加载结束。
  - 新加载 finally 释放 loading 后，才调用 `refreshQueueQuietly()`。
  - 安静刷新使用独立 `queueGuard`，只更新 `ideas`、`partial`、`pending`；不改 `selected`、`loading`、`error`、`notice`、`locateError`。
  - 每次安静的队列请求后均检查 `queueGuard`、`loading`、`pageEpoch` 和项目 ID，旧刷新结果不能覆盖新页面状态。
- `apps/web/src/views/ReviewsView.vue:240-244,331-342`：
  - 新 `load()` 递增 `pageGuard`、更新 `pageEpoch`、失效 `queueGuard` 和 `reviewGuard`。
  - 新深链加载的 token 始终有效，不会被旧审核请求抬高页面序号。

### 3.2 测试证据

仓库新增测试：

- `apps/web/src/reviews.test.ts:810-874`，用例名
  `does not let an older review success displace a newer artifact deep link`。
- 使用两个可控 deferred Promise：
  - `GET /artifact-versions/art-3` 暂不返回，证明 `art-3` 已进入加载态；
  - 旧 `art-1` 审核 POST 随后成功；
  - 最后释放 `art-3`。
- 断言：`art-3` 最终保持选中，页面不出现 `art-1`，待审核队列中不再包含已审核的 `art-1`。

独立探针：

- `/private/tmp/ui02-r4-audit/reviews.race.test.ts` 中原先失败的“旧审核成功覆盖新深链”用例，在 R5 代码上转为通过。
- `/private/tmp/ui02-r5-audit/reviews.targeted.test.ts` 按 A 场景使用 `art-1` 审核和 `art-3` 深链，额外断言：
  - 旧审核成功后、`art-3` 未返回期间，页面仍处于“正在读取服务器数据。”加载态；
  - 没有 `.notice.alert`、`error`、`locateError` 或旧审核提示；
  - 没有提前显示旧成果详情；
  - `art-3` 返回后页面显示“项目甲第三成果”，队列不再包含“项目甲成果”；
  - 没有使用 `setTimeout`、`setInterval` 或固定等待。

结论：**PASS**。

## 4. 场景 B：旧审核失败，新深链加载中

### 4.1 代码路径

- 外部路由变化时 `actionGuard.invalidate()` 已在场景 A 所述位置执行。
- `ReviewsView.vue:370-375`，`decide()` 的 catch：
  - 先检查 `sameReview(token, project, item.id)`；
  - 旧审核已失效时直接返回，不写 `notice`，不调用 `load(true)`，不触碰 `error` 或 `locateError`。
- 新 `art-3` 的 `load(true)` 仍以自身 `pageGuard` token 控制 `selected`、`loading`、`error`、`locateError`。

### 4.2 测试证据

仓库新增测试：

- `apps/web/src/reviews.test.ts:876-914`，用例名
  `does not leak an older review failure into a newer artifact deep link`。
- 使用受控 Promise 让旧审核失败和新 `art-3` 加载交错；断言旧错误不出现，`art-3` 最终正常选中，页面没有 `.notice.alert`。

独立探针：

- `/private/tmp/ui02-r4-audit/reviews.race.test.ts` 中原先失败的旧审核失败污染用例，在 R5 代码上通过。
- `/private/tmp/ui02-r5-audit/reviews.targeted.test.ts` 按 B 场景断言：旧 POST 失败后，新页面仍保持 loading，不出现旧错误；`art-3` 完成后正常显示且无任何错误提示。

结论：**PASS**。

## 5. 场景 C：R4 回归

### 5.1 从深链改选另一成果并审核后仍刷新队列

- `apps/web/src/views/ReviewsView.vue:358-369`：
  - 审核 POST 成功后执行 `sameReview()` 与 `consumeReviewedArtifact()`。
  - `consumeReviewedArtifact()` 只在 URL 的 `artifact` 与本次已审核 ID 匹配时清理 URL。
  - 从 `art-1` 深链改选 `art-2` 并审核时，不清理 `art-1`；随后 `load(!queryValue("artifact"))` 以 `load(false)` 刷新当前项目队列，不再被仍存在的 `art-1` 参数覆盖所选成果。
- 仓库测试：`apps/web/src/reviews.test.ts:658-715`。
  - 断言队列请求次数增加；
  - `art-2` 从待审核队列和详情中消失；
  - `art-1` 仍是待审核并保留在 URL 中；
  - 页面最终显示仍待审核的 `art-1`，没有误把 `art-1` 当成已审核成果。

### 5.2 重复查询参数完整保留

- `apps/web/src/views/ReviewsView.vue:191-200`，`preservedQuery()`：
  - 使用 `LocationQueryRaw`；
  - 仅排除 `artifact` 和旧 `project`；
  - 数组用 `[...value]` 复制，保留所有值及原顺序；
  - 字符串、`null` 原样保留；
  - 重新写入当前 `project`。
- 仓库测试：`apps/web/src/reviews.test.ts:717-766`。
  - `artifact=art-1&tag=alpha&tag=beta&tag=gamma` 清理后，`tag` 仍为 `["alpha","beta","gamma"]`；
  - `project=project-1` 保留，`artifact` 被移除。
- 独立探针：`/private/tmp/ui02-r3-audit/reviews.r3.test.ts` 的重复参数断言通过；`from=queue` 等其它参数保留。

### 5.3 审核失败保持 URL 和待审核状态

- 仓库测试：`apps/web/src/reviews.test.ts:768-807`。
  - `art-2` 审核失败时，URL 仍保持 `project=project-1&artifact=art-1&tag=alpha&tag=beta`；
  - `art-2` 仍留在队列和详情中；
  - 重复查询参数和 `project` 不丢失。
- 独立探针 `/private/tmp/ui02-r3-audit/reviews.r3.test.ts` 的失败保持 URL 用例也通过。

结论：C 组三项均 **PASS**。

## 6. 实际执行的测试与真实结果

工作目录：`/Users/mali/Desktop/ai-media-studio/apps/web`。

### 6.1 本轮正式定向测试

```text
$ npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  5 passed (5)
      Tests  62 passed (62)
   Duration  3.10s
exit=0
```

### 6.2 本轮正式全量测试

```text
$ npm test

 RUN  v5.1.2 /Users/mali/Desktop/ai-media-studio/apps/web

 Test Files  9 passed (9)
      Tests  95 passed (95)
   Duration  3.53s
exit=0
```

### 6.3 类型检查与生产构建

```text
$ npm run build

> ai-media-studio-web@0.0.0 build
> vue-tsc -b && vite build

vite v8.4.4 building client environment for production...
✓ 71 modules transformed.
dist/index.html                   0.47 kB │ gzip:  0.33 kB
dist/assets/index-DpU2cyS_.css   12.26 kB │ gzip:  3.51 kB
dist/assets/index-Q16_cq5J.js   162.76 kB │ gzip: 56.04 kB
✓ built in 133ms
exit=0
```

### 6.4 定点独立探针

```text
/private/tmp/ui02-r4-audit/reviews.race.test.ts
 Test Files  1 passed (1)
      Tests  2 passed (2)

/private/tmp/ui02-r5-audit/reviews.targeted.test.ts
 Test Files  1 passed (1)
      Tests  2 passed (2)

/private/tmp/ui02-r3-audit/reviews.r3.test.ts
 Test Files  1 passed (1)
      Tests  3 passed (3)
```

上述三个独立探针分别覆盖：

- R4 曾失败的两个旧审核竞态场景；
- 严格按 R5 场景 A/B 构造并在加载态检查全部页面状态；
- 场景 C 的改选刷新、重复参数、失败保持 URL。

### 6.5 未执行项

- 未重跑后端 `pytest`：R5 未修改后端，且该检查不属于本轮定点范围。
- 未执行真实浏览器人工验收：本轮只运行 jsdom/Vitest 与构建，不将真实布局或浏览器交互判定为已验收。

## 7. P0 / P1 / P2 与残余风险

### P0

无。

### P1

无。

### P2

无。

本轮 A/B/C 三组全部 PASS，未发现需要阻断 UI-02-R5 的 P0/P1/P2。

非阻断说明：

- 已知偏移分页接口限制（同 total、无重复 ID 的集合替换无法识别）不在本轮范围，仍作为历史残余风险记录。
- 成片统计的逐项目串行素材请求属于历史性能限制，R5 未改动。
- R5 新增 `refreshQueueQuietly()` 的成功路径已被 A 场景覆盖；安静刷新自身发生 API 失败时的提示策略不在本轮定点场景内，未作推测。

## 8. 是否建议进入 UI-01/UI-02 最终浏览器验收

**建议进入最终浏览器人工验收。**

理由：

1. R5 定点复核的 A、B、C 三组均 PASS；
2. 未发现新的 P0/P1/P2；
3. 正式定向测试、前端全量测试、类型检查与生产构建均通过；
4. 旧审核成功/失败与新深链加载交错时，新深链目标、页面状态与队列刷新行为均已通过可控 Promise 探针验证。

该建议仅表示代码级定点复核通过，不代替最终浏览器验收。仍待人工验收的内容包括：

- 工作台四张、执行控制台三张统计卡在不同视口的实际布局；
- 900px 单列断点及边界宽度；
- 深链刷新、前进/后退、顶栏与页内项目切换；
- 慢网下旧审核与新深链交错的真实浏览器表现；
- UI-01 蓝黑视觉规范与基础组件视觉回归。

## 9. Git 状态与工作区影响

- 分支保持 `cursor/oi-05-leases-5ec5`。
- HEAD 保持 `6ee427a28ce32d42590325e01447291b6e603dab`。
- `git diff --cached --name-status` 为空，没有暂存或提交。
- 未执行 `git commit`、`git push`、分支切换、重置或清理。
- 审查前工作区的既有已跟踪修改、未跟踪文件、截图目录和历史 ZIP 全部保留。
- 本轮唯一新增项目文件：
  `docs/architecture/UI-02-R5_TARGETED_REVIEW.md`。
- 临时探针位于 `/private/tmp/ui02-r5-audit/`、`/private/tmp/ui02-r4-audit/` 和 `/private/tmp/ui02-r3-audit/`，不属于项目代码或 Git 变更。

**定点复核最终结论：通过；建议进入 UI-01/UI-02 最终浏览器验收。**
