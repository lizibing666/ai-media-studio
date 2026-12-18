# 6D-3 分阶段提交记录

记录时间：2026-12-18。分支 `main`。起点 HEAD `f5c0b74ce55eafb769ca11c1e7d443caa0072098`。

本文件写于审计报告提交之后。审计报告提交的 HEAD 是 `7ba4c7e2bee66c620621c277061196906586ac3d`。本记录随后单独提交，提交说明是 `docs: record 6D-3 staged submission history`。

没有修改业务代码、测试、迁移或 `workflow_locks.py`。没有 reset、clean、checkout、restore 或 stash。8 个审查 ZIP 未提交。

## 提交一览

| 批次 | 说明 | SHA |
| --- | --- | --- |
| 设计文档 | `docs: add 6D-3 workflow architecture plans` | `38e4e876922964ae1843e433a1c2ad2a00ac77b6` |
| 6D-3A | `feat: add 6D-3 workflow database schema` | `fbc425c898b8297832031227fb3c2e4eda8eb07a` |
| B1 | `feat: add workflow locking and secure prompt file access` | `3d798f61d30f9c17b5e7e072863521046c6c9d09` |
| B2-1 | `feat: add content ideas and workflow definitions` | `c565b64fef71902ec99e3759058ee11782883416` |
| B2-2 | `feat: add workflow execution engine` | `6f3ab1cc6253ad0b5f1d8a66c1f8271d35026b5b` |
| B2-3 | `feat: add artifact versioning and human reviews` | `4e0e1ae3cb5d402fe65defc4e7c3765873813d0e` |
| 6D-3C | `feat: add AI studio workflow console` | `7109e4cc98d5db2a50c2f50d81fe053dd3aad72c` |
| 审计报告 | `docs: add 6D-3 repository audit reports` | `7ba4c7e2bee66c620621c277061196906586ac3d` |

6D-3C 这次只是把已实施代码固化进 Git，不附加正式验收结论。

## 各批文件

设计文档，5 个：`6D-3_ARCHITECTURE_AUDIT.md`、`6D-3_ARCHITECTURE_AUDIT_ROUND2.md`、`6D-3_ARCHITECTURE_AUDIT_ROUND3.md`、`6D-3_PRE_IMPLEMENTATION_REVIEW.md`、`6D-3B_IMPLEMENTATION_PLAN.md`。统计 +2567。`git diff --cached --check` 报了三份架构审计原有的行尾空格，未改文件。

6D-3A，15 个：迁移 `9c4e7b2a1d60_create_content_workflow_tables.py`，七个新模型，`content_checks.py`，`models/__init__.py`，`asset.py`，`test_models.py`，`test_content_workflow_schema.py`，两份 6D-3A 文档。统计 +2835。审计文档有原有行尾空格，未改文件。

B1，11 个：`workflow_locks.py`、`prompt_files.py`、三份测试、六份 B1 报告和审计。统计 +3652。三份审计文档有原有行尾空格，未改文件。源码与 B1-R1、P2-1 审查包字节一致。

B2-1，21 个：选题、模板、实例的服务、schema、路由和测试，`main.py`，测试夹具，三份 B2-1 文档，以及 `router.py`、`workflow_instances.py` 的 B2-1 快照。统计 +4242 / -1。Codex 并发审计有原有行尾空格，未改文件。

B2-2，18 个：执行服务、schema、路由和测试，`client.ts`，两份 B2-2 文档，以及 11 个快照文件的 B2-2 版本。统计 +3143 / -9。Codex 审计有原有行尾空格，未改文件。已提交的 `workflows.ts` 不含 `reviewArtifact`。

B2-3，12 个：成果路由、审核服务和 schema、审核测试、B2-3 报告，以及 `router.py`、成果服务、成果 schema、`workflows.ts`、`WorkflowConsoleView.vue`、`workflowConsole.test.ts`、`style.css` 的 B2-3 快照。统计 +1652 / -7。`--check` 通过。已提交的 `listWorkflowInstances` 仍是无状态参数的 B2-3 版本。

