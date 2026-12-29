# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`bcd52c0`，合并 PR #5 配音批次
- 研发体系 PR：#7，分支 `cursor/ai-rnd-system-6744`，尚未合并
- GitHub Actions：`ade02bc` 上 rnd、backend、frontend 均已通过。后续提交以 PR 页面的检查结果为准

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

`baa3d21` 首轮审查和 `b27bce8` 复审都未建议合并。第二轮整改修正了后端测试隔离说明，统一了闭环顺序，增加了远程审查结论的导出导入，并放开了受限的分支同步。独立审查者 `bc-872def09-efd6-5729-9744-913bf368d9ef` 于 11:37（上海时间）对 `ade02bc` 给出 approved，建议所有者考虑合并。项目所有者合并前，不把本体系写成已上线。

## 控制

见 `docs/rnd/CONTROL.md`。本 checkout 为 `paused`。

<!-- rnd:auto:begin -->
## 自动刷新状态

- 刷新时间：2026-12-29 11:33:16 Asia/Shanghai
- 分支：`cursor/ai-rnd-system-6744`；刷新时 HEAD：`c06587f50d563b72de6a53e2b75932971f614785`
- 控制开关：`paused`
- 任务：待审查 1，待授权 8，已完成 1
- 问题：开放 16，待复审 0，已关闭 10（11:40 按复审结论手工回写）
- 独立审查：Cursor 独立审查者 `bc-872def09-efd6-5729-9744-913bf368d9ef` 对 `ade02bc` 结论为 approved，指纹与被审代码树一致。这不是 DeepSeek Codex 审查，也不是所有者最终验收。

### 最近一轮检查

- 检查轮次：`20261229-113007-80422`（2026-12-29 11:33:13 Asia/Shanghai）
- 范围：`all`；结果：**PASS**
- 检查时 HEAD：`c06587f50d563b72de6a53e2b75932971f614785`
- 检查时指纹：`sha256:bcee381457a9f26f10a2a7264099e37189ce409ea47c05be0546cb5202b4202f`
- rnd：PASS Ran 31 tests in 10.542s
- backend-prereq：PASS ffmpeg and ffprobe found
- backend：PASS 543 passed, 1 warning in 155.40s (0:02:35)
- vitest：PASS Tests  111 passed (111)
- typecheck：PASS
- build：PASS
<!-- rnd:auto:end -->
