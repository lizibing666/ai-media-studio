---
name: rnd-pack-review
description: 生成不含密钥的独立审查 ZIP，并给出打包命令和产物路径。
---

# 审查包

任务开始时准备打包命令，不生成 ZIP：

```bash
scripts/rnd/pack-review-zip.sh --prepare --task <编号>
```

全量检查通过、状态台账提交并把被审提交推送到远端后，执行输出的命令，把 ZIP 路径和被审提交 SHA 交给独立审查者。审查者必须是另一个 Agent，使用独立上下文。包内含过滤后的完整源码快照、diff、最近一轮日志和 `CODEX_REVIEW_INSTRUCTIONS.md`。确认包内没有凭据文件和媒体。不要把 ZIP 提交进 Git。Codex 与 DeepSeek 审查调用当前暂停。