6D-3C，27 个：控制台页面、外壳、组件、`resources.ts`、`labels.ts`、`projects.ts`、`home.test.ts`、6D-3C 报告，以及 `workflows.ts`、列表页、控制台测试、样式、前端路由、`StudioFrame.vue` 的 6D-3C 快照。统计 +1959 / -218。`--check` 通过。`workflows.ts` 相对 B2-3 只增加了 6 行列表参数。

审计报告，2 个：`6D-3_FULL_REPOSITORY_AUDIT.md`、`6D-3_GIT_COMMIT_MANIFEST.md`。统计 +813。提交前这两份没有出现在任何提交里。`--check` 通过。

## 11 个快照文件

暂存使用审查包成员写入 index，工作区文件没有被覆盖。每一段暂存内容都与对应 ZIP 成员逐字节一致，并用 SHA-256 核对。

| 路径 | B2-1 | B2-2 | B2-3 | 6D-3C |
| --- | --- | --- | --- | --- |
| `apps/api/app/api/v1/router.py` | `81999a99140b` | `a20f0c70f1e0` | `a3349fc2b606` | 不再改 |
| `apps/api/app/api/v1/workflow_instances.py` | `3de8f6623361` | `b533f5640a63` | 不再改 | 不再改 |
| `apps/api/app/services/artifact_versions.py` | 不存在 | `54031f627bec` | `1b4a7387acef` | 不再改 |
| `apps/api/app/schemas/artifact_version.py` | 不存在 | `08aedd8e1abf` | `040cce411585` | 不再改 |
| `apps/web/src/api/workflows.ts` | 不存在 | `eb8c59bad364` | `3806fa3c81ea` | `0d0ce1c03912` |
| `apps/web/src/views/WorkflowConsoleView.vue` | 不存在 | `b72e4e91bbd0` | `8c633b574f40` | 不再改 |
| `apps/web/src/views/WorkflowListView.vue` | 不存在 | `c5010fbf634a` | 不再改 | `a18d72c3e362` |
| `apps/web/src/workflowConsole.test.ts` | 不存在 | `5cd6ee559053` | `702023a27ffe` | `80f3cf603d37` |
| `apps/web/src/style.css` | 不存在 | `671d6a5acacd` | `90a98236ea03` | `df1e1c1f69d9` |
| `apps/web/src/router/index.ts` | 不存在 | `146b4545e70d` | 不再改 | `fa0f7a32aedc` |
| `apps/web/src/components/StudioFrame.vue` | 不存在 | `ba677fd14f39` | 不再改 | `191a645032db` |

上表是 SHA-256 前 12 位。B2-2 的前端路由仍指向 `HomeView`。B2-3 的 `workflows.ts` 没有 6D-3C 的状态参数。每次快照提交后，工作区仍保留更后批次的全文，直到该文件自己的最后一稿。

## 最终状态

审计报告提交后的 HEAD：`7ba4c7e2bee66c620621c277061196906586ac3d`。

`git diff` 与暂存区均为空。`workflow_locks.py` 的工作区 SHA-256 与已提交内容一致：`a2bbb854bc56eec599e43b56ead2cf5d33a915397ea5bb7e4d29d493225ce550`。

未提交文件只有 8 个审查 ZIP，按清单留在仓库根，不进入 Git：

- `ai-media-studio-6D-3A-review.zip`
- `ai-media-studio-6D-3B-B1-review.zip`
- `ai-media-studio-6D-3B-B1-R1-review.zip`
- `ai-media-studio-6D-3B-B1-R1-P2-1-review.zip`
- `ai-media-studio-6D-3B-B2-1-review.zip`
- `ai-media-studio-6D-3B-B2-2-review.zip`
- `ai-media-studio-6D-3B-B2-3-review.zip`
- `ai-media-studio-6D-3C-review.zip`

`.env`、`node_modules`、`dist`、缓存和 `__pycache__` 没有进入提交。没有发现丢失的业务文件。
