# 自动研发控制开关

mode: paused
updated: 2026-12-29 14:30:21 Asia/Shanghai
last_reason: 项目所有者要求仅验证研发体系，产品研发暂停
owner_authorization: none

本文件是自动研发的暂停与恢复开关。Agent 每次启动闭环前必须先读这里。它随分支提交，只对当前 checkout 生效，不会同步到其他 checkout 或 `main`。

- `mode: running`：允许在已授权范围内继续拆解、开发、测试、修复、准备审查包和更新台账。
- `mode: paused`：停止选择新任务。已经开始且不会扩大范围的检查可以收尾，但不得开新开发。

当前默认暂停，因为本研发体系变更尚未获得项目所有者合并，下一产品批次（字幕、FFmpeg 成片、真实付费验收）也需要单独授权。

## 暂停

```bash
scripts/rnd/set-control.sh pause "项目所有者要求暂停"
```

也可以直接把上面的 `mode` 改成 `paused`。已配置的 Cursor Automations 需要在 Automations 页面关闭，仓库脚本不能代替该开关。

## 恢复

```bash
scripts/rnd/set-control.sh resume --owner-authorization "项目所有者、时间和授权范围"
```

缺少 `--owner-authorization` 时脚本拒绝恢复。授权说明由调用方自报，脚本无法验证真人身份。`scripts/rnd/next-task.sh` 在非 `running` 状态下拒绝选择任务。

恢复后仍须遵守安全规则：不 force push、不操作正式库、不调用真实付费 API。合并须满足 `scripts/rnd/prepare-pr.sh`、`run-checks.sh --all`、独立审查与 CI（rnd/backend/frontend）闸门；使用 `scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>`（默认 dry-run）。Agent Shell 不得直接 `gh pr merge`。
