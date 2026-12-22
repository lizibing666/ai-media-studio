# UI-01 / UI-02 最终浏览器验收报告

验收日期：2026-12-22 14:17（Asia/Shanghai）

角色：项目 QA。本轮只做验收，没有修改业务代码、样式、API 或数据库，没有提交、推送、切换分支，也没有创建或审核业务数据。

## 1. 分支、HEAD、工作区状态

| 项目 | 结果 |
| --- | --- |
| 路径 | `/Users/mali/Desktop/ai-media-studio` |
| 分支 | `cursor/oi-05-leases-5ec5` |
| HEAD | `6ee427a28ce32d42590325e01447291b6e603dab` |
| 工作区 | 保留全部既有未提交 UI-01 / UI-02 / R1–R5 修改 |
| 本轮新增 | `.cursor-ui-final-acceptance/`、本报告 |
| 保留 | `.cursor-ui01-visual/`、`.cursor-ui02-visual/` |

验收对象是预期 HEAD 加上当前未提交工作区代码。R5 定点复核报告 `docs/architecture/UI-02-R5_TARGETED_REVIEW.md` 结论为通过，并建议进入浏览器验收。

## 2. 服务启动情况

验收开始时前后端已在运行，未重新安装依赖，未执行迁移。

| 服务 | 地址 | 状态 |
| --- | --- | --- |
| 前端 | `http://127.0.0.1:5173/` | HTTP 200 |
| 后端 | `http://127.0.0.1:8000` | `GET /api/v1/health` 返回 `{"status":"ok","service":"ai-media-studio-api"}` |

只读接口核对：

- `GET /api/v1/projects`：`total=0`
- `GET /api/v1/artifact-versions?status=submitted`：`total=0`
- `GET /api/v1/workflow-instances?status=succeeded`：`total=0`

当前本地工作区没有项目、待审核成果或已完成工作流。本轮没有为了制造通过结果而写入数据。

## 3. 浏览器和视口信息

| 项目 | 结果 |
| --- | --- |
| 项目内 Playwright | 无 |
| Cursor 浏览器工具 | 当前会话不可用 |
| 实际工具 | 本机 Google Chrome Headless + Chrome DevTools Protocol |
| 浏览器版本 | Chrome/159.0.8154.113 |
| 视口 | 1440×900、1024×768、900×900、901×900、768×1024、390×844 |

无法自动化或未执行的部分：

- 没有现成 Playwright 项目设施，也没有安装新依赖。
- 工作区为空，无法在真实浏览器中点击待审核成果、切换项目、正向深链定位或执行真实审核。
- ConfirmDialog 需要可归档对象才能打开；本轮不创建数据，因此浏览器内取消/确认未执行。
- 侧栏没有展开/收起控件，无法验收该交互。

## 4. UI-01 各项结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 工作台首页 | PASS | 蓝黑底 `rgb(6, 9, 16)`，生产总览、侧栏、顶栏完整。`01-home-1440.png` |
| 侧栏导航 | PASS | 可进入选题、审核、工作流、成果、素材、设置。`02`–`09` |
| 侧栏展开/收起 | NOT RUN | 没有收起控件；桌面固定展开，`<=900px` 改为顶部导航 |
| 顶栏和项目选择器 | PASS | 无项目时显示“暂无项目”且选择器禁用。`01-home-1440.png` |
| 统计卡片 | PASS | 四张卡，空状态文案完整。`01-home-1440.png` |
| Modal | PASS | 新建项目可打开、取消关闭，未提交创建。`05`、`06` |
| ConfirmDialog | NOT RUN | 无项目/选题/素材，无法打开确认框；`modal.test.ts` 通过 |
| UiButton | NOT RUN | 现网页使用全局 `button` / `button.primary`，未挂载 `UiButton`；组件单测通过 |
| ErrorState | PASS | 阻断 API 后队列、活动、项目区出现“重新读取”。`10-home-api-blocked.png` |
| 空数据状态 | PASS | 首页、审核、设置、选题、成果、素材均有空状态。`03`、`16` |
| 蓝黑风格统一 | PASS | 侧栏、顶栏、卡片、弹窗配色一致 |
| 文字截断/遮挡/重叠 | PASS | 抽查页面未见重叠；深链返回链接实测不重叠 |
| 不必要滚动条 | PASS | 所测视口 `overflowX=false` |

