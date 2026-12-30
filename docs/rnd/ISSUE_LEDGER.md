# 研发问题台账

修订：2026-12-30。

| 编号 | 严重程度 | 状态 | 问题 | 处理 |
| --- | --- | --- | --- | --- |
| ISS-01 | P1 | 已关闭 | 建设开始时本云环境没有 Docker，且多数后端测试需要 `DATABASE_URL` 和已初始化的 local 工作区。 | 已增加 scripts/rnd/with-isolated-test-db.sh。未连接工作室 5432。本轮结果见 DELIVERY_REPORT.md。 |
| ISS-02 | P1 | 开放 | 当前 Cloud Agent 不能创建或改写 Cursor Automations，只能读取已有自动化元数据。 | 已记录三份现有自动化。新的定时闭环需项目所有者在 Automations 页面确认。 |
| ISS-03 | P1 | 开放 | Codex 与 DeepSeek 独立审查通道未接入，且本阶段暂停调用。 | 默认审查路径改为 Cursor 独立审查，见 `docs/rnd/CODEX_REVIEW.md`。`invoke-ai-review.sh` 保持默认关闭。不执行真实审查调用。 |
| ISS-04 | P2 | 开放 | 仓库原先没有 GitHub Actions。 | 已新增 rnd-checks 工作流，含 rnd、backend、frontend。是否设为合并必需项由项目所有者决定。 |
| ISS-05 | P2 | 开放 | `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 仍写着配音分支未合并。 | 以 `main` 上 `bcd52c0` 已合并 PR #5 为准。产品台账需后续单独修订，避免和本研发体系 PR 混在一起扩大范围。 |
| ISS-06 | P1 | 已关闭 | PR #7 后端 CI 失败：GitHub runner 没有 `ffmpeg`，42 个配音用例在准备测试音频时出错。前端 CI 已通过。 | ea3fb76 在后端 CI 安装 ffmpeg，该提交的后端 CI 已通过。整改后 run-checks.sh 还会预先检查 ffmpeg 和 ffprobe。 |
| ISS-07 | P1 | 开放 | 首轮独立审查所用的 Cloud Agent 会话中，仓库 beforeShellExecution Hook 没有拦截命令。 | 接受的限制。Hook 是辅助防护，不保证每个会话加载，从 main 启动再切分支的会话可能不加载。 |
| ISS-08 | P1 | 已关闭 | 旧 Hook 脚本靠子串匹配，可被参数换位、+refspec、嵌套路径和解释器读取绕过。 | 首轮整改已修复，b27bce8 复审确认原问题关闭。 |
| ISS-09 | P2 | 已关闭 | 旧审查包漏掉相对路径 storage/ 媒体，diff 未过滤，密钥扫描可被前缀绕过且豁免覆盖整个文件。 | 首轮整改已修复，b27bce8 复审确认原问题关闭。 |
| ISS-10 | P2 | 已关闭 | 独立审查分离和恢复授权只靠文本约束。 | 第二轮整改增加远程审查导出导入、统一闭环顺序并核对 --require-review 任务编号。身份仍为自报。 ade02bc 复审确认关闭。 |
| ISS-11 | P2 | 已关闭 | 迁移拦截原先只识别命令里出现的 5432。 | 首轮整改已修复，b27bce8 复审确认原问题关闭。 |
| ISS-12 | P3 | 已关闭 | .cursor/worktrees.json 的字符串路径相对于配置文件解析，原配置指向了错误位置。 | 首轮整改已修复，b27bce8 复审确认原问题关闭。 |
| ISS-13 | P3 | 开放 | CI 使用的 actions/checkout@v4、setup-python@v5、setup-node@v4 提示基于已弃用的 Node 20。 | 本轮未升级动作版本，留待后续处理。 |
| ISS-14 | P1 | 已关闭 | 后端规则和角色说明错误地声称 conftest.py 会隔离全部后端测试，直接运行 pytest 可能连到工作室库。 | 说明改为必须经隔离库脚本，Hook 拒绝直接 pytest。 ade02bc 复审确认关闭。 |
| ISS-15 | P2 | 已关闭 | 审查闸门缺少远程回传路径，台账回写会使指纹失效，闭环顺序说明不一致。 | 新增 docs/rnd/LOOP.md、状态台账白名单和结论文件导出导入。 ade02bc 复审确认关闭。 |
| ISS-16 | P2 | 已关闭 | Hook 禁止所有 pull 和合并，且无法解析 $(...) 内含引号的 heredoc。 | 放开只快进更新和向功能分支合并 origin/main，修复 heredoc 解析。 ade02bc 复审确认关闭。 |
| ISS-17 | P3 | 开放 | Hook 仍可被部分写法绕过。 | 已收紧变量推送目标、python 组合标志、alembic autogenerate、init_workspace、git switch -C、git branch -D main 和 git worktree remove --force。get_settings() 打印数据库地址、.e?v 通配、递归 grep、jq -n env、git send-pack、curl 调用 GitHub merge API 仍未处理。 隔离库包裹内的 env -i pytest 仍放行。 |
| ISS-18 | P3 | 开放 | Hook 会误拦提交说明或搜索中的环境文件名、$PASS 等普通变量、jq 的 .key、含 merge 字样的只读 gh api，以及组合命令中的供应商域名搜索。 | 后续排期。 |
| ISS-19 | P3 | 开放 | 密钥扫描漏掉小写无引号密码、裸 token、连字符键名以及以 $、<、{ 开头的值。 | 后续收紧时需同时控制误报。 |
| ISS-20 | P3 | 开放 | 局部检查会覆盖 latest.json，闸门要求一次 --all 全过；test_image_generation 的下载重试用例偶发失败，前端高负载时偶发超时。 | 后续排期。遇到偶发失败时重跑失败套件并如实记录。 |
| ISS-21 | P3 | 开放 | CI 的 rnd 任务失败时不输出日志尾部，成功时各任务不显示通过数量。 | 后续排期。 |
| ISS-22 | P3 | 开放 | 开关文件只对当前 checkout 生效，没有跨 checkout 的统一暂停。 | 已在文档中说明，后续视需要处理。 |
| ISS-23 | P3 | 开放 | Hook 的分支跟踪状态在整条命令中共用，跨 worktree 或切换失败的组合命令可能误判当前分支。 | 后续按仓库根目录记录并只信任成功的切换。 |
| ISS-24 | P3 | 开放 | main 的上游被改写后，部分只快进同步写法仍会放行；功能分支上的只快进合并接受任意目标。 | 后续统一核对上游为 origin/<当前分支>。 |
| ISS-25 | P3 | 开放 | worktree 同步 origin/main 后，所有权检查会把上游文件误报为越权修改。 | 后续改为相对最新 main 计算改动。 |
| ISS-26 | P3 | 已关闭 | 闭环细节未写全：隔离库示例不产出指纹，仅在功能分支恢复开关会被新分支重置，合并后标记已完成未指明分支。 | LOOP.md 已写明共享开关、功能分支收尾和检查指纹。 |
| ISS-27 | P2 | 开放 | `AUTOMATION_COORDINATOR.md` 曾写 paused 时可 `progress.sh boot`，与实测不符。总控 Automation 仍是草稿，未创建、未启用。 | 文档已按 LOOP 改正：paused 时 boot 与 bootstrap 预期退出码 3 并 refuse，不是只读成功。paused 巡检改走独立的 `scripts/rnd/inspect.sh`，巡检本身不执行 boot 或 bootstrap。本环境只能读 Automation 元数据，不能创建或启用。核对见 `docs/rnd/AUTOMATIONS.md`。 |
| ISS-28 | P3 | 开放 | PR #14 与尚未合并的 PR #12 仍有后续合并冲突风险：`RESUME_TEST_PLAN.md`、`STATUS.md`、`DELIVERY_REPORT.md`、`TASK_LEDGER.md`。 | 本轮不合并两边。PR #14 作为单一合入候选。不关闭 PR #12 或 PR #13。 |
| ISS-29 | P3 | 开放 | `STATUS.md` 与 `DELIVERY_REPORT.md` 自动段仍是 2026-12-29 的旧自检摘要。 | 手工段已记录 PR #14 HEAD `1b4ad3d` 审查回写。自动段未把 RND-VERIFY 标为已完成，也没有把模拟写成验收通过。 |
| ISS-30 | P3 | 已关闭 | `RESUME_TEST_PLAN.md` 回滚第 3 步未点名 `dispatch-plan.sh`。 | 回滚步骤已点名 `bootstrap-from-git.sh` 与 `dispatch-plan.sh`。方案仍尚未执行。 |
| ISS-31 | P3 | 已关闭 | `bootstrap-from-git.sh` 在 paused 时内部 boot 退出码 3，但脚本自身仍退出 0，并继续打印后续派发步骤。 | 已改为 boot 非 0 时脚本以同一退出码结束；paused 时不再把 dispatch 写成下一步。回归测试见 `scripts/rnd/tests/test_bootstrap.py`。 |
| ISS-32 | P3 | 开放 | PR #14 CI 三项各有 1 条 annotation，对应既有 Node.js 20 弃用一类提示。 | 与 ISS-13 同类。本轮不升级 Actions 版本。 |
| ISS-33 | P3 | 开放 | 独立审查在 detached worktree 中导出时，结论文件 `branch` 字段为 `HEAD`。 | `head` 与指纹正确。不影响本轮 approved 建议。 |
| ISS-34 | P3 | 开放 | 本轮独立审查未收到审查 ZIP，改为直接检出已推送的被审 HEAD 并复算指纹。 | 审查者已自行复跑 `--all`。完整 ZIP 仍可按打包命令补交。 |
| ISS-35 | P3 | 已关闭 | `RESUME_TEST_PLAN.md` 建议步骤第 9 步仍只写确认 dispatch / boot / merge-if-ready 再次拒绝，未点名 `bootstrap-from-git.sh` 与 `dispatch-plan.sh`。 | 建议步骤第 9 步已点名 `bootstrap-from-git.sh` 与 `dispatch-plan.sh`。方案仍尚未执行。 |
| ISS-36 | P3 | 已关闭 | `scripts/rnd/lib/dispatch_plan.py` 的 LOOP 第 1 步 paused 说明仍写允许只安装依赖和读取状态。 | 已改为 paused 时 `bootstrap-from-git.sh` 退出码 3，停止自动推进。 |
| ISS-37 | P3 | 已关闭 | `AUTOMATION_COORDINATOR.md` 触发建议段仍只点名 `progress.sh boot` 与 `dispatch-plan.sh` 在 paused 时退出码 3。 | 触发建议段已点名 `bootstrap-from-git.sh` 退出码非 0 必须停止。草稿仍未启用。 |
