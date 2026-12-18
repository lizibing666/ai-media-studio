# 6D-3B-B2-3 实施报告：成果版本管理与人工审核闭环

本批次按 `docs/architecture/6D-3B_IMPLEMENTATION_PLAN.md` 第 12 节批次 4，以及第 3.5、3.6、11 节交付。十项服务验收以 `docs/architecture/6D-3_PRE_IMPLEMENTATION_REVIEW.md` 第 5.6 节为准。正式计划正文没有单独的 5.6 节，第 11、12 节指向的就是审查文档中的这十项。

未开始批次 5 的取消、恢复，也未开始后续批次。6D-3B 整体不在本报告中宣告通过。

## 修改文件

本批次新增：

- `apps/api/app/services/review_records.py`
- `apps/api/app/schemas/review_record.py`
- `apps/api/app/api/v1/artifact_versions.py`
- `apps/api/tests/test_artifact_reviews.py`
- `docs/architecture/6D-3B-B2-3_IMPLEMENTATION_REPORT.md`

本批次修改：

- `apps/api/app/services/artifact_versions.py`：保留 B2-2 的 `create_artifact_version`，增加选题内创建、查询、详情和 draft 提交。
- `apps/api/app/schemas/artifact_version.py`：响应补充项目、选题、父版本和产出节点；提交请求使用空模型拒绝多余字段。
- `apps/api/app/api/v1/router.py`：挂上成果与审核路由。该文件相对 Git HEAD 的其余路由属于已完成的前序批次，本次没有回退。
- `apps/web/src/api/workflows.ts`
- `apps/web/src/views/WorkflowConsoleView.vue`
- `apps/web/src/workflowConsole.test.ts`
- `apps/web/src/style.css`

未改 `workflow_locks.py`，未增加第八张表，未新增 Alembic migration，未改 VideoTask 状态机。

## 新增 API

