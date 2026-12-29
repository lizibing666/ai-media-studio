# 研发体系交付报告

修订：2026-12-29。这是第二轮整改的开发自检记录，不是独立审查，也不是最终验收。

## 本轮整改

- 后端测试说明统一要求经 `scripts/rnd/run-checks.sh --backend` 或 `scripts/rnd/with-isolated-test-db.sh`，Hook 拒绝直接运行 pytest。
- 闭环顺序统一到 `docs/rnd/LOOP.md`。四份状态台账不计入指纹，远程审查结论可以导出并在开发侧导入。
- 允许只快进的更新和在功能分支上合并 `origin/main`，并修复命令替换内 heredoc 的解析。
- 收紧若干 Hook 绕过写法，保留审查包可执行位，统一授权说明长度。
- `b27bce8` 的 GitHub Actions 三个任务已通过。之后提交的结果以 PR 页面为准。

## 已验证（开发自测）

- 研发脚本和 Hook 脚本的回归测试，包括远程 checkout 导出、开发侧导入和状态回写后闸门仍有效。
- 隔离库后端测试和前端检查，结果见下方自动生成的数据。
- 审查包过滤、密钥扫描和可执行位保留。

## 仅配置，未在宿主中验证

- `.cursor/agents/`、`.cursor/skills/`、`.cursor/commands/` 的宿主加载。
- `.cursor/worktrees.json` 由 Agents Window 自动执行。
- macOS 环境下的运行。
- Hook 不保证在每个 Cloud Agent 会话中加载。

## 未实现

- DeepSeek Codex 审查及其自动通道
- 改写或关闭 Cursor Automations
- 身份密码学证明、自动创建 PR、非 Shell 工具拦截
- 跨 checkout 的统一暂停
- 字幕、FFmpeg 成片和真实付费验收
