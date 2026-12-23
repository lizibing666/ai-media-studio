# P-03 第一批实施计划：视频生产任务链路

日期：2026-12-23。分支 `cursor/ai-media-studio-mvp-workflow-1a6d`。基线 `6b7c76b8dee14e51d5737198e1a9dc4e1df98f8f`。

本批只做：已通过脚本和镜头 → 检查镜头图片是否审核通过 → 创建视频生产任务 → 刷新就绪状态 → 取消任务。不配音，不生成字幕，不调用 FFmpeg，不调用真实付费 API，不把任务 `ready` 写成成片成功。

## 1. 目标

在现有选题、脚本、镜头和图片素材之上，建立一条可查询、可刷新、可取消的最小生产任务。后续配音、字幕和剪辑都挂在这条任务上。

## 2. 复用

- 复用 `video_tasks` 作为成片任务容器，创建时状态保持 `draft`
- 复用已通过脚本、`shot_breakdowns`、`script_shots` 和镜头素材审核状态
- 复用本地工作区、项目锁和选题归属校验
- 不改 VideoTask 状态机，不改 OI-05 租约，不引入新服务

## 3. 数据

新表 `video_production_jobs`。迁移修订自 `e7c2b19a4f31`。

| 字段 | 说明 |
| --- | --- |
| content_idea_id | 所属选题。同一选题同时只允许一条未取消任务 |
| video_task_id | 同步创建的 `video_tasks` 行 |
| script_artifact_id | 创建时采用的已通过脚本 |
| breakdown_id | 该脚本当前拆镜头结果 |
| status | `blocked`、`ready`、`cancelled` |
| shot_count / required_shot_count / accepted_shot_count | 创建或刷新时的快照 |

`ready` 只表示每个必填镜头都有已通过且未归档的图片。读取任务时按当前镜头图片重算状态。它不是配音完成，也不是成片完成。

## 4. 接口

- `GET /api/v1/content-ideas/{idea_id}/video-production-readiness`
- `POST /api/v1/content-ideas/{idea_id}/video-productions`
- `GET /api/v1/projects/{project_id}/video-productions`
- `GET /api/v1/video-productions/{job_id}`
- `POST /api/v1/video-productions/{job_id}/refresh`
- `POST /api/v1/video-productions/{job_id}/cancel`

没有已通过脚本返回 422 `script_not_accepted`。没有拆镜头，或拆镜头结果里已经没有镜头，返回 422 `shot_breakdown_required`。归档项目或选题不能创建任务；就绪检查对这两种情况返回 `can_create: false`。重复创建返回已有未取消任务。响应不含密钥。

## 5. 页面

新增 `/productions`。可选择项目和选题，查看就绪检查、创建任务、刷新和取消。页面明确写出：配音、字幕和 FFmpeg 尚未接入。

## 6. 不做

- 不调用真实付费图片或语音 API
- 不生成音频、字幕或视频文件
- 不把工作流成功或任务 `ready` 描述成成片成功
- 不自动审核，不发布
