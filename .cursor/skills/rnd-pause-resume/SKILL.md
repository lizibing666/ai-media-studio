---
name: rnd-pause-resume
description: 暂停或恢复仓库内的自动研发闭环。
---

# 暂停与恢复

暂停：

```bash
scripts/rnd/set-control.sh pause "原因"
```

恢复需要所有者的明确授权说明：

```bash
scripts/rnd/set-control.sh resume --owner-authorization "所有者、时间和授权范围"
```

授权说明由调用方自报，脚本无法验证真人身份。不得编造授权说明。

权威开关在 `origin/rnd-state`。`CONTROL.md` 只保留说明。仓库开关不能关闭 Cursor Automations。定时任务要在 Automations 页面单独关闭或打开。