## 5. UI-02 各项结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 四张统计卡 | PASS | 工作流完成数、待审核数量、实际成片数量、视频生产数量 |
| 视频生产数量显示「未接入」 | PASS | 文案明确“不会用工作流完成数代替” |
| 全工作区待审核队列 | PASS（空状态） | “没有待审核内容” |
| 最近活动 | PASS（空状态） | “暂无生产活动” |
| 快捷新建项目 Modal | PASS | 可打开关闭；未点击创建 |
| 项目归档入口在系统设置 | PASS | 设置页有“项目归档”。`16-settings-empty-confirmed.png` |
| 项目选择器切换后刷新 | NOT RUN | 没有可切换项目 |
| 正常有数据状态 | NOT RUN | 工作区为空，未伪造数据 |
| 空数据状态 | PASS | 四张卡中三张为空，视频卡固定未接入 |
| 请求失败状态 | PASS | 阻断 `127.0.0.1:8000` 后卡片和列表进入错误态，视频卡仍为未接入。`10-home-api-blocked.png` |

请求失败时，成片卡显示英文 `Failed to fetch`，其它卡显示中文“网络异常，没有得到服务器数据。”功能可用，文案不统一。记为 P3。

## 6. 响应式检查结果

| 视口 | 结果 | 观察 |
| --- | --- | --- |
| 1440×900 | PASS | 四卡一行，无横向滚动。`14-home-1440x900.png` |
| 1024×768 | PASS | 四卡按宽度自动成 3+1，无横向滚动。`14-home-1024x768.png` |
| 901×900 | PASS | 断点上方保持桌面侧栏，四卡 2×2。`15-home-901x900.png` |
| 900×900 | PASS | 单列，侧栏改顶部导航。`14-home-900x900.png` |
| 768×1024 | PASS | 单列，无横向滚动。`14-home-768x1024.png` |
| 390×844 | PASS | 单列，完整首页可滚动查看，无横向滚动。`14-home-390x844.png`、`19-home-390-full.png` |

901px 时顶栏“审核中心”会换到下一行，最近活动说明文字换行，未见遮挡。窄屏导航占用首屏较多，属于现有断点布局，不是本轮新缺陷。

## 7. 深链与竞态检查结果

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| 首页队列点击进入正确项目和成果 | NOT RUN | 队列为空 |
| 深链 `project` + `artifact` 正向定位 | NOT RUN | 没有真实成果 |
| 缺失项目深链 | PASS | 合法 UUID 显示 `Project not found.`，并提供返回入口。`17-deeplink-missing-uuid.png` |
| 非法 UUID 深链 | PASS | 显示“请求参数不正确。”，不打开其它成果。`11-deeplink-missing.png` |
| 返回审核中心 | PASS | 从缺失深链回到 `/reviews` 空列表。`18-back-to-reviews.png` |
| 重复 query 直接打开后保留 | PASS | `tag=alpha&tag=beta&tag=gamma` 仍在 URL 中 |
| 刷新后首页状态一致 | PASS | 刷新后仍显示未接入和空状态。`13-home-refresh.png` |
| 主动切换成果后旧 URL 不覆盖选择 | NOT RUN | 无真实队列；由既有 `reviews.test.ts` 覆盖 |
| 审核成功后队列刷新 / 清理 artifact | NOT RUN | 未执行真实审核；由既有单测覆盖 |
| R5 旧审核成功 + 新深链 | PASS（jsdom） | `does not let an older review success displace a newer artifact deep link` |
| R5 旧审核失败 + 新深链 | PASS（jsdom） | `does not leak an older review failure into a newer artifact deep link` |
| 真实浏览器业务审核 | NOT RUN | 按要求不审核真实成果 |

缺失项目深链直接展示后端英文 `Project not found.`，记为 P3。

## 8. 截图文件列表

目录：`.cursor-ui-final-acceptance/`

