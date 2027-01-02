# 运营自动化方案（热点雷达 / 发布包 / 数据复盘）

## 设计参考
- TrendRadar：多平台公开热榜聚合 + 关键词匹配 + 定时推送的思路。
- DailyHotApi：把各平台公开热榜统一成 `{data:[{title,hot,url}]}` JSON 的接口形态。
本项目只借鉴公开热榜聚合思路，不引入登录态抓取代码。

## 热点雷达（自动）
- 接口：`POST /api/v1/ops/trends/fetch`，数据源可插拔：
  - `sample`：离线示例数据，验证流水线用，界面明确标注。
  - `weibo`：微博公开热搜 JSON，无需登录。
  - `dailyhot`（默认源）：DailyHotApi（github.com/imsyy/DailyHotApi，MIT，
    官方镜像 `imsyy/dailyhot-api`）已随 docker-compose 在本机 6688 端口运行，
    `TREND_DAILYHOT_BASE_URL` 默认 `http://127.0.0.1:6688`，聚合抖音/微博热榜；
    小红书路由上游暂无，已预留、失败自动跳过。
- 赛道关键词默认：AI工具、ChatGPT、DeepSeek、即梦、可灵、剪映、抖音运营、
  小红书运营、涨粉、爆款、提示词、智能体、工作流、自动化等，可在请求里覆盖。
- 命中关键词才入库为选题候选（`trend_candidates`），按热度+命中数打分；
  前端运营驾驶舱里批准/驳回。建议用 n8n 或系统定时任务每小时调用一次 fetch。

## 发布包（一键打包）
- 接口：`POST /api/v1/ops/video-productions/{job_id}/publish-package`
  前提：成片合成状态为 done。
- 包内含：成片.mp4、封面图（如有）、发布清单.md、文案.txt、meta.json。
- 清单含标题、封面大字、文案、话题、AI 生成声明与发布步骤。
- 前端：视频生产页「生成发布包并下载」；运营驾驶舱可查看历史包并下载。
- 真实发布仍由用户在抖音/小红书创作者中心确认（平台未对普通创作者开放通用发布 API）。

## 数据复盘（合规自动获取）
账号数据没有合规的自动爬取通道，方案分三层：
1. 手动录入 / CSV 导入（已实现）：运营驾驶舱表单与 CSV 批量导入，
   接口 `POST /api/v1/ops/metrics`、`POST /api/v1/ops/metrics/import`。
2. 浏览器辅助导入（已预留流程）：用户在官方创作者中心查看/导出数据，
   把数字粘贴成 CSV 导入；不模拟登录、不复用 Cookie。
3. 官方接口适配器（预留）：`app/services/metrics_adapter.py` 的
   `OfficialApiAdapter`，账号取得平台开放接口资格后填令牌实现 fetch，
   入库 source=adapter。状态查询：`GET /api/v1/ops/metrics/adapters`。

## 明确不做
- 登录态爬取、模拟登录分发工具、Cookie 复用：账号封禁风险，不做。
- 编造平台数据：无数据时界面显示「暂无数据」，生产数据与平台数据分开标注。

## 运营驾驶舱
- 前端路由 `/ops`：赛博朋克驾驶舱、10 名员工状态墙、发光流水线、
  抖音/小红书数据拆分、热点审批、发布包列表、数据录入/导入。
- 数据接口 `GET /api/v1/ops/overview` 为本地生产数据实时统计 +
  已录入平台数据汇总。
