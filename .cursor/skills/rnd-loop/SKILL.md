---
name: rnd-loop
description: 运行 AI Media Studio 自主研发闭环：读状态、选任务、开发、测试、审查包、台账和下一任务。
---

# 自主研发闭环

按 `docs/rnd/LOOP.md` 的顺序执行。共享开关不是 `running` 时停止自动推进。`paused` 时 `progress.sh boot` 退出码 3 并 `refuse`。

独立审查见 `docs/rnd/CODEX_REVIEW.md`。开发 Agent 与审查 Agent 必须分离；审查使用独立上下文。不通过则开发整改后再独立复审。Codex 与 DeepSeek 审查调用当前暂停。
