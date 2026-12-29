# 研发问题台账

修订：2026-12-29。

| 编号 | 严重程度 | 状态 | 问题 | 处理 |
| --- | --- | --- | --- | --- |
| ISS-01 | P1 | 已关闭 | 建设开始时本云环境没有 Docker，且多数后端测试需要 `DATABASE_URL` 和已初始化的 local 工作区。 | 已增加 `scripts/rnd/with-isolated-test-db.sh`。本轮隔离库全量 pytest：543 passed。未连接工作室 `5432`。 |
| ISS-02 | P1 | 开放 | 当前 Cloud Agent 不能创建或改写 Cursor Automations，只能读取已有自动化元数据。 | 已记录三份现有自动化。新的定时闭环需项目所有者在 Automations 页面确认。 |
| ISS-03 | P1 | 开放 | DeepSeek Codex 独立审查通道未接入当前 Worker 模型列表。 | 审查包和说明已准备。Codex 审查完成前，不得把其他模型结果写成 Codex 审查。 |
| ISS-04 | P2 | 开放 | 仓库原先没有 GitHub Actions。 | 本分支新增检查工作流。是否设为合并必需项由项目所有者决定。 |
| ISS-05 | P2 | 开放 | `docs/architecture/PRODUCTION_LOOP_LEDGER.md` 仍写着配音分支未合并。 | 以 `main` 上 `bcd52c0` 已合并 PR #5 为准。产品台账需后续单独修订，避免和本研发体系 PR 混在一起扩大范围。 |
| ISS-06 | P1 | 处理中 | PR #7 后端 CI 失败：GitHub runner 没有 `ffmpeg`，42 个配音用例在准备测试音频时出错。前端 CI 已通过。 | 在后端工作流中安装 `ffmpeg` 后重跑。这不是产品代码回归。 |
