# P-02 第三批实施记录：真实 AI 图片生成

日期：2026-12-22。时区：Asia/Shanghai。分支 `cursor/p02-image-generation`。基线 `4b2d4601f40d07e23fcd8583fed8b0dbc7266cbf`。

本批实现镜头到图片素材的生成链路。本阶段不调用真实付费 API，不进入 FFmpeg，不自动发布，不改 VideoTask 状态机，不改 OI-05 租约。

## 完成范围

- 独立图片适配层，读取 `IMAGE_*`，标准库 HTTP，不引入供应商 SDK。
- 官方接口已核实：`POST /images/generations`，模型 `doubao-seedream-5-0-flash-260915`。
- 请求字段：`model`、`prompt`、`size=1K`、`response_format=b64_json`、`output_format=jpeg`、`watermark=true`。不发送 Flash 不支持的组图参数。
- 新表 `image_generation_tasks`，状态 `queued` / `running` / `succeeded` / `failed`。
- 每个任务默认 1 张。重复点击复用活动任务或已成功任务。
- 成功后校验格式和大小，安全落盘，创建 `origin=generate` 素材并关联镜头。不自动提交审核。
- 下载或落盘失败保留供应商结果。超时结果不明时，未确认不再次调用供应商。
- 镜头页增加生成按钮、任务状态、失败提示和安全重试。手动上传和手动关联保留。

## 数据与迁移

迁移：`e7c2b19a4f31`，修订自 `d4a91c70e2b8`。降级删除任务表，并把 `generate` 来源改回 `upload` 后恢复约束。不重建数据库，不清理验收数据。

## 接口

- `POST /api/v1/shots/{shot_id}/image-generations`
- `GET /api/v1/shots/{shot_id}/image-generations`
- `GET /api/v1/image-generations/{task_id}`
- `POST /api/v1/image-generations/{task_id}/retry`
- `GET /api/v1/ai/image-status` 继续不返回密钥和基址

响应不含密钥、基址和供应商图片 URL。

## 测试

- 后端全量：`pytest`，487 passed，2 skipped。
- 前端全量：`vitest`，103 passed。
- 类型检查：`vue-tsc -b` 通过。
- 生产构建：`vite build` 通过。
- 新增覆盖：适配层字段、未配置、幂等、活动任务复用、供应商失败、下载失败后只重试下载、非法文件、超时确认、跨项目素材列表隔离。

测试全部使用本地桩，没有调用真实付费 API。

## 联调

工作室库已升级到 `e7c2b19a4f31`。项目 1 个、素材 2 条、镜头 8 个均保留，任务表为空。

本机图片配置仍未就绪。`GET /api/v1/ai/image-status` 返回 `configured=false`。对已有镜头发起生成返回 503 `image_not_configured`，未创建任务，未调用供应商。

本机 Chrome 打开 `/shots`、`/assets`、`/reviews`：镜头页显示 8 个镜头、未配置说明、生成图片按钮在未配置时禁用，手动关联和素材管理入口仍在。素材管理仍能预览两张上传样例。审核中心当前没有待审核成果，与库中两张样例均已通过一致。真实出图留到产品负责人填写本机密钥后的单独验收。

## 未完成与风险

- 真实火山方舟出图尚未执行。
- 本机浏览器若无法打开，页面联调只能靠接口和前端测试代替，需人工再点验。
- 超时后的供应商是否已计费无法从本地确认，因此默认阻断再次调用。
- 不自动进入 FFmpeg，审核通过后的成片仍属后续批次。

## 保留数据

P-01 项目、选题、已通过脚本，以及 P-02 第一批素材均未删除。
