---
name: rnd-pack-review
description: 生成不含密钥的独立审查 ZIP，并给出打包命令和产物路径。
---

# 审查包

任务一开始就准备打包命令：

```bash
scripts/rnd/pack-review-zip.sh
```

完成后再次打包，把 ZIP 路径交给独立审查者。确认包内没有 `.env`、密钥和真实媒体。不要把 ZIP 提交进 Git。
