# Cursor Automations 评估

修订：2026-12-29。本轮只读取已有 Automation 元数据，**没有**创建、启用、暂停或改写任何 Automation。总控 Automation **草稿未启用**。

## 已存在且启用

| 名称 | ID | 页面 | 本轮读到的状态 |
| --- | --- | --- | --- |
| AI媒体工作室自动测试员 | `7c4795da-8de6-4f68-af08-382b0dcefc76` | https://cursor.com/automations/7c4795da-8de6-4f68-af08-382b0dcefc76 | `enabled: true`，所有者可读 |
| AI Media Studio 自主研发能力试运行 | `60c18892-fad1-48d1-aa1f-a417c7a0c994` | https://cursor.com/automations/60c18892-fad1-48d1-aa1f-a417c7a0c994 | `enabled: true`，所有者可读 |
| AI媒体工作室项目进度管家 | `f6d4ff37-f6f1-4eb2-b767-5fa4ed2b9234` | https://cursor.com/automations/f6d4ff37-f6f1-4eb2-b767-5fa4ed2b9234 | `enabled: true`，所有者可读 |

这些自动化已经能按后台和定时方式启动 Cloud Agent。它们不是本次要启用的总控 Automation。

## 本轮核对范围与限制

核对时间：2026-12-29 17:59 Asia/Shanghai。执行环境只能读取 Automation 元数据：名称、是否启用、所有者显示名和页面地址。

本环境**不能**：

- 创建、启用、暂停、删除或改写 Automations
- 读取或改写触发器、权限、仓库绑定和 Prompt 正文

因此下表对触发器、权限、仓库和 Prompt 的结论，只记录“本环境读不到”以及仓库文档中的草稿意图，不把草稿写成已配置或已启用。

## 总控 Automation 核对

| 项 | 核对结果 |
| --- | --- |
| 是否已有总控 Automation ID | 无。`docs/rnd/AUTOMATIONS.md` 与运行列表都没有单独的总控 ID |
| 草稿位置 | `docs/rnd/AUTOMATION_COORDINATOR.md` |
| 草稿状态 | **未创建，未启用** |
| 触发器 | 本环境读不到。草稿建议：PR 合并到 `main`，或低频定时。尚未在 Automations 页面落地 |
| 权限 | 本环境读不到。草稿要求：paused 时不得 dispatch、不得合并、不得写共享状态 |
| 仓库 | 本环境读不到 Automation 仓库绑定。当前 Cloud 环境仓库为 `github.com/lizibing666/ai-media-studio` |
| Prompt | 本环境读不到线上 Prompt。仓库草稿见 `docs/rnd/AUTOMATION_COORDINATOR.md`，其中 paused 时 `progress.sh boot` 的旧写法已按实测改正：boot 退出码 3 并 `refuse` |
| 最近 automation 运行 | 可见运行分别来自上述三份已启用自动化，没有总控 Automation 运行记录 |

既有三份自动化的触发器、权限、仓库绑定和 Prompt 正文，本环境同样读不到。D-06 要求保持它们原样；本轮未改。

## 当前环境能做和不能做的事

- 能读取自动化是否启用、名称和页面地址。
- 不能在本 Worker 里新建、编辑、暂停或删除 Automations。没有对应的写入工具。
- 共享开关在 `origin/rnd-state`，只能约束遵守该状态的 Agent，不能代替 Automations 页面上的开关。`docs/rnd/CONTROL.md` 只保留说明。

## 建议的自动化分工

在项目所有者于 Automations 页面确认之前，不新增付费运行，不启用总控草稿。

1. 进度管家：只读状态并更新报告，不改业务代码，不合并。
2. 自动测试员：在 PR 推送后跑检查，失败只报告或开修复，不合并。
3. 自主研发试运行：仅当共享开关为 `running` 且任务已授权时继续。遇到待授权事项立即停止。流程见 `docs/rnd/LOOP.md`。
4. 总控 Automation：仍是草稿。启用前须所有者确认，且须先完成受控 Resume 真实验证。当前 **不可以** 安全启用。

暂停自动研发时，项目所有者需要同时：

1. 运行 `scripts/rnd/set-control.sh pause "原因"`
2. 在 Automations 页面关闭不希望继续触发的自动化
