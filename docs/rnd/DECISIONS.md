# 研发决策记录

修订：2026-12-29。

## D-01 研发角色放在 `.cursor/agents/`

`agents/` 继续只保留研究、策划、写作、审阅的内容生产职责。编码研发角色使用 Cursor 项目子代理，不引入新的 Agent 框架。

## D-02 不把 `.env` 复制进 worktree

worktree 安装依赖，但不复制密钥文件。需要本地密钥的人工验收由项目所有者在本机完成。

## D-03 默认暂停自动研发

体系落地不等于已经获得连续开发授权。字幕、成片、真实付费验收和正式库迁移仍要项目所有者批准。因此共享开关默认为 `paused`。`docs/rnd/CONTROL.md` 只保留说明，权威状态在 `origin/rnd-state`。

## D-04 不自动合并（已被 D-18 取代）

历史决定：PR 可以创建和更新，合并只由项目所有者执行。现行规则见 D-18 与 `docs/rnd/LOOP.md`。

## D-05 审查包不进 Git

审查 ZIP 含 diff 和文档快照，输出到 `tmp/review-packages/`。根目录 `/*.zip` 已被忽略。

## D-06 现有 Automations 保持原样

已有三份启用中的自动化：自动测试员、自主研发试运行、进度管家。本次没有改它们的触发器或提示词，因为当前环境不能安全改写自动化配置。

## D-07 Hooks 采用基于分词的纵深防护

Hook 判定放在 scripts/rnd/lib/hook_policy.py，只识别命令文本。不配置 stop Hook，避免自动追加后续消息突破 paused。

## D-08 审查记录与检查结果绑定代码树指纹

审查记录存于被忽略的 tmp/rnd-state/，并写入共享分支 rnd-state。身份由调用方自报，闸门只约束流程。

## D-09 审查包包含过滤后的完整源码快照

外部审查者无需访问原仓库即可阅读调用链。凭据路径、媒体、符号链接和二进制文件被排除，并对包内全部文本逐行扫描。

## D-10 任务选择要求显式已授权

TASK_LEDGER 增加授权列。next-task.sh 只选未开始且已授权的任务。产品后续任务均为待授权。

## D-11 Commands 与 Skills 使用不同名称

Skills 保留 rnd-* 名称供流程自动发现，Commands 改用动词开头的名称并写明前置条件、步骤和失败处理。

## D-12 测试进程覆盖本机配置

运行检查时用进程环境变量把 AI、IMAGE、TTS、WORKFLOW 等配置恢复为 Settings 默认值，使测试不继承本机 .env 中的真实配置。

## D-13 状态台账不计入审查指纹

docs/rnd/STATUS.md、DELIVERY_REPORT.md、TASK_LEDGER.md、ISSUE_LEDGER.md 排除出树哈希，使检查结果和审查结论可以回写而不失效。任务状态列和授权列都不进入指纹。权威任务状态和授权在 origin/rnd-state。流程说明集中到 docs/rnd/LOOP.md。

## D-14 远程审查通过可携带结论文件回传

送审前必须提交并推送被审提交。远程审查者在同一提交的干净 checkout 中导出结论文件，开发侧导入时从该提交复算指纹。

## D-15 允许只快进更新和向功能分支合并 origin/main

用于同步 main 和解决冲突。仍禁止在本地把其他分支合并进 main、禁止 rebase 和 force push。把功能分支合入 main 只通过 PR 闸门，见 D-18。

## D-16 后端 pytest 只能经隔离库脚本运行

conftest.py 的夹具是按需的，部分测试使用默认数据库配置。Hook 拒绝直接运行 pytest，CI 通过 scripts/rnd/run-checks.sh --backend 运行。

## D-17 Cursor Cloud environment.json

仓库 `.cursor/environment.json` 使用 `install` 调用 `scripts/rnd/cloud-bootstrap.sh`（venv、ffmpeg、docker.io、ACL）。权威任务状态和授权以 `origin/rnd-state` 为准；`docs/rnd/TASK_LEDGER.md` 是镜像。`tmp/` 重启后可能为空。流程见 `docs/rnd/LOOP.md`。

## D-18 自动合并闸门授权（项目所有者）

- **时间**：2026-12-29 14:20 Asia/Shanghai
- **授权**：在共享开关为 `running`、独立审查 `approved`、`run-checks.sh --all` PASS、全部 CI 完成且必需项 SUCCESS、且 `merge-if-ready --task <编号>` dry-run 通过时，允许 Cloud Agent 通过平台 PR 管理工具合并，并把合并绑定到闸门输出的 `expected_head_sha`。`paused` 时一律拒绝合并。
- **边界**：不自动合并未授权任务；任务授权以共享状态为准；共享调度状态只存在 orphan 分支 `rnd-state`。平台合并必须绑定闸门输出的 `expected_head_sha`。本 PR 合并后共享开关必须保持 `paused`。

## D-19 独立审查默认走 Cursor，暂停 Codex 与 DeepSeek 调用

- **时间**：2026-12-29
- **决定**：云端独立审查默认由另一个 Cursor Cloud Agent 在独立上下文中执行。开发 Agent 与审查 Agent 必须分离。审查不通过时开发整改，再由独立审查复审。Codex 与 DeepSeek 审查调用暂停。流程见 `docs/rnd/CODEX_REVIEW.md` 与 `docs/rnd/LOOP.md`。
- **边界**：不把 Cursor 审查写成 DeepSeek Codex 审查。不执行 `invoke-ai-review.sh run`。不把开发自测写成独立审查。
