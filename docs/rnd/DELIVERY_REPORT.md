# 研发体系交付报告

修订：2026-12-29。这是第二轮整改的开发自检记录，并转录了独立审查者的结论。它不是最终验收。

## 本轮整改

- 后端测试说明统一要求经 `scripts/rnd/run-checks.sh --backend` 或 `scripts/rnd/with-isolated-test-db.sh`，Hook 拒绝直接运行 pytest。
- 闭环顺序统一到 `docs/rnd/LOOP.md`。四份状态台账不计入指纹，远程审查结论可以导出并在开发侧导入。
- 允许只快进的更新和在功能分支上合并 `origin/main`，并修复命令替换内 heredoc 的解析。
- 收紧若干 Hook 绕过写法，保留审查包可执行位，统一授权说明长度。
- `ade02bc` 的 GitHub Actions 三个任务已通过。之后提交的结果以 PR 页面为准。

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

<!-- rnd:auto:begin -->
## 自动生成的交付数据

- 生成时间：2026-12-29 11:33:16 Asia/Shanghai
- 性质：开发自检记录。
- 任务：RND-01 建设自主研发体系（待审查）
- 独立审查：Cursor 独立审查者 `bc-872def09-efd6-5729-9744-913bf368d9ef` 对 `ade02bc` 结论为 approved，指纹与被审代码树一致。这不是 DeepSeek Codex 审查，也不是所有者最终验收。

### 检查结果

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

### 未关闭问题

- ISS-02（P1，开放）：当前 Cloud Agent 不能创建或改写 Cursor Automations，只能读取已有自动化元数据。
- ISS-03（P1，开放）：DeepSeek Codex 独立审查通道未接入当前 Worker 模型列表。
- ISS-04（P2，开放）：仓库原先没有 GitHub Actions。
- ISS-05（P2，开放）：`docs/architecture/PRODUCTION_LOOP_LEDGER.md` 仍写着配音分支未合并。
- ISS-07（P1，开放）：首轮独立审查所用的 Cloud Agent 会话中，仓库 beforeShellExecution Hook 没有拦截命令。
- ISS-13（P3，开放）：CI 使用的 actions/checkout@v4、setup-python@v5、setup-node@v4 提示基于已弃用的 Node 20。
- ISS-17（P3，开放）：Hook 仍可被部分写法绕过。
- ISS-18（P3，开放）：Hook 会误拦提交说明或搜索中的环境文件名、$PASS 等普通变量、jq 的 .key、含 merge 字样的只读 gh api，以及组合命令中的供应商域名搜索。
- ISS-19（P3，开放）：密钥扫描漏掉小写无引号密码、裸 token、连字符键名以及以 $、<、{ 开头的值。
- ISS-20（P3，开放）：局部检查会覆盖 latest.json，闸门要求一次 --all 全过；test_image_generation 的下载重试用例偶发失败，前端高负载时偶发超时。
- ISS-21（P3，开放）：CI 的 rnd 任务失败时不输出日志尾部，成功时各任务不显示通过数量。
- ISS-22（P3，开放）：开关文件只对当前 checkout 生效，没有跨 checkout 的统一暂停。
- ISS-23（P3，开放）：Hook 的分支跟踪状态在整条命令中共用，跨 worktree 或切换失败的组合命令可能误判当前分支。
- ISS-24（P3，开放）：main 的上游被改写后，部分只快进同步写法仍会放行；功能分支上的只快进合并接受任意目标。
- ISS-25（P3，开放）：worktree 同步 origin/main 后，所有权检查会把上游文件误报为越权修改。
- ISS-26（P3，开放）：闭环细节未写全：隔离库示例不产出指纹，仅在功能分支恢复开关会被新分支重置，合并后标记已完成未指明分支。
<!-- rnd:auto:end -->
