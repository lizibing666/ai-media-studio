# Cursor Automations 评估

修订：2026-12-29。

## 已存在且启用

| 名称 | ID | 页面 |
| --- | --- | --- |
| AI媒体工作室自动测试员 | `7c4795da-8de6-4f68-af08-382b0dcefc76` | https://cursor.com/automations/7c4795da-8de6-4f68-af08-382b0dcefc76 |
| AI Media Studio 自主研发能力试运行 | `60c18892-fad1-48d1-aa1f-a417c7a0c994` | https://cursor.com/automations/60c18892-fad1-48d1-aa1f-a417c7a0c994 |
| AI媒体工作室项目进度管家 | `f6d4ff37-f6f1-4eb2-b767-5fa4ed2b9234` | https://cursor.com/automations/f6d4ff37-f6f1-4eb2-b767-5fa4ed2b9234 |

这些自动化已经能按后台和定时方式启动 Cloud Agent。`main` 上最近一次「自动测试员」检查为成功。

## 当前环境能做和不能做的事

- 能读取自动化是否启用、名称和页面地址。
- 不能在本 Worker 里新建、编辑、暂停或删除 Automations。没有对应的写入工具。
- 共享开关在 `origin/rnd-state`，只能约束遵守该状态的 Agent，不能代替 Automations 页面上的开关。`docs/rnd/CONTROL.md` 只保留说明。

## 建议的自动化分工

在项目所有者于 Automations 页面确认之前，不新增付费运行。

1. 进度管家：只读状态并更新报告，不改业务代码，不合并。
2. 自动测试员：在 PR 推送后跑检查，失败只报告或开修复，不合并。
3. 自主研发试运行：仅当共享开关为 `running` 且任务已授权时继续。遇到待授权事项立即停止。流程见 `docs/rnd/LOOP.md`。

暂停自动研发时，项目所有者需要同时：

1. 运行 `scripts/rnd/set-control.sh pause "原因"`
2. 在 Automations 页面关闭不希望继续触发的自动化
