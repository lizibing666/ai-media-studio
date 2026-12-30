---
name: rnd-independent-review
description: 按独立审查流程核对改动。审查者必须与开发者不是同一 Agent。
---

# 独立审查

1. 确认当前 Agent 没有参与本次开发。若参与了，停止并改派。
2. 使用独立上下文：单独的 Cloud Agent 会话或独立 checkout。不要沿用开发会话的工作区。
3. 接收审查 ZIP，并在独立 checkout 中检出 `meta/HEAD.txt` 记录的已推送提交。
4. 运行 `scripts/rnd/record-review.sh fingerprint`，核对它与 `meta/FINGERPRINT.txt`、`logs/latest.json` 中的指纹一致。
5. 自行阅读 diff、调用链、测试和日志。开发报告只作线索，不能只复述开发结论。
6. 按 `.cursor/agents/independent-reviewer.md` 审查。只读子 Agent 需要的检查由测试 Agent 执行。
7. 导出结论文件：`scripts/rnd/record-review.sh export --task <编号> --developer <开发者> --reviewer <审查者> --conclusion <结论> --fingerprint <指纹> --output /tmp/review-result.json --no-push`。多个开发者用逗号分隔。
8. 把结论文件交回开发侧，由开发侧运行 `scripts/rnd/record-review.sh import <文件> --task <编号>`。
9. 身份是自报的。Cursor 审查不能写成 DeepSeek Codex 审查。Codex 与 DeepSeek 审查调用当前暂停。
10. 不通过则退回开发整改，整改后必须再由独立审查复审。通过也只是建议，不合并 PR。
