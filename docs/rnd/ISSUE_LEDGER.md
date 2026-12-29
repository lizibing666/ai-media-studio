# 研发问题台账

修订：2026-12-29。

| 编号 | 严重程度 | 状态 | 问题 | 处理 |
| --- | --- | --- | --- | --- |
| ISS-01 | P1 | 已关闭 | 建设开始时本云环境没有 Docker，且多数后端测试需要 `DATABASE_URL` 和已初始化的 local 工作区。 | 已增加 scripts/rnd/with-isolated-test-db.sh。未连接工作室 5432。本轮结果见 DELIVERY_REPORT.md。 |
| ISS-02 | P1 | 开放 | 当前 Cloud Agent 不能创建或改写 Cursor Automations，只能读取已有自动化元数据。 | 已记录三份现有自动化。新的定时闭环需项目所有者在 Automations 页面确认。 |
| ISS-03 | P1 | 开放 | DeepSeek Codex 独立审查通道未接入当前 Worker 模型列表。 | 审查包已包含完整过滤源码快照和 CODEX_REVIEW_INSTRUCTIONS.md。自动上传通道未实现。Codex 审查完成前，不得把其他模型结果写成 Codex 审查。 |
| ISS-04 | P2 | 开放 | 仓库原先没有 GitHub Actions。 | 已新增 rnd-checks 工作流，含 rnd、backend、frontend。是否设为合并必需项由项目所有者决定。 |
| ISS-05 | P2 | 开放 | `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 仍写着配音分支未合并。 | 以 `main` 上 `bcd52c0` 已合并 PR #5 为准。产品台账需后续单独修订，避免和本研发体系 PR 混在一起扩大范围。 |
| ISS-06 | P1 | 已关闭 | PR #7 后端 CI 失败：GitHub runner 没有 `ffmpeg`，42 个配音用例在准备测试音频时出错。前端 CI 已通过。 | ea3fb76 在后端 CI 安装 ffmpeg，该提交的后端 CI 已通过。整改后 run-checks.sh 还会预先检查 ffmpeg 和 ffprobe。 |
| ISS-07 | P1 | 待复审 | 首轮独立审查所用的 Cloud Agent 会话中，仓库 beforeShellExecution Hook 没有拦截命令。 | 配置路径符合官方文档。整改会话中新旧 Shell 和读取 Hook 均实际生效。加载时机可能因会话而异，Hooks 仍按辅助防护对待。待复审确认。 |
| ISS-08 | P1 | 待复审 | 旧 Hook 脚本靠子串匹配，可被参数换位、+refspec、嵌套路径和解释器读取绕过。 | 重写为分词判定并补充回归测试。动态拼接的字符串和非 Shell 工具仍不在覆盖范围内。 |
| ISS-09 | P2 | 待复审 | 旧审查包漏掉相对路径 storage/ 媒体，diff 未过滤，密钥扫描可被前缀绕过且豁免覆盖整个文件。 | 重写打包和逐行扫描逻辑。 |
| ISS-10 | P2 | 待复审 | 独立审查分离和恢复授权只靠文本约束。 | 增加 record-review.sh、prepare-pr.sh 和恢复授权参数。身份仍为自报。 |
| ISS-11 | P2 | 待复审 | 迁移拦截原先只识别命令里出现的 5432。 | alembic upgrade、downgrade、stamp 默认拒绝，仅放行命令中明确给出的隔离测试库。 |
| ISS-12 | P3 | 待复审 | .cursor/worktrees.json 的字符串路径相对于配置文件解析，原配置指向了错误位置。 | 改为命令数组。 |
| ISS-13 | P3 | 开放 | CI 使用的 actions/checkout@v4、setup-python@v5、setup-node@v4 提示基于已弃用的 Node 20。 | 本轮未升级动作版本，留待后续处理。 |
