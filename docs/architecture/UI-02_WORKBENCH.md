# UI-02 工作台首页业务数据与交互

状态：已实现（等待人工验收）。沿用 UI-01 蓝黑科技外壳，不新增首页汇总 API。

## 统计口径

| 卡片 | 来源 | 口径 |
| --- | --- | --- |
| 工作流完成数 | `GET /api/v1/workflow-instances?status=succeeded` | 使用响应 `total`，不是当前页条数 |
| 待审核数量 | `GET /api/v1/artifact-versions?status=submitted` | 全工作区 `submitted` 成果总数 |
| 实际成片数量 | 按项目列表 `total` 翻页取完全部未归档项目，再累加各项目 `GET /api/v1/projects/{id}/assets?kind=video&status=active` 的 `total` | 已登记视频类素材总数，不是工作流成功数。任一分页或项目请求失败时不展示部分合计 |
| 视频生产数量 | 无 | 固定显示「未接入」，不用工作流完成数代替 |

工作流完成数、视频任务成功数、实际成片数分开统计。视频任务成功数本轮未接入。

## 首页交互

- 每张统计卡独立 loading / error / empty / ready。一项失败不清空整页。
- 全工作区待审核队列来自新增列表接口，可进入审核中心并带上项目与成果。审核页按项目 ID 和成果 ID 定位；目标不存在时显示错误和返回入口，不会打开其他成果。
- 最近活动按工作流 `finished_at` / `updated_at` / `started_at` / `created_at` 与待审核成果时间排序。
- 新建项目使用 UI-01 Modal。项目归档移到系统设置。
- 项目选择器仍在顶栏。

## API

- 工作流实例列表增加 `started_at`、`finished_at`、`updated_at`。字段来自已有表，无迁移。
- 成果响应增加 `created_at`、`updated_at`。字段来自已有表，无迁移。
- 新增 `GET /api/v1/artifact-versions?status=submitted` 全工作区待审核队列。
- 不新增首页汇总 API，不改 `workflow_step_runs.py`，不改 VideoTask 状态机。

## 明确不做

- 不删除 `mockStudio`。
- 不实现失败节点列表。
- 不做 UI-04 及其他批次扩张。
