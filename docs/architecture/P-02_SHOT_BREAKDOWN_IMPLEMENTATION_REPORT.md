# P-02 第二批实施记录：脚本拆镜头与镜头素材需求

日期：2026-12-22。分支 `cursor/p02-shot-breakdown`。基线 `2197a96fbb6afce763ad25e57765e4fd4051cef2`。

## 完成范围

- 仅已通过脚本可正式拆镜头。
- 复用现有 DeepSeek / `AI_*` 适配层和 `prompts/director/shot-breakdown.md`。
- 模型输出经 JSON 和 Pydantic 校验后入库。
- 镜头可查看、编辑、调序、新增、删除。
- 每个镜头有图片素材需求，状态按真实关联和审核计算。
- 已上传图片可关联、解除关联；跨项目关联被拒绝。
- 管理平台新增 `/shots`，内容成果页和素材页可互相进入。

本批不调用真实出图 API，不进入 FFmpeg，不改 OI-05 租约，不改 VideoTask 状态机。

## 数据与迁移

新增表：`shot_breakdowns`、`script_shots`、`shot_material_requirements`、`shot_asset_links`。

迁移：`d4a91c70e2b8`，修订自 `c8f2a91d4e70`。降级按相反顺序删表。工作室库已升级到该 head。未重建数据库，未清理验收数据。

## 接口

- `GET/POST /api/v1/artifact-versions/{artifact_id}/shot-breakdown`
- `POST /api/v1/shot-breakdowns/{breakdown_id}/shots`
- `POST /api/v1/shot-breakdowns/{breakdown_id}/reorder`
- `PATCH/DELETE /api/v1/shots/{shot_id}`
- `POST /api/v1/shots/{shot_id}/assets`
- `DELETE /api/v1/shots/{shot_id}/assets/{asset_id}`
- `GET /api/v1/assets/{asset_id}/shots`

重复 POST 返回已有拆镜头结果。存在人工修改或已关联素材时，重新拆分需 `confirm_replace=true`。

## 页面

- 侧栏「镜头管理」
- 已通过脚本在内容成果页可进入镜头管理
- 镜头页展示列表、详情、需求状态和素材选择
- 素材页显示已关联镜头并可跳回

## 失败处理

未通过脚本 422。模型失败或结构不合格 502，不写镜头。受保护重拆 409。跨项目或无效素材 422。非法 UTF-8 请求体在查找前返回 400。

## 联调

2026-12-22 用本机已配置的 DeepSeek 对已通过脚本 `7bf33bac-6086-4ef5-a814-f95b6b85ba04` 做了一次真实拆镜头，得到 8 个镜头。重复提交返回同一拆镜头结果。人工把第 1 镜时长改为 5 秒后，未确认的重新拆分返回 409。已把既有素材 `125634ba-cd1e-4730-b64b-2456a90e92e6` 关联到 `shot-01`，需求状态显示已通过。未调用真实出图 API。

## 保留数据

P-01 项目、选题、已通过脚本，以及 P-02 第一批素材均未删除。
