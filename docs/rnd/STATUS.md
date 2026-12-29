# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`bcd52c0`，合并 PR #5 配音批次
- 研发体系 PR：#7，分支 `cursor/ai-rnd-system-6744`，尚未合并
- GitHub Actions：`ea3fb76` 上 backend 和 frontend 均通过。整改提交的 CI 结果待查看

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

首轮独立审查针对 `baa3d21`，结论为不建议通过。本次已按审查意见整改并完成开发自测，等待复审。项目所有者合并前，不把本体系写成已上线。各项验证状态见 `docs/architecture/AI_RND_SYSTEM.md`。

## 控制

见 `docs/rnd/CONTROL.md`。当前为 `paused`。
