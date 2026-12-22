# OI-05 实施报告

日期：2026-12-21。基线 HEAD：`bc53f9869a5a38e16de8db738f0a011c4a791a0b`（`main`）。本轮没有 commit、push、reset、clean、stash 或 checkout。

状态：自动部分已实现并完成仓库测试。本地独立实现审查见 `docs/architecture/OI-05_IMPLEMENTATION_INDEPENDENT_REVIEW.md`。这不是 DeepSeek 外部审查。OI-05 保持部分解决，等待人工验收后才能关闭。

## 1. 批次

- OI-05-A：迁移 `b7e4c1a90d25`，租约列、CHECK、部分索引、审计表、升级与降级守卫。
- OI-05-L：`lock_project_for_cleanup`、`lock_content_idea_for_cleanup`、`lock_instance_chain_for_cleanup`。原锁顺序和普通归档拒绝不变。
- OI-05-B：start/recover 在服务内提交后返回一次性凭证；成功、失败、心跳校验 generation、哈希、租约和截止时间。
- OI-05-C：心跳把 `lease_expires_at` 续到不超过 `deadline_at`。
- OI-05-D：回收器扫描过期租约和截止时间，归档项目/选题下也可回收。
- OI-05-E：控制台保存凭证、心跳，并在成功/失败时带回凭证。默认关闭时旧人工路径仍不需要凭证。
- OI-05-F：`GET /api/v1/workflow-reaper` 和设置页显示回收器状态。健康检查仍只返回存活。
- OI-05-G：并发、迟到写入、归档回收、迁移升降级和全量回归。

## 2. 第二轮审查落实

- R2-P1-01：清理路径调用 `lock_instance_chain_for_cleanup`，不再走普通 `lock_instance_chain`。
- R2-P2-01：迁移集合、工作室库版本断言和隔离库升降级测试已更新。
- R2-P2-02：`downgrade()` 在任何 DDL 前检查活动租约行。
- R2-P2-03：人工 running 行要求 `lease_generation = 0`。
- R2-P2-04：取消和恢复清空租约列；已发放凭证的行写 `released`。
- R2-P2-05：租约模式开启时，回收器必须启用且参数合法，否则拒绝启动。
- R2-P2-06：回收器每轮解析 `slug = local` 的工作区；未初始化则跳过。
- R2-P2-07：租约时间使用 `make_interval`。
- R2-P2-08：咨询锁使用独立 `AUTOCOMMIT` 连接；只有取得锁才解锁。
- R2-P3-01：审计 generation 必须 `>= 1`。
- R2-P3-02：持锁后用 `hmac.compare_digest` 比较哈希，数据库条件更新仍保留哈希等值。
- R2-P3-03：锁超时的候选延后一轮。

## 3. 数据库

升级前备份：`/Users/mali/Desktop/ai-media-studio-db-backups/ai_media_studio_pre_oi05.dump`。

工作室库从 `9c4e7b2a1d60` 升级到 `b7e4c1a90d25`。升级后没有 `lease_required` 且仍为 pending/running 的行。

隔离库验证了升级、降级、再升级；存在活动租约行时拒绝降级，且 schema 保持完整。

## 4. 默认开关

`WORKFLOW_LEASE_MODE_ENABLED` 和 `WORKFLOW_REAPER_ENABLED` 默认 false。默认时 TestClient 不启动回收器，也不连接工作室库做回收。

## 5. 已知边界

- 成功和失败仍由请求结束时的 `get_db` 提交。
- 成功和失败的实例汇总仍使用应用时钟；回收使用数据库时钟。
- 归档后的人工 running 行仍不能走普通取消/恢复，因为那些路径继续拒绝归档。
- 审计表只追加由服务层保证，数据库没有禁止 UPDATE/DELETE 的触发器。
- 执行控制台没有人工恢复按钮。刷新后丢失的一次性凭证需要等待回收，或通过 API 恢复。
- 真实模型尚未接入。本地 `.env` 仍是占位符，没有可用的外部模型凭据。

## 7. 审查后整改

独立实现审查提出 1 项 P2 和 3 项 P3，已整改并复测：

- 心跳遇到锁超时或网络错误时保留内存凭证。
- `paused` 测试继续断言 status CHECK 定义不含 `paused`。
- 取消和恢复断言 `released` 事件。
- start/recover 用同一次数据库时间计算 deadline 和租约到期。

## 6. 测试

- 后端：`431 passed`
- 前端：`56 passed`
- 设置页实测显示“回收器：disabled，最近回收 0”
- 工作室库当前没有工作流实例，控制台实测只覆盖了空列表和不存在实例的错误态
