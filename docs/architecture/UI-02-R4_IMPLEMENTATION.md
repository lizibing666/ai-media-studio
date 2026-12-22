# UI-02-R4 实现报告

状态：已实现，等待独立审查。未提交，未 push，未切换分支。

基线：

- 路径：`/Users/mali/Desktop/ai-media-studio`
- 分支：`cursor/oi-05-leases-5ec5`
- HEAD：`6ee427a28ce32d42590325e01447291b6e603dab`
- 依据：`docs/architecture/UI-01-02-R3_FOURTH_AUDIT.md`

本轮只修复第四轮审查中的两个问题：审核成功后必须刷新当前项目队列，以及清理 `artifact` 时完整保留重复查询参数。没有改分页策略，没有后端改造，没有数据库迁移。

## 1. 修复说明

### P2 审核成功后必须刷新当前项目队列

`decide()` 把“队列刷新”和“清理已消费的深链参数”拆开：

- 审核成功且当前操作仍有效时，始终刷新当前项目队列
- 只有 URL 中的 `artifact` 正好是本次已审核成果时，才清除该参数
- 如果用户从 `art-1` 深链进入后改选并审核 `art-2`，不会因为 URL 仍指向 `art-1` 而跳过刷新
- 刷新时如果 URL 里还有另一条仍有效的 `artifact`，不再用它覆盖用户刚才的选择
- 旧审核请求不能刷新新项目队列，也不能清理新成果参数
- 审核失败时不清理 URL；若 URL 仍指向另一条成果，也不重新按该参数定位

直接打开深链、正常审核深链目标和项目切换行为保持不变。

### P3 完整保留重复查询参数

`preservedQuery()` 现在按 Vue Router 的查询值约定原样复制字符串、数组和 `null`，并保留重复参数的全部值与原顺序。清理 `artifact` 时只去掉该参数，同时写回当前 `project`。

## 2. 修改文件

- `apps/web/src/views/ReviewsView.vue`
- `apps/web/src/reviews.test.ts`
- `docs/architecture/UI-02-R4_IMPLEMENTATION.md`（本报告）

未改 OI-05 租约/心跳/回收器/步骤执行实现，未改 VideoTask 状态机，未删除 `mockStudio`，未改 UI-01 设计规范，未改分页策略和后端 API。`.cursor-ui01-visual/`、`.cursor-ui02-visual/` 以及既有审查 ZIP 均保留。

## 3. 测试结果

工作目录：`apps/web`。时间：2026-12-22 11:59（UTC+8）。

定向测试：

```text
npm test -- src/reviews.test.ts src/staleResponse.test.ts src/dashboard.test.ts src/projectsPaging.test.ts src/home.test.ts

Test Files  5 passed (5)
Tests  60 passed (60)
Duration  3.14s
```

前端全量：

```text
npm test

Test Files  9 passed (9)
Tests  93 passed (93)
Duration  3.42s
```

类型检查与生产构建：

```text
npm run build
# vue-tsc -b && vite build
✓ 71 modules transformed.
✓ built in 137ms
exit=0
```

本轮新增覆盖：

- `art-1` 深链进入后改选并成功审核 `art-2`，当前项目队列刷新
- 审核 `art-2` 后不会把仍待审核的 `art-1` 标成已审核
- 清理 `artifact` 时保留 `tag=alpha&tag=beta&tag=gamma`
- 审核失败不清理 URL，也不丢失重复查询参数
- 既有旧审核请求竞态测试继续覆盖：旧请求不能影响新项目、新成果

本轮没有执行浏览器人工验收。

## 4. 新的 P0 / P1 / P2

无新的 P0 / P1 / P2。

仍未纳入本轮的既有限制：项目分页漂移检测仍受偏移分页合同限制；成片统计按项目串行请求素材总数；统计卡布局和真实浏览器交互仍待人工验收。

## 5. 审查 ZIP

- 路径：`/Users/mali/Desktop/ai-media-studio/ai-media-studio-UI-02-R4-review.zip`
- 排除：`.cursor-ui01-visual/`、`.cursor-ui02-visual/`、`.env`、密钥、数据库、`node_modules`
- 既有 ZIP 保留：`ai-media-studio-UI-01-02-review.zip`、`ai-media-studio-UI-02-R1-review.zip`、`ai-media-studio-UI-02-R2-review.zip`、`ai-media-studio-UI-02-R3-review.zip`

复现命令：

```bash
zsh /tmp/ui02-r4-review-stage/PACK_COMMAND.txt
```

完整性：`MANIFEST.txt` 与 ZIP 内文件逐项 SHA-256 一致，`unzip -t` 无错误。

- 文件大小：`161510` bytes
- SHA-256：`4f585e5bf762e07921c4d53ad313cb6a8e0f821000b4ac088c0cf62f191fbe25`
- 完整性检查：`unzip -t` 通过；清单 41 项与 ZIP 成员一致，无缺失、无多余、无哈希不一致

说明：审查包在写入上述实测值之前完成打包，因此包内报告正文与本文件相比可能缺少这几行实测值。ZIP 本身以仓库根目录该文件的 SHA-256 为准。
