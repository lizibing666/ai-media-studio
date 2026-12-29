---
name: rnd-pause-resume
description: 暂停或恢复仓库内的自动研发闭环。
---

# 暂停与恢复

暂停：

```bash
scripts/rnd/set-control.sh pause "原因"
```

恢复：

```bash
scripts/rnd/set-control.sh resume "原因"
```

仓库开关不能关闭 Cursor Automations。定时任务要在 Automations 页面单独关闭或打开。
