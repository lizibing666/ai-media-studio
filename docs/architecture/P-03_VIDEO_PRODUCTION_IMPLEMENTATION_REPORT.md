# P-03 第一批实施记录：视频生产任务链路

日期：2026-12-23。分支 `cursor/ai-media-studio-mvp-workflow-1a6d`。基线 `6b7c76b8dee14e51d5737198e1a9dc4e1df98f8f`。

本批实现最小视频生产任务：按选题创建任务、检查镜头图片、刷新和取消。不配音，不生成字幕，不调用 FFmpeg，不调用真实付费 API。任务 `ready` 只表示必填镜头图片已通过，不是成片成功。

## 完成范围

- 新表 `video_production_jobs`，同步创建 `draft` 状态的 `video_tasks`。
- 状态只有 `blocked`、`ready`、`cancelled`。
- 同一选题同时只保留一条未取消任务。重复创建返回已有任务。
- 读取任务时按当前未归档镜头图片重算状态，避免页面同时显示互相矛盾的就绪结果。
- 取消任务时同步取消关联视频任务。
- 页面入口 `/productions`，明确写出配音、字幕和 FFmpeg 尚未接入。

## 数据与迁移

迁移：`f3a81c6d2e90`，修订自 `e7c2b19a4f31`。降级只删除生产任务表，不清理验收数据，也不改 VideoTask 状态机。本云环境只在一次性测试库执行了升级和回滚，没有操作产品负责人本机工作室库。

## 接口

- `GET /api/v1/content-ideas/{idea_id}/video-production-readiness`
- `POST /api/v1/content-ideas/{idea_id}/video-productions`
- `GET /api/v1/projects/{project_id}/video-productions`
- `GET /api/v1/video-productions/{job_id}`
- `POST /api/v1/video-productions/{job_id}/refresh`
- `POST /api/v1/video-productions/{job_id}/cancel`

## 测试

- 后端全量：`pytest`，494 passed，2 skipped。跳过项是 `test_init_workspace.py`，因为当前测试库已有项目，删除本地工作区会破坏保留数据。
- 前端全量：`vitest`，105 passed。
- 类型检查：`vue-tsc -b` 通过。
- 生产构建：`vite build` 通过。
- 迁移在一次性测试库完成 upgrade / downgrade / upgrade。
- 浏览器核对 `/productions`：无已通过脚本时显示阻塞，创建按钮禁用，页面写明任务就绪不等于成片成功。

测试使用本地上传样例和本地拆镜头桩，没有调用真实付费 API，也没有生成视频文件。

## 未完成与风险

- 真实付费出图仍待产品负责人在本机配置 `IMAGE_*` 后单独验收。
- 配音、字幕、FFmpeg 成片、成片审核和发布仍未实现。
- 本批没有把生产任务 `ready` 写成成片成功。
