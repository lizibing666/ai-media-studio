# 研发状态

修订：2026-12-29。本文件记录仓库研发进度，不代替产品验收。

## 当前基线

- 默认分支：`main`
- 最新已核对的 `main` 提交：`1a9f091`（`origin/main` 截至 2026-12-29）
- 研发体系验证 PR：**#8**，分支 `cursor/rnd-system-verify-6744`（送审中）
- 历史 PR #7（`cursor/ai-rnd-system-6744`）：任务 **RND-01** 已标为已完成；能力在 #8 延续
- **macOS 云主机**（非用户本机）：`run-checks --rnd` 与 `pack --prepare` 通过；**无 Docker**，隔离库未跑。详见 Project store `internal/ai-rnd-system/macos-cloud-verify/report.md`

## 产品闭环

以 `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 为准，其中配音状态已过期，见 ISS-05。配音代码已合入。字幕、FFmpeg 成片、成片审核、发布和 n8n 仍未实现。真实付费出图和配音尚未验收。

## 研发体系

首轮体系在 PR #7 上经 Cursor 独立审查；当前轮次在 **PR #8** 做云端可执行性整改（`cloud-bootstrap`、`pr-pipeline` 闸门、`rnd-state` 共享状态、DeepSeek 桩）。**不宣布体系已上线**，待 #8 独立审查。

## 控制

见 `docs/rnd/LOOP.md` 与 `scripts/rnd/rnd-state.sh show`。共享分支不存在时视为 `paused`。首次创建只能由带所有者授权说明的 resume 触发。

<!-- rnd:auto:begin -->
## 自动刷新状态

- 刷新时间：2026-12-29 15:34:11 Asia/Shanghai
- 分支：`cursor/rnd-system-verify-6744`；刷新时 HEAD：`2f3520d06070d68c58b9a47dd488bc82b41eeeaa`
- 控制开关：`paused`
- 任务：待审查 1，待授权 8，已完成 2
- 问题：开放 16，已关闭 10
- 独立审查：本工作区没有登记独立审查记录。

### 最近一轮检查

- 检查轮次：`20261229-152941-80132`（2026-12-29 15:34:11 Asia/Shanghai）
- 范围：`all`；结果：**PASS**
- 检查时 HEAD：`2f3520d06070d68c58b9a47dd488bc82b41eeeaa`
- 检查时指纹：`sha256:cb7a658902cf529b5dff33cbb457b3ff944a6d1e06d8c5a89e05386410ff9c23`
- rnd：PASS Ran 66 tests in 82.680s
- backend-prereq：PASS ffmpeg and ffprobe found
- backend：PASS 543 passed, 1 warning in 167.38s (0:02:47)
- vitest：PASS Tests  111 passed (111)
- typecheck：PASS
- build：PASS
<!-- rnd:auto:end -->
