# P-02 AI 图片素材生产与资产管理

状态：第一批已实现，等待人工验收。不提交、不推送、不切分支。不调用真实图片生成 API。不改 VideoTask 状态机，不改 OI-05 租约。P-01 验收项目、选题和已通过脚本必须保留。实施记录见 `docs/architecture/P-02_IMAGE_ASSET_IMPLEMENTATION_REPORT.md`。

## 目标

让平台从只登记素材元数据，升级为能够上传、校验、本地存储、预览、关联项目/选题/镜头，并用既有人工审核机制审核图片素材。审核通过的素材留给后续视频合成。人工上传的真实图片是本批完整素材来源。AI 图片生成只保留可替换适配层和配置探测，产品负责人确认前不发起付费调用。

## 当前盘点

| 能力 | 现状 |
| --- | --- |
| Asset 表 | 有。元数据、路径规则、版本、归档。`origin` 已允许 `upload`。文件不入库。 |
| 素材 API | 登记、列表、详情、修改、归档、关联视频任务。服务注释写明不读、不建、不删文件。 |
| 素材页 | 登记路径和文件名。没有上传，没有缩略图。 |
| 本地存储 | `storage/{projects,audio,videos,covers,assets}`。Git 忽略真实文件。没有静态文件挂载。 |
| 审核 | `artifact_versions` + `review_records`。类型只有文稿类。`asset_id` 列已存在，创建接口目前只收正文。 |
| 脚本 | P-01 真实生成稿 `7bf33bac-6086-4ef5-a814-f95b6b85ba04` 已 `accepted`。 |
| 图片生成 | 无适配层、无 `IMAGE_*` 配置。文本适配层是 DeepSeek chat completions，不能当作出图接口。 |
| 迁移头 | `b7e4c1a90d25`。工作室库已在该版本。 |

## 目标链路

已审核脚本 → 镜头拆分 → 镜头素材需求 → AI 图片生成或人工上传 → 本地文件存储 → 素材元数据入库 → 关联项目、脚本和镜头 → 素材预览 → 人工审核 → 通过后进入视频合成。

本批交付前半段的可运行部分：人工上传、校验、存储、预览、项目/选题/镜头关联、复用成果审核。镜头拆分和真实出图放到后续批次。结构上为视频、音频、字幕保留 `kind` 与存储根目录，本批只实现图片文件。

## 设计

### 文件与元数据分离

- 文件写入 `storage/assets/{workspace_id}/{project_id}/{asset_id}.{ext}`。
- 数据库保存相对路径、字节数、格式、MIME、SHA-256。不只保存 URL。
- 读取走 `GET /api/v1/assets/{asset_id}/file`，打开前重新做路径规范化和根目录约束。不把 `storage/` 整树挂成静态目录。

### 上传校验

- 允许 PNG、JPEG、WebP、GIF。拒绝 SVG 和其它可执行内容。
- 同时核对扩展名、声明的 Content-Type 和文件魔数。
- 单文件上限 8 MiB。空文件拒绝。
- 文件名只用于展示；落盘名由服务端生成。
- 路径不得逃出 `storage/`，符号链接按最终真实路径判断。

### 审核复用

不另建审核表。提交图片审核时：

1. 素材必须挂到同一项目下的选题。
2. 该选题必须已有 `accepted` 脚本。
3. 新建 `artifact_type=shot_image` 的成果版本，`asset_id` 指向素材，`artifact_key=asset-{asset_id}`。
4. 状态先为 `draft`，再走既有提交接口变成 `submitted`。
5. 审核中心用既有通过/要求修改。通过后成果为 `accepted`，素材可进入后续成片。

要求修改后，可再提交产生下一成果版本。

### 图片生成适配层

- 独立环境变量：`IMAGE_PROVIDER`、`IMAGE_API_BASE_URL`、`IMAGE_API_KEY`、`IMAGE_MODEL`。
- 与文本 `AI_*` 分开，避免把 DeepSeek 当成出图服务。
- `GET /api/v1/ai/image-status` 只报告是否配置、提供方和模型名。
- 本批不实现出图调用。未确认前任何生成请求都应失败且不写文件。
- 低成本候选（仅调查，不购买、不调用）：阿里云百炼万相、火山引擎即梦/Seedream、腾讯混元生图。当前本机 DeepSeek 配置只覆盖文本。

### 迁移

修订 `c8f2a91d4e70`，基于 `b7e4c1a90d25`，可 downgrade：

- `assets` 增加可空 `content_idea_id`、`shot_key`、`mime_type`。
- 复合外键把选题限制在同一项目和工作区。
- `artifact_versions.artifact_type` 增加 `shot_image`。
- 已有行保持原值。不重建、不清空数据库。

## 本批接口

- `POST /api/v1/projects/{project_id}/assets/upload`：multipart 上传图片并落库。
- `GET /api/v1/assets/{asset_id}/file`：返回图片字节。
- `POST /api/v1/assets/{asset_id}/idea`：关联选题和可选镜头键。
- `POST /api/v1/assets/{asset_id}/submit-review`：创建镜头图片成果并提交审核。
- `GET /api/v1/ai/image-status`：图片生成配置状态。

既有 JSON 登记接口保留，继续只登记元数据，供旧测试使用。素材页改为真实上传。

## 验收

1. 可上传真实 PNG/JPEG，列表出现缩略图，详情可预览。
2. 错误类型、超限、路径穿越被拒绝，失败不留半截文件。
3. 素材可关联 P-01 验收项目和选题，不删除既有成果。
4. 提交后进入审核中心，通过或退回走既有审核接口。
5. 未配置图片生成时状态为未配置，不产生付费调用。
6. 不改 VideoTask 状态机和 OI-05 租约。

## 不做

- 不调用真实图片生成 API。
- 不用 mock 图片冒充真实生成素材。
- 不实现 FFmpeg 成片、n8n、发布。
- 不引入云存储、Redis、Ollama。
- 不自动审核，不删除 P-01 验收数据。
