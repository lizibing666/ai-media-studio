---
name: rnd-independent-review
description: 按独立审查流程核对改动。审查者必须与开发者不是同一 Agent。
---

# 独立审查

1. 确认当前 Agent 没有参与本次开发。若参与了，停止并改派。
2. 生成或接收审查 ZIP：`scripts/rnd/pack-review-zip.sh`。
3. 使用 `.cursor/agents/independent-reviewer.md` 的规则审查。
4. 记录审查者身份。Cursor 审查不能写成 DeepSeek Codex 审查。
5. 不通过则退回整改。通过也只是建议，不合并 PR。
