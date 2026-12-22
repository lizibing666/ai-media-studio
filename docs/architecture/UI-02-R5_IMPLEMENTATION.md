# UI-02-R5 实现报告

状态：已实现，等待独立审查。未提交，未 push，未切换分支。

基线：

- 路径：`/Users/mali/Desktop/ai-media-studio`
- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 依据：`docs/architecture/UI-01-02-R4_FIFTH_AUDIT.md`

本轮只修复第五轮审查中的旧审核请求干扰新深链问题，以及随之出现的旧错误提示污染。没有改分页策略，没有后端改造，没有数据库迁移。

## 1. 竞态根因和修复策略

根因：

- 同一项目内跳转到新的 `artifact` 深链时，只启动了新的 `load(true)`，没有让进行中的旧审核操作失效。
- 新深链加载尚未完成时，旧选中成果仍是审核目标，`sameReview()` 会通过。
- 旧审核成功随后调用 `load(false)`，抬高新的页面请求序号，使 `art-3` 加载失效；URL 已是 `art-3`，页面却回到队列中的其它成果。
- 旧审核失败仍能通过 `sameReview()`，把错误提示写到新页面。

修复：

- 外部路由的 `project` / `artifact` 一旦变化，立即失效 `actionGuard`，并清掉旧 `notice`。旧审核成功或失败都不再拥有页面状态写入权。
- 审核成功后若页面已被新深链取代，不再调用 `load(false)` 或任何会抬高页面请求序号的加载。
- 后端审核结果仍然生效。若当前仍是同一项目，只标记队列需要刷新，并在当前深链加载结束后用独立的安静刷新更新队列；该刷新不改 `selected`、`loading`、`error`、`notice`、`locateError`。
- 审核页自己清理已消费 `artifact` 时，不把这次内部路由更新当成新的用户导航，避免误伤 R3/R4 的成功刷新。
- 没有使用延迟、定时器或固定等待时间。

## 2. 修改文件

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`
- `docs/architecture/UI-02-R5_IMPLEMENTATION.md`（本报告）

未改 OI-05 租约/心跳/回收器/步骤执行实现，未改 VideoTask 状态机，未删除 `mockStudio`，未改 UI-01 设计规范，未改分页策略和后端 API。`.cursor-ui01-visual/`、`.cursor-ui02-visual/` 以及既有审查 ZIP 均保留。

## 3. 测试结果

工作目录：`apps/web`。时间：2026-12-22 14:04（UTC+8）。

定向测试：

```text
npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

Test Files  5 passed (5)
Tests  62 passed (62)
Duration  3.13s
```

前端全量：

```text
npm test

Test Files  9 passed (9)
Tests  95 passed (95)
Duration  3.43s
```

类型检查与生产构建：

```text
npm run build
# vue-tsc -b && vite build
✓ 71 modules transformed.
✓ built in 131ms
exit=0
```

本轮新增覆盖，全部使用可控 Promise 构造请求顺序：

- 旧审核 POST 成功在途时打开 `art-3` 深链：`art-3` 最终保持选中，旧请求不能覆盖页面，队列不再保留已审核的 `art-1`
- 旧审核 POST 失败在途时打开 `art-3` 深链：`art-3` 最终保持选中，旧错误提示不出现
- 既有 R4 两项继续通过：深链进入后改选并审核另一条成果仍刷新队列；重复 query 参数全部保留且顺序不变

本轮没有执行浏览器人工验收。

## 4. 分支、HEAD、工作区状态

- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 工作区保留全部既有未提交修改，并新增本报告

## 5. 未处理事项

- 未执行浏览器人工验收
- 未重跑后端 pytest
- 项目分页漂移检测仍受偏移分页合同限制
- 成片统计仍按项目串行请求素材总数

## 6. 新的 P0 / P1 / P2

无新的 P0 / P1 / P2。

## 7. 审查 ZIP

- 路径：`/Users/mali/Desktop/ai-media-studio/ai-media-studio-UI-02-R5-review.zip`
- 排除：`.cursor-ui01-visual/`、`.cursor-ui02-visual/`、`.env`、密钥、数据库、`node_modules`、历史 ZIP
- 既有 ZIP 保留：`ai-media-studio-UI-01-02-review.zip`、`ai-media-studio-UI-02-R1-review.zip`、`ai-media-studio-UI-02-R2-review.zip`、`ai-media-studio-UI-02-R3-review.zip`、`ai-media-studio-UI-02-R4-review.zip`

复现命令：

```bash
zsh /tmp/ui02-r5-review-stage/PACK_COMMAND.txt
```

完整性：`MANIFEST.txt` 与 ZIP 内文件逐项 SHA-256 一致，`unzip -t` 无错误。

- 文件大小：`177920` bytes
- SHA-256：`3d1efaf3c5832ee7141591bf2d03c85d9b266e43fdb445f1c1e7ca2a1a12940a`
- 完整性检查：`unzip -t` 通过；清单 43 项与 ZIP 成员一致，无缺失、无多余、无哈希不一致

说明：审查包在写入上述实测值之前完成打包，因此包内报告正文与本文件相比可能缺少这几行实测值。ZIP 本身以仓库根目录该文件的 SHA-256 为准。