1. `01-home-1440.png`
2. `02-ideas-nav.png`
3. `03-reviews-empty.png`
4. `04-settings-archive.png`
5. `05-modal-create-open.png`
6. `06-modal-create-closed.png`
7. `07-workflows.png`
8. `08-artifacts.png`
9. `09-assets.png`
10. `10-home-api-blocked.png`
11. `11-deeplink-missing.png`
12. `12-deeplink-repeated-query.png`
13. `13-home-refresh.png`
14. `14-home-1440x900.png`
15. `14-home-1024x768.png`
16. `14-home-900x900.png`
17. `14-home-768x1024.png`
18. `14-home-390x844.png`
19. `15-home-901x900.png`
20. `16-settings-empty-confirmed.png`
21. `17-deeplink-missing-uuid.png`
22. `18-back-to-reviews.png`
23. `19-home-390-full.png`

另有机器记录 `findings.json`、`followup.json`。`04-settings-archive.png` 拍摄时列表仍在加载；最终以等待空状态后的 `16-settings-empty-confirmed.png` 为准。

## 9. 自动化测试命令和真实输出

工作目录：`apps/web`。时间：2026-12-22 14:17（UTC+8）。

定向：

```text
npm test -- src/reviews.test.ts src/dashboard.test.ts src/modal.test.ts src/statCard.test.ts src/metricsLayout.test.ts

Test Files  5 passed (5)
Tests  34 passed (34)
Duration  1.23s
```

全量：

```text
npm test

Test Files  9 passed (9)
Tests  95 passed (95)
Duration  3.41s
```

浏览器脚本：

```text
node /tmp/ui-final-accept.mjs
node /tmp/ui-final-followup.mjs
```

首轮脚本把设置页空状态判为 FAIL，原因是等待不足。补拍确认“没有可归档项目”后，该项改为 PASS。

本轮没有运行后端 pytest，没有执行 `vue-tsc` / 生产构建；这两项不是本轮浏览器验收命令。R5 定点复核已记录当时构建通过。

## 10. PASS / FAIL / NOT RUN 分类

统计口径：本报告第 4–7 节列出的验收项。

| 分类 | 数量 |
| --- | --- |
| PASS | 31 |
| FAIL | 0 |
| NOT RUN | 10 |

PASS 31 项：UI-01 首页、导航、顶栏选择器、统计卡、Modal 开关、ErrorState、空状态、风格、重叠、滚动条；UI-02 四卡、未接入、队列空状态、活动空状态、新建 Modal、归档入口、空数据、失败状态；6 个响应式视口；缺失/非法深链、返回审核中心、重复参数打开保留、刷新一致；R5 两条 jsdom 竞态。

NOT RUN 10 项：侧栏收起、ConfirmDialog 浏览器操作、UiButton 页面挂载、项目切换刷新、正常有数据、队列点击、正向深链定位、切换成果不被旧参数覆盖、审核成功刷新与 URL 清理、真实浏览器审核。

FAIL：0。

## 11. 遗留问题及严重程度

| 编号 | 严重程度 | 说明 | 最小建议 |
| --- | --- | --- | --- |
| L1 | P3 | 阻断 API 后成片卡显示英文 `Failed to fetch` | 统一成中文网络错误文案 |
| L2 | P3 | 缺失项目深链直接显示 `Project not found.` | 映射为中文定位失败说明 |
| L3 | P3 | 侧栏没有展开/收起 | 若产品需要收起，再单独立项 |
| L4 | 说明 | 当前本地库为空，有数据路径未做真实浏览器验收 | 由产品负责人提供可丢弃的隔离数据后再补验 |
| L5 | 说明 | 真实浏览器审核未执行 | 继续以可控 Promise 测试为准，不拿真实成果做破坏性审核 |

未发现新的 P0 / P1 / P2。

## 12. 是否建议正式关闭 UI-01 / UI-02

**不建议现在正式关闭。**

已通过的部分：

- 空数据首页、未接入成片口径、导航、Modal、错误态、响应式断点在真实 Chrome 中可核对；
- R5 竞态和既有审核单测 95 项全部通过；
- 未发现阻断级视觉或布局失败。

不能关闭的原因：

1. 有数据的工作台、队列点击、项目切换、正向深链和真实审核没有在浏览器中执行；
2. ConfirmDialog 没有在真实页面上完成取消/确认；
3. 产品负责人还需要决定：是否接受“空库 + 单测”作为阶段关闭依据，还是先准备隔离数据补做有数据路径。

本轮到此停止，等待产品负责人决定。
