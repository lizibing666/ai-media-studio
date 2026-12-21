# 6D-3C 前端过期响应修复报告

日期：2026-12-18。改动在工作区，没有提交。HEAD 仍是 `b93bdc2d025fc1430401fe3a5aeb88ba06ca1d43`。没有改后端、迁移或 `workflow_locks.py`。

## 修复前

提交里的 `loadSerial` 只包住了一部分列表加载，而且有的写入发生在检查之前。

- 工作流列表没有代际。状态筛选或项目切换后，晚返回的旧列表会覆盖新结果，`finally` 也会把新请求的 loading 关掉。
- 成果页在 `await listArtifacts()` 之后直接写 `items`。切换项目或选题后，旧列表仍能写回来。审核记录在检查当前成果之前就写入。
- 工作台的 `scanProject` 在调用方检查代际之前，已经写入待审核数、部分统计和最近成果。
- 选题详情在 `await getIdea()` 之后直接写入。旧详情的失败分支还会把新选题清掉。
- 项目已经切换时，保存、提交审核和归档仍可能拿着上一个实体的 id。加载中的整页遮罩挡住了一部分点击，选题切换和成果切换本身并不进入整页 loading。

## 修法

新增 `apps/web/src/state/requestGuard.ts`。组件建立时登记一个代际，卸载时作废。每个数据归属用自己的守卫，而不是每个函数各放一个计数器。

- 页面加载用一个守卫：项目列表、实例列表、工作流列表。
- 当前实体再用一个守卫：选题详情、成果列表、审核记录。新的页面加载会先作废实体守卫。
- 写入、错误和 `finally` 里的 loading 都先看这次请求是否仍是最新一代，以及组件是否还在。
- 切换项目时清掉不属于新项目的选中实体。同一项目的刷新不先把正确列表抹掉。
- 保存、提交、归档和节点操作在点击时记下实体 id。返回后如果项目、选题或选中项已经变了，不再把这次失败写进新页面，也不再发一次会盖住新加载的刷新。

执行控制台原来已有序号。这次改成同一守卫，并在切换实例时先放下旧的执行对象。节点操作使用点击时的 run id 和实例 id。

## 修改的文件

- `apps/web/src/state/requestGuard.ts`（新）
- `apps/web/src/state/projects.ts`：测试用来重置单例项目状态，避免用例互相留下 `projectId`
- `apps/web/src/views/DashboardView.vue`
- `apps/web/src/views/ArtifactsView.vue`
- `apps/web/src/views/IdeasView.vue`
- `apps/web/src/views/WorkflowListView.vue`
- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/views/AssetsView.vue`
- `apps/web/src/views/WorkflowConsoleView.vue`
- `apps/web/src/views/SettingsView.vue`
- `apps/web/src/staleResponse.test.ts`（新）
- `apps/web/src/workflowConsole.test.ts`：用例结束后卸载已挂载的应用，避免上一页的项目监听打到下一个用例的 `fetch`

后端接口没有改。

## 本次测试

在 `apps/web` 实际运行：

- `npm test`：3 个文件，20 passed。
- `npm run build`：`vue-tsc -b && vite build` 通过。产物 `dist/assets/index-BGsLjQem.js`、`dist/assets/index-DaPjuXAP.css`。`dist/` 被忽略。

`staleResponse.test.ts` 用推迟解决的 Promise 控制返回顺序，不依赖网速。覆盖：

1. 旧项目成果晚于新项目成果返回。
2. 旧项目请求失败晚于新项目成功。
3. 旧选题详情晚于新选题详情返回，保存请求打到新选中的选题。
4. 旧成果列表晚于新成果列表返回。
5. 旧请求结束后，新请求的“正在读取服务器数据”仍在。
6. 组件卸载后旧请求返回，不写入新结果。另有一个直接卸载探针，确认守卫作废后不再改状态。
7. 工作流列表在项目切换后，旧列表不覆盖新列表。列表接口仍不按项目过滤，切换只是重新读取并丢掉过期响应。
8. 选题保存不使用已经过期的选题。切换后、新详情返回前，保存按钮不出现。

没有跑后端 pytest，没有打开浏览器。审核中心、素材页、执行控制台和设置页已经接上守卫，但没有各自的迟到响应用例。移动布局没有复验。OI-41 因此保持部分解决。

## 修订前的测试数字

6D-3C 实施报告和修订前验收报告里的 `npm test` 12 passed，是更早的一次运行。不能和这次的 20 passed 相加，也不能写成同一次。