前缀均为 `/api/v1`。

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/content-ideas/{idea_id}/artifact-versions` | 创建新版本，201。服务端分配 `workspace_id`、`version`、`parent_version_id` |
| GET | `/content-ideas/{idea_id}/artifact-versions` | 按选题列出，可过滤 `artifact_type`、`artifact_key` |
| GET | `/artifact-versions/{artifact_id}` | 详情 |
| POST | `/artifact-versions/{artifact_id}/submit` | `draft -> submitted` |
| POST | `/artifact-versions/{artifact_id}/reviews` | 写入人工审核，201 |
| GET | `/artifact-versions/{artifact_id}/reviews` | 该版本的审核历史 |

没有内容 PATCH。客户端传入 `version`、`parent_version_id`、`workspace_id`、`reviewer_kind` 时由 `extra=forbid` 返回 422，服务端不采用这些值。

## Service

成果写入仍走已验收的 `workflow_write`。锁顺序是项目，然后选题。不锁成果行。

- 创建：同一逻辑成果 `(workspace_id, content_idea_id, artifact_type, artifact_key)` 的下一版是当前最大版本加 1。v1 没有父版本，其后父版本只能是当前最大行。状态从 `draft` 开始。校验和若提供，必须等于正文的 SHA-256。
- 提交：条件更新只写 `status` 和 `updated_at`，并且当前状态必须是 `draft`。受影响行数不是 1 则回滚。
- 审核：`reviewer_kind=human`，`reviewer_ref=local`，`source_step_run_id` 与 `workflow_instance_id` 均为空。`request_changes` 没有意见时请求校验失败，返回 422。`apply=false` 只插入审核记录。`apply=true` 先按 `submitted` 条件更新为 `accepted` 或 `rejected`，成功后再插入审核记录；两步在同一个 `workflow_write` 事务里。条件更新失败时审核记录一并回滚。
- 已归档项目或选题在加锁时被拒绝，创建、提交和审核都不写入。
- 查询和写入都校验当前工作区。其他工作区的成果返回 404。

## 前端

执行控制台在节点下显示该节点产出的成果正文、状态和版本历史。draft 可以提交审核。submitted 可以填写意见后通过或要求修改。要求修改时本地会先拦住空意见。保存新版本只提交新正文，沿用同一逻辑成果的类型和键。

成功、409、422 和网络失败后都会重新请求服务器。加载带有序号；切到另一个实例后，旧请求的响应不再写回页面。

多个节点目前仍共用 B2-2 成功上报里的 `artifact_key=step-result`。本批次没有改这个已验收行为。控制台只把尚未被后续节点接走的链尾当作可提交、可审核、可另存的当前版本，避免在前一节点上操作后一节点的成果。

首页仍是标记过的模拟数据。

## 第 5.6 节十项

隔离 PostgreSQL 16.16 上的 `tests/test_artifact_reviews.py` 逐项覆盖。

| # | 验收要求 | 结果 |
| --- | --- | --- |
| 1 | 成果内容创建后禁止原地修改 | 通过。没有内容更新接口；PATCH 返回 405。状态更新语句只包含 `status` 和 `updated_at` |
| 2 | 已审核成果禁止原地修改 | 通过。`submitted`、`accepted`、`rejected` 不能改内容列，也不能回到 `draft` |
| 3 | 任何内容修改必须创建新版本 | 通过。旧行正文不变，新行从 `draft` 开始，不继承 `accepted` |
| 4 | 新版本属于同一个逻辑成果 | 通过。更换类型或键会成为另一条逻辑成果 |
| 5 | 父版本指向同一逻辑成果的上一版本 | 通过。错误父版本由服务拒绝；数据库外键拒绝跨成果父版本 |
| 6 | 版本号严格递增 | 通过。客户端不能指定版本号。已有 v1、v2 时下一版是 v3 |
| 7 | 父版本必须是直接前驱 | 通过。v3 的父版本是 v2。指向 v1 被拒绝 |
| 8 | 禁止循环引用 | 通过。自引用被数据库 CHECK 拒绝。服务只指向当前最大版本 |
| 9 | 并发创建时版本号唯一且连续 | 通过。两个 Session 同时创建，版本号连续且不重复；唯一约束冲突的一方回滚 |
| 10 | 审核记录绑定具体成果版本 | 通过。v1 的审核在创建 v2 后仍指向 v1 |

计划第 11 节另列的审核行为同样通过：

- `request_changes` 缺少意见返回 422。
- `apply=false` 不改变成果状态。
- `apply=true` 的审核记录和状态变化同一事务提交。失败不留下审核行。
- 两个 Session 并发审核同一 `submitted` 版本，只有一方成功，状态与胜出的决定一致，只保留一条审核记录。
- 已归档项目、选题拒绝成果写入和状态迁移。
- 其他工作区返回 404。
- 伪造的服务端字段返回 422，没有被写入。

## PostgreSQL 并发与事务

`tests/test_artifact_reviews.py` 使用既有 `workflow_pg` 夹具：`postgres:16.16-alpine3.25`，本机高端口，库名 `wf6d3b_` 加 16 位十六进制，`trust` 用户 `wf_b21`，不挂载数据卷，结束后删除容器。夹具拒绝工作室 `DATABASE_URL`。表由 `Base.metadata.create_all` 创建，没有执行 Alembic。

并发用例使用两个独立 Session，不用进程内假锁。版本创建和审核决定都在真实 PostgreSQL 上完成。

浏览器核对使用了另一个临时库 `wf6d3b_ba182fe20b66386c`，容器 `wf6d3b-b23-ui-52747`，端口 `127.0.0.1:52747`。核对结束后容器已删除。没有连接工作室数据库。

## 回归

- `tests/test_artifact_reviews.py`：9 passed。
- 相关回归：`pytest tests --ignore=tests/test_content_workflow_schema.py --ignore=tests/test_asset_status_migration.py`，243 passed。这两个被排除的文件会在共享库上执行 Alembic，本批次按约束不运行。
- 第一次全量相关运行曾有 `tests/test_prompt_files.py::test_replacement_cannot_return_an_outside_target` 单独失败，断言读到空字符串。该用例是既有的提示词替换竞态，与本批次无关。单独重跑通过，随后的完整相关回归 243 passed。
- 前端 `npm test`：10 passed。
- 前端 `npm run build`：`vue-tsc -b && vite build` 通过。

## 浏览器核对

在隔离库上打开执行控制台，看到节点成果「第一稿 / 草稿」。提交后变为「待审核」。不填意见点「要求修改」时页面提示必须填写意见，状态仍是待审核。填写「请补充素材」后要求修改，状态变为「需修改」，历史中保留该意见，正文仍是「第一稿」。保存「第二稿」后当前为 v2 草稿，v1 和审核意见仍在。刷新页面后状态不变。首页仍显示「模拟数据」和「没有连接数据库或 API」。实例中心能进入该实例。

核对完成后已停止临时 API、Vite，并删除隔离数据库容器。

链尾按钮限制是浏览器核对之后补上的，由 Vitest「keeps a later step version off the earlier step」覆盖。单节点闭环不受该限制影响。

## Cursor Review

只读审查见 [审查 B2-3 成果审核](54816900-d994-4630-83d9-e37583a253bc)。

- P0：无。
- P1：无。
- P2：审查指出所有节点共用一个成果键，以及加载返回可能覆盖当前实例。已改为只操作本节点链尾，并用请求序号丢弃过期响应。
- P3：审查指出只取最旧的 100 条。控制台现按 `total` 取完各页，再显示链尾。

审查确认创建、提交、审核处在同一 `workflow_write` 中，锁顺序是项目然后选题，更新列只有状态和时间，伪造字段不会被采纳。

## 数据库迁移

本批次没有新增或修改 Alembic revision，也没有对任何数据库执行 Alembic。隔离库只使用 `create_all`。工作室库未连接。

## Git

HEAD 仍是 `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。没有 commit、reset、clean、stash、checkout。已有未提交文件都保留。审查 ZIP 是报告写完后新增的未跟踪文件。

## ZIP

打包文件：`ai-media-studio-6D-3B-B2-3-review.zip`。

包含本批次业务代码、测试、本报告，以及 `6D-3B_IMPLEMENTATION_PLAN.md` 和 `6D-3_PRE_IMPLEMENTATION_REVIEW.md`。不含 `.env`、虚拟环境、缓存、媒体和旧审查包。

打包后执行 `unzip -t`，并逐文件比较 ZIP 与工作区 SHA-256。结果记在本报告末尾；本报告自己的摘要不写回正文，避免摘要改变后与包内文件不一致。校验输出以交付说明中的命令结果为准。

## 尚未解决

- 取消、超时恢复、提示词 HTTP、模型调用、自动发布、VideoTask 状态机都不在本批次。
- B2-1 模板 slug 并发仍是冲突回滚，不是两条连续版本。
- B2-2 节点成功仍把各节点写成同一个 `script/step-result`。控制台已避免跨节点误操作，但没有改成每个节点一个逻辑成果。
- 实例列表仍只请求一页，每页 100 条。
- 同一幂等键重放、对已成功节点再次显式重试，仍沿用 B2-2 已验收行为。
