---
name: rnd-independent-review
description: 按独立审查流程核对改动。审查者必须与开发者不是同一 Agent。
---

# 独立审查

1. 确认当前 Agent 没有参与本次开发。若参与了，停止并改派。
2. 生成或接收审查 ZIP：`scripts/rnd/pack-review-zip.sh --task <编号>`。
3. 核对审查包 `meta/FINGERPRINT.txt`、检查日志 `logs/latest.json` 和当前 `scripts/rnd/record-review.sh fingerprint` 是否一致。
4. 按 `.cursor/agents/independent-reviewer.md` 的规则审查。只读子 Agent 需要的检查由测试 Agent 执行。
5. 登记结论：`scripts/rnd/record-review.sh record --task <编号> --developer <开发者> --reviewer <审查者> --conclusion <结论> --fingerprint <指纹>`。多个开发者用逗号分隔。
6. 身份是自报的。Cursor 审查不能写成 DeepSeek Codex 审查。
7. 不通过则退回整改。通过也只是建议，不合并 PR。
