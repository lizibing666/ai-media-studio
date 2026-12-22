# UI-01 设计规范与整体框架

状态：已实现（等待人工验收）。对应前端代码以 `apps/web` 为准。

## 目标

将管理平台统一为蓝黑科技风格的 AI 视频生产控制台：克制配色、清晰信息层级、可复用基础组件。本轮不改业务数据合同，不新增首页汇总 API，不改 VideoTask 状态机，不改 OI-05 租约相关实现。

## 设计 Token

定义位置：`apps/web/src/style.css` 的 `:root`。

| 类别 | 变量示例 | 约定 |
| --- | --- | --- |
| 表面 | `--bg` `#060910`、`--bg-raise`、`--panel`、`--panel-solid` | 深蓝黑底，面板半透明叠在网格氛围上 |
| 边框 | `--line`、`--line-strong`、`--focus` | 低饱和蓝灰线；焦点环用蓝色，不做霓虹光晕堆叠 |
| 文字 | `--text`、`--text-dim`、`--text-faint` | 三级层级，正文偏冷白 |
| 品牌/状态 | `--accent` `#3d8bfd`、`--accent-2`、`--ok`、`--warn`、`--danger`、`--info` | 主色偏蓝；状态色克制，避免高饱和堆叠 |
| 圆角 | `--radius-sm` 8 / `--radius` 12 / `--radius-lg` 16 | 卡片与弹窗用 12 |
| 阴影 | `--shadow-sm`、`--shadow` | 轻投影，强调分层而非装饰 |
| 间距 | `--space-1` … `--space-6` | 内容区默认 24px 外边距、卡片内 16px |
| 布局 | `--sidebar` 240px、`--header-h` 72px、`--content-max` 1280px | 桌面端侧栏 + 顶栏 + 居中内容。`.metrics` 按卡片数量和宽度自动分列，三卡与四卡都铺满可用列 |
| 字体 | `--font-sans`、`--font-mono`；`--fs-xs` … `--fs-metric` | 界面用无衬线；统计数字用等宽 |

## 全局框架

| 部分 | 文件 | 说明 |
| --- | --- | --- |
| 外壳 | `components/StudioFrame.vue` | 左侧导航 + 右侧工作区（顶栏 + 主内容） |
| 侧栏 | `components/shell/Sidebar.vue` | 品牌标识、生产/运营分组导航。生产组包含工作台、选题中心、工作流中心、内容成果、镜头管理 |
| 顶栏 | `components/shell/Header.vue` | 面包屑与页标题；项目选择器固定在顶栏右侧 |
| 主内容 | `.canvas` + 各页 `.home` | 最大宽度 1280px，统一间距 |

路由与页面功能保持既有路径：`/`、`/ideas`、`/workflows`、`/workflows/:instanceId`、`/artifacts`、`/reviews`、`/assets`、`/settings`。

## 基础组件

| 组件 | 路径 | 用途 |
| --- | --- | --- |
| StatCard | `components/ui/StatCard.vue` | 统计卡；`state`: `ready` / `loading` / `error` / `empty` |
| Modal | `components/ui/Modal.vue` | 通用弹窗；插槽 `default` + `actions` |
| ConfirmDialog | `components/ui/ConfirmDialog.vue` | 基于 Modal 的确认框 |
| UiButton | `components/ui/UiButton.vue` | `default` / `primary` / `danger` / `ghost` |
| StatusBadge | `components/ui/StatusBadge.vue` | 状态标签（沿用 `statusTone`） |
| PageHeader / EmptyState / LoadingState / ErrorState / DataTable | `components/ui/*` | 页面标题与列表状态 |

按钮也可直接使用全局 class：`button.primary`、`button.danger`、`button.ghost`。

## 明确不做（本轮）

- 不使用假数据填充界面；保留 `mockStudio`，由后续 OI-16 处理。
- 不做 UI-02 首页业务数据改造，不新增首页汇总 API，不实现失败节点列表。
- 不改动 OI-05 租约、心跳、回收器及步骤执行相关后端文件。

## 验收对照

- 视觉：蓝黑科技统一，侧栏 / 顶栏 / 内容区层级清晰。
- StatCard 四种状态有组件实现与前端单测。
- Modal / ConfirmDialog / UiButton 可复用。
- 现有路由与页面能力保持；前端 `vue-tsc`、Vitest、生产构建通过后可人工验收。
