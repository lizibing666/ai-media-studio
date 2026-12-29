---
name: rnd-independent-review
description: 按独立审查流程核对改动。审查者必须与开发者不是同一 Agent。
---

# 独立审查

1. 确认当前 Agent 没有参与本次开发。若参与了，停止并改派。
2. 接收审查 ZIP，并在独立 checkout 中检出 `meta/HEAD.txt` 记录的已推送提交。
3. 运行 `scripts/rnd/record-review.sh fingerprint`，核对它与 `meta/FINGERPRINT.txt`、`logs/latest.json` 中的指纹一致。
4. 按 `.cursor/agents/independent-reviewer.md` 审查。只读子 Agent 需要的检查由测试 Agent 执行。
5. 导出结论文件：`scripts/rnd/record-review.sh export --task <编号> --developer <开发者> --reviewer <审查者> --conclusion <结论> --fingerprint <指纹> --output /tmp/review-result.json`。多个开发者用逗号分隔。
6. 把结论文件交回开发侧，由开发侧运行 `scripts/rnd/record-review.sh import <文件> --task <编号>`。
7. 身份是自报的。Cursor 审查不能写成 DeepSeek Codex 审查。
8. 不通过则退回整改。通过也只是建议，不合并 PR。
