# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`bcd52c0`，合并 PR #5 配音批次
- 研发体系 PR：#7，分支 `cursor/ai-rnd-system-6744`，尚未合并
- GitHub Actions：`b27bce8` 上 rnd、backend、frontend 均已通过。后续提交以 PR 页面的检查结果为准

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

`baa3d21` 首轮审查和 `b27bce8` 复审都未建议合并。第二轮整改修正了后端测试隔离说明，统一了闭环顺序，增加了远程审查结论的导出导入，并放开了受限的分支同步。状态为待复审。项目所有者合并前，不把本体系写成已上线。

## 控制

见 `docs/rnd/CONTROL.md`。本 checkout 为 `paused`。
