# P-02 第三批实施计划：真实 AI 图片生成

日期：2026-12-22。分支 `cursor/p02-image-generation`。基线 `4b2d4601f40d07e23fcd8583fed8b0dbc7266cbf`。

本批只做：镜头图片需求 → AI 图片生成 → 下载校验落盘 → 素材入库 → 自动关联镜头 → 人工审核。不进入 FFmpeg，不自动发布，本阶段不调用真实付费 API。

## 1. 官方接口核实

2026-12-22 对照火山方舟公开文档，不猜测字段：

- 文档：[图片生成 API](https://docs.volcengine.com/docs/ark/image-generation-api?lang=zh)、[Seedream 5.0 教程](https://ark.volcengine.com/region:cn-beijing/docs/seedream-5-0-pro)、[图片生成教程](https://ark.volcengine.com/region:cn-beijing/docs/image-generation-tutorial)
- 方法：`POST https://ark.cn-beijing.volces.com/api/v3/images/generations`
- 鉴权：`Authorization: Bearer {API Key}`
- 模型 ID：`doubao-seedream-5-0-flash-260915`
- 本批发送字段：`model`、`prompt`、`size=1K`、`response_format=b64_json`、`output_format=jpeg`、`watermark=true`
- Seedream 5.0 Flash 只生成单图，不发送 `sequential_image_generation`、`layer_decomposition` 或 `stream`
- 成功响应读取 `data[0].b64_json`；若供应商仍返回 `data[0].url`，立刻下载。URL 约 24 小时有效
- 默认 `size` 在官方文档是 `2K`。本批固定 `1K`，控制文件体积。Flash 牌价按张计，不按分辨率分档
- `watermark` 官方默认 `true`，本批保持默认，不关闭「AI 生成」水印
- `response_format` 官方默认 `url`。本批显式请求 `b64_json`，避免链接过期导致已付费结果丢失

`IMAGE_API_BASE_URL` 填 `https://ark.cn-beijing.volces.com/api/v3`。适配层拼接 `/images/generations`。

价格快照（2026-12-22，非正式账单）：Doubao-Seedream-5.0-flash 输入图免费，输出 0.12 元/张。每个任务默认只生成 1 张。

## 2. 复用

- 图片配置继续用独立 `IMAGE_*`，不复用文本 `AI_*`
- 文件校验、大小上限、路径约束和落盘复用 `asset_files`
- 素材预览、素材页、审核中心复用第一批
- 镜头关联复用 `shot_asset_links`
- 手动上传和手动关联保留
- HTTP 只用标准库，不引入供应商 SDK

## 3. 任务与幂等

新表 `image_generation_tasks`。状态只有 `queued`、`running`、`succeeded`、`failed`。

- 每个任务默认 `image_count=1`
- 同一镜头同时只允许一条 `queued` 或 `running`
- 重复点击返回已有活动任务或已成功任务，不二次调用供应商
- 已成功且素材仍关联时，再次生成必须 `confirm_regenerate=true`
- 已成功但素材已解除关联时，再次生成也必须确认
- 下载或落盘失败时保留供应商结果：URL 写入任务，Base64 结果写入 `storage/` 下的暂存文件。重试只回收该结果，不再次出图
- 超时或进程中断且结果不明时，标记 `image_provider_result_unknown`，未确认不得再次调用供应商
- 同一任务最多 3 次人工重试。没有自动重试
- 成功后创建 `origin=generate` 的素材并关联镜头。不自动提交审核

## 4. 接口

- `POST /api/v1/shots/{shot_id}/image-generations`
- `GET /api/v1/shots/{shot_id}/image-generations`
- `GET /api/v1/image-generations/{task_id}`
- `POST /api/v1/image-generations/{task_id}/retry`
- `GET /api/v1/ai/image-status` 继续不返回密钥和基址

生成请求在服务端同步执行，但会先提交 `queued`/`running`，页面可以轮询状态。供应商失败时接口仍返回任务记录，状态为 `failed`，便于页面展示失败原因。响应不含密钥、基址和供应商图片 URL。

## 5. 失败处理

- 未配置：503 `image_not_configured`
- 供应商明确失败：任务 `failed`，`image_provider_error`
- 超时或中断且结果不明：任务 `failed`，`image_provider_result_unknown`
- 下载或校验失败：任务 `failed`，保留供应商结果，`image_download_failed` 或 `image_file_invalid`
- 跨项目或镜头不存在：404/422
- 结果不明时未确认重试：409 `image_generation_retry_blocked`
- 已成功后未确认再次生成：409 `image_generation_confirm_required`

## 6. 迁移

修订 `e7c2b19a4f31`，基于 `d4a91c70e2b8`。可 downgrade。不重建数据库，不清理验收数据。

- 新建 `image_generation_tasks`
- `assets.origin` 增加 `generate`

## 7. 页面

镜头页增加生成按钮、任务状态、失败提示和安全重试。素材仍可手动上传和关联。生成成功后素材进入素材管理和审核中心，状态先为未提交。

## 8. 不做

- 本阶段不调用真实付费出图 API
- 不自动审核，不进入 FFmpeg，不发布
- 不引入 Redis、Celery、供应商 SDK
- 不改 VideoTask 状态机，不改 OI-05 租约
