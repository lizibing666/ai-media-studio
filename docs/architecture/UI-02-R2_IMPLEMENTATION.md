# UI-02-R2 实现报告

状态：已实现，等待独立审查。未提交，未 push，未切换分支。

基线：

- 路径：`/Users/mali/Desktop/ai-media-studio`
- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 依据：`docs/architecture/UI-01-02-R1_SECOND_AUDIT.md`

本轮只修复审查报告中的 R2-01、R2-02、R2-03。没有新增首页汇总 API，没有后端改造，没有数据库迁移。

## 1. 修复说明

### R2-01 项目分页漂移

项目列表 API 只有偏移分页，排序为 `created_at DESC, id DESC`，没有游标。本轮不改后端。

`listAllProjects()` 现在会：

- 要求每一页返回的 `page` 与请求页码一致
- 要求每一页的 `total` 与第一页相同
- 发现跨页重复项目 ID 立即失败
- 最终要求收集到的项目数和唯一 ID 数都等于 `total`

不能确认完整集合时抛错。成片卡进入 error，不展示部分合计，也不靠去重后继续显示数字。

### R2-02 深链后切换项目被旧参数改回

审核页区分两类加载：

- 首次打开、直接打开深链、浏览器前进后退：按 URL 查询参数定位
- 用户在页内下拉或顶栏切换项目：不再用旧 `project` / `artifact` 参数把项目改回

用户切换后，地址栏改为当前项目，并去掉已消费的成果参数。前进后退仍按当时的 URL 定位。

### R2-03 旧请求覆写新状态

`loadProjectQueue()` 不再在 guard 检查前写入 `ideas` 或 `partial`。每个异步返回点都先确认当前请求仍有效。`ideas`、`partial`、`pending`、`selected`、`loading`、`error`、`locateError` 只由仍有效的请求写入。

## 2. 修改文件

- `apps/web/src/api/resources.ts`
- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/projectsPaging.test.ts`（新增）
- `apps/web/src/dashboard.test.ts`
- `apps/web/src/reviews.test.ts`
- `docs/architecture/UI-02-R2_IMPLEMENTATION.md`（本报告）

未改 OI-05 租约/心跳/回收器/步骤执行实现，未改 VideoTask 状态机，未删除 `mockStudio`，未改 UI-01 设计规范。`.cursor-ui01-visual/`、`.cursor-ui02-visual/` 以及既有审查 ZIP 均保留。

## 3. 测试结果

工作目录：`apps/web`。时间：2026-12-22 11:17（UTC+8）。

定向测试：

```text
npm test -- src/projectsPaging.test.ts src/dashboard.test.ts src/reviews.test.ts src/staleResponse.test.ts src/home.test.ts

Test Files  5 passed (5)
Tests  53 passed (53)
Duration  3.51s
```

前端全量：

```text
npm test

Test Files  9 passed (9)
Tests  86 passed (86)
Duration  3.67s
```

类型检查与生产构建：

```text
npm run build
# vue-tsc -b && vite build
✓ built in 133ms
exit=0
```

本轮覆盖：

- 项目分页正常时完整返回
- 跨页重复 ID 被识别，成片卡不显示合计
- 分页过程中 `total` 变化时不成完整合计
- 深链初始化后主动切换项目，不再被旧参数改回
- 直接打开深链、后退、前进仍能定位
- 旧请求不能覆盖新请求的数据和 `partial` 状态

本轮没有执行浏览器人工验收。

## 4. 新的 P0 / P1 / P2

无。

仍未纳入本轮的既有限制：成片统计不含已归档项目；成片卡按项目串行请求素材总数；统计卡布局仍待真实浏览器视口验收。

## 5. 审查 ZIP

- 路径：`/Users/mali/Desktop/ai-media-studio/ai-media-studio-UI-02-R2-review.zip`
- 排除：`.cursor-ui01-visual/`、`.cursor-ui02-visual/`、`.env`、密钥、数据库、`node_modules`
- 既有 ZIP 保留：`ai-media-studio-UI-01-02-review.zip`、`ai-media-studio-UI-02-R1-review.zip`

复现命令：

```bash
zsh /tmp/ui02-r2-review-stage/PACK_COMMAND.txt
```

完整性：`MANIFEST.txt` 与 ZIP 内文件逐项 SHA-256 一致，`unzip -t` 无错误。

- 文件大小：`126205` bytes
- SHA-256：`549a4029fd4fc10f5f6ecc60cc735362ac75d1adf03a2ee01080656d9d83b639`
- 完整性检查：`unzip -t` 通过；清单 37 项与 ZIP 成员一致，无缺失、无多余、无哈希不一致

说明：审查包在写入上述实测值之前完成打包，因此包内报告正文与本文件相比可能缺少这两行实测值。ZIP 本身以仓库根目录文件的 SHA-256 为准。
