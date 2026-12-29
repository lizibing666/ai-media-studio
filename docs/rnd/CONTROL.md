# 自动研发控制开关

本文件只保留说明。权威开关在共享分支 `origin/rnd-state` 的 `state.json`，由 `scripts/rnd/set-control.sh` 读写。共享分支尚不存在时，脚本把开关视为 `paused`。首次创建只能由带所有者授权说明的 `resume` 触发，创建后的初始模式是恢复后的 `running`。

默认暂停。本研发体系变更尚未获得项目所有者合并；下一产品批次也需要单独授权。

## 暂停

```bash
scripts/rnd/set-control.sh pause "项目所有者要求暂停"
```

`paused` 时不选择新任务，不写调度状态，不合并。已经开始且不会扩大范围的检查可以收尾。`record-review.sh export` 与 `import` 在暂停时仍可使用。

已配置的 Cursor Automations 需要在 Automations 页面关闭，仓库脚本不能代替该开关。

## 恢复

```bash
scripts/rnd/set-control.sh resume --owner-authorization "项目所有者、时间和授权范围"
```

缺少有效 `--owner-authorization` 时脚本拒绝恢复。授权说明由调用方自报。恢复不要求当前已有进行中任务。

恢复后流程见 `docs/rnd/LOOP.md`。自动合并授权见 `docs/rnd/DECISIONS.md` D-18。Agent Shell 不得直接 `gh pr merge`。
