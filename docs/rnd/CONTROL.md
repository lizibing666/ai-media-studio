# 自动研发控制开关

本文件只保留说明。权威开关在共享分支 `origin/rnd-state` 的 `state.json`，由 `scripts/rnd/set-control.sh` 读写。共享分支尚不存在时，脚本把开关视为 `paused`。

首次在 GitHub 创建 orphan 分支 `rnd-state` 只能经脚本，且必须带有效 `--owner-authorization`（说明由调用方自报，脚本无法验证真人身份）：

- `init-paused`：仅在远程分支尚不存在时创建，写入 `control.mode: paused`，并从 `docs/rnd/TASK_LEDGER.md` 镜像任务说明。
- `resume`：分支不存在时也可创建，但写入 `control.mode: running`；分支已存在时只把开关改为 `running`。

`pause` 在分支不存在时不创建共享分支。其他写入在分支不存在时拒绝。

默认暂停。产品研发批次仍需单独授权。

2026-12-29：PR #9 已合入 `main`（`60684a3f1b55ccb73321696be3fcf7bffc588028`）。随后按所有者授权执行 `init-paused`，真实 `origin/rnd-state` 已创建，状态提交 `44be8a3378cfc5bfea822ccdc35a4afa40896857`，`control.mode` 为 `paused`。循环仍暂停，产品研发未启动。权威模式以 `scripts/rnd/rnd-state.sh show` 与 `git ls-remote --heads origin rnd-state` 为准，不要仅凭本文件推断已恢复研发。

## 首次初始化（paused）

```bash
scripts/rnd/set-control.sh init-paused --owner-authorization "项目所有者、时间和授权范围"
```

分支已存在时拒绝，不得改写现有状态。不得在 `init-paused` 之后未经审查就把共享状态写成已验收完成。

## 暂停

```bash
scripts/rnd/set-control.sh pause "项目所有者要求暂停"
```

`paused` 时不选择新任务，不写调度状态，不合并。`progress.sh boot` 在 `paused` 时退出码 3 并 `refuse`。已经开始且不会扩大范围的检查可以收尾。`record-review.sh export` 与 `import` 在暂停时仍可使用。

已配置的 Cursor Automations 需要在 Automations 页面关闭，仓库脚本不能代替该开关。

## 恢复

```bash
scripts/rnd/set-control.sh resume --owner-authorization "项目所有者、时间和授权范围"
```

缺少有效 `--owner-authorization` 时脚本拒绝恢复。授权说明由调用方自报。恢复不要求当前已有进行中任务。

恢复后流程见 `docs/rnd/LOOP.md`。自动合并授权见 `docs/rnd/DECISIONS.md` D-18。Agent Shell 不得直接 `gh pr merge`。
