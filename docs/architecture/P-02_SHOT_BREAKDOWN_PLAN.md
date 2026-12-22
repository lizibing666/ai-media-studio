# P-02 第二批实施计划：脚本拆镜头与镜头素材需求

日期：2026-12-22。分支 `cursor/p02-shot-breakdown`。基线 `2197a96fbb6afce763ad25e57765e4fd4051cef2`。

本批只做：已审核脚本 → AI 拆镜头 → 镜头管理 → 素材需求 → 素材关联。不调用真实图片生成，不进入 FFmpeg。

## 1. 复用

- 文本模型继续走 `ai_adapter.complete_chat` 和既有 `AI_*` 配置。
- 提示词继续放 `prompts/`，本批新增 `prompts/director/shot-breakdown.md`。
- 素材文件、预览、审核继续用 P-02 第一批 `assets`、`storage/assets/`、`shot_image` 成果。
- 镜头键继续兼容 `assets.shot_key`，正式关联以新表为准。

## 2. 数据关系

- `shot_breakdowns`：一份已通过脚本对应一次当前拆镜头结果。`script_artifact_id` 唯一。
- `script_shots`：镜头序号、旁白、画面、场景、时长、景别、提示词、是否人工改过。
- `shot_material_requirements`：每个镜头一份图片素材需求。
- `shot_asset_links`：镜头与素材多对多。素材必须属于同一工作区、项目；选题必须一致。

素材需求状态按真实数据计算：

- `missing`：没有关联素材
- `linked`：已关联，尚未提交审核
- `submitted`：关联素材审核中
- `accepted`：关联素材已通过
- `rejected`：关联素材需修改

不写虚假的“已生成”。

## 3. 接口

- `POST /api/v1/artifact-versions/{artifact_id}/shot-breakdown`：仅 `script` 且 `accepted`。重复请求返回已有结果。`regenerate=true` 时若存在人工修改或已关联素材，必须 `confirm_replace=true`。
- `GET /api/v1/artifact-versions/{artifact_id}/shot-breakdown`
- `POST /api/v1/shot-breakdowns/{breakdown_id}/shots`：人工新增镜头
- `PATCH /api/v1/shots/{shot_id}`：改描述、时长、提示词
- `POST /api/v1/shot-breakdowns/{breakdown_id}/reorder`
- `DELETE /api/v1/shots/{shot_id}`：已关联素材时拒绝，需先解除关联
- `POST /api/v1/shots/{shot_id}/assets` / `DELETE /api/v1/shots/{shot_id}/assets/{asset_id}`
- `GET /api/v1/assets/{asset_id}/shots`

模型输出必须是 JSON，经 Pydantic 校验后才入库。超时、空内容、格式错误都不写镜头。失败整单回滚。

## 4. 页面

- 侧栏增加「镜头管理」`/shots`
- 内容成果页：已通过脚本可进入镜头管理
- 镜头页：拆分、列表、详情编辑、调序、增删、需求状态、选素材关联
- 素材页：显示已关联镜头，可跳回镜头页

## 5. 失败处理

- 未通过脚本：422 `script_not_accepted`
- 模型未配置：503 `ai_not_configured`
- 供应商失败：502 `ai_provider_error`
- 结构不合格：502 `ai_response_invalid`
- 受保护重拆：409 `shot_breakdown_protected`
- 跨项目关联：422 `shot_asset_mismatch`

## 6. 验收

- 已通过脚本可拆镜头并保存结构化结果
- 未通过脚本不能拆
- 人工编辑、调序、增删可保存重载
- 素材可关联、解除，跨项目被拒绝
- 重拆不静默覆盖人工内容和已关联素材
- 现有 P-01、P-02 第一批回归通过
- 迁移可回滚，不清空验收数据
