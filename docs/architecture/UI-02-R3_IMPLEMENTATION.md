# UI-02-R3 实现报告

状态：已实现，等待独立审查。未提交，未 push，未切换分支。

基线：

- 路径：`/Users/mali/Desktop/ai-media-studio`
- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 依据：`docs/architecture/UI-01-02-R2_THIRD_AUDIT.md`

本轮只修复第三轮审查中的两个问题：深链成果审核成功后清理已消费的 `artifact` 查询参数，以及切换项目时清理旧 `notice` 并挡住过期的审核历史失败提示。没有改分页策略，没有后端改造，没有数据库迁移。

## 1. 修复说明

### P2 审核成功后清理 artifact URL 参数

`decide()` 在审核请求成功且当前操作仍有效后：

- 仅当地址栏 `artifact` 仍是本次已审核成果时，用 `router.replace` 去掉该参数
- 保留 `project` 以及其它查询参数
- 然后再按当前 URL 重新加载审核队列

因此刷新页面时不会再把已审核成果当作待审核目标去定位，也不会出现“指定成果当前不是待审核状态”的误导提示。直接打开尚未审核成果的深链仍然按原逻辑定位。

只有当前有效的审核操作可以改 URL。旧审核请求如果晚于项目切换或新成果深链返回，不会清理新项目或新成果的查询参数。

### P3 切换项目时清理旧 notice

- `openItem()` 的失败分支与成功分支使用同一套有效性判定：`reviewGuard`、当前项目、当前选中成果都必须仍匹配
- 项目切换时立即清空 `notice`，并失效进行中的审核历史请求
- 没有无条件清空 `ideas`、`partial`、`error` 等其它页面状态来掩盖竞态

当前项目自己的校验提示和失败提示仍会正常显示。

## 2. 修改文件

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`
- `docs/architecture/UI-02-R3_IMPLEMENTATION.md`（本报告）

未改 OI-05 租约/心跳/回收器/步骤执行实现，未改 VideoTask 状态机，未删除 `mockStudio`，未改 UI-01 设计规范，未改分页策略和后端 API。`.cursor-ui01-visual/`、`.cursor-ui02-visual/` 以及既有审查 ZIP 均保留。

## 3. 测试结果

工作目录：`apps/web`。时间：2026-12-22 11:49（UTC+8）。

定向测试：

```text
npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

Test Files  5 passed (5)
Tests  57 passed (57)
Duration  3.09s
```

前端全量：

```text
npm test

Test Files  9 passed (9)
Tests  90 passed (90)
Duration  3.30s
```

类型检查与生产构建：

```text
npm run build
# vue-tsc -b && vite build
✓ 71 modules transformed.
✓ built in 133ms
exit=0
```

本轮新增覆盖：

- 深链进入待审核成果并审核成功后，`artifact` 被清除，`project` 及其它查询参数保留
- 刷新清理后的地址不再出现“不是待审核状态”的误导错误
- 旧审核请求不能清理新项目或新成果的 URL 参数
- 旧项目审核历史失败晚于项目切换返回时，新项目不出现旧提示
- 项目内校验提示在切换项目后被清除

本轮没有执行浏览器人工验收。

## 4. 新的 P0 / P1 / P2

无新的 P0 / P1 / P2。

仍未纳入本轮的既有限制：项目分页漂移检测仍受偏移分页合同限制；成片统计按项目串行请求素材总数；统计卡布局和真实浏览器交互仍待人工验收。

## 5. 审查 ZIP

- 路径：`/Users/mali/Desktop/ai-media-studio/ai-media-studio-UI-02-R3-review.zip`
- 排除：`.cursor-ui01-visual/`、`.cursor-ui02-visual/`、`.env`、密钥、数据库、`node_modules`
- 既有 ZIP 保留：`ai-media-studio-UI-01-02-review.zip`、`ai-media-studio-UI-02-R1-review.zip`、`ai-media-studio-UI-02-R2-review.zip`

复现命令：

```bash
zsh /tmp/ui02-r3-review-stage/PACK_COMMAND.txt
```

完整性：`MANIFEST.txt` 与 ZIP 内文件逐项 SHA-256 一致，`unzip -t` 无错误。

- 文件大小：`145775` bytes
- SHA-256：`423f45b798eac9d731706288f215a01c75bcf9114c6c7791774fb82f24b6bfbf`
- 完整性检查：`unzip -t` 通过；清单 39 项与 ZIP 成员一致，无缺失、无多余、无哈希不一致

说明：审查包在写入上述实测值之前完成打包，因此包内报告正文与本文件相比可能缺少这几行实测值。ZIP 本身以仓库根目录该文件的 SHA-256 为准。
