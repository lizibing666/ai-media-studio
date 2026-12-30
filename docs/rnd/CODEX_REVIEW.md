# Cursor 独立审查、整改与复审

修订：2026-12-29。文件名保留 `CODEX_REVIEW.md`，因为审查打包和回归测试仍引用该路径。当前默认审查路径是 **Cursor 独立审查**，不是 Codex 或 DeepSeek。

## 当前状态

- 开发 Agent 与审查 Agent 必须分离。同一 Agent 不得既开发又宣布独立审查通过。
- 审查 Agent 使用独立上下文：单独的 Cloud Agent 会话或独立 checkout。审查者自行核对仓库、diff、指纹和日志。
- 审查者不能只复述开发结论、开发自测或交付报告中的通过说法。
- 审查不通过时，开发 Agent 整改，再由独立审查复审。复审仍须独立上下文。
- **Codex 与 DeepSeek 审查调用当前暂停。** 不调用 Codex，不调用 DeepSeek，不执行 `invoke-ai-review.sh run`。`docs/rnd/LIMITS.json` 中 `extra_budget_usd` 为 0，`deepseek_real_calls` 为 false。
- Cursor 审查必须标明审查者身份，不能写成 DeepSeek Codex 审查。
- 审查不合并 PR。审查通过也不等于项目所有者验收。

## 角色

| 角色 | 职责 |
| --- | --- |
| 开发 Agent | 实现、自测、提交、推送被审提交、生成审查包、导入结论、按审查意见整改 |
| 独立审查 Agent | 独立上下文中核对改动并导出结论。只读。不改代码，不推送 `rnd-state` |
| 测试 Agent | 按审查者要求补跑检查并交付带指纹的日志。开发自测不得写成独立审查 |

项目经理安排审查时，必须另开一个未参与本次开发的 Cloud Agent。不得把开发会话里的子代理复述当成独立审查。

## 打包

任务开始时准备命令：

```bash
scripts/rnd/pack-review-zip.sh --prepare --task <编号>
```

按 `docs/rnd/LOOP.md` 完成全量检查和状态回写后，先提交并推送被审提交，再执行输出的命令，把生成的 ZIP 和被审提交 SHA 交给独立审查者。包内有：

- `CODEX_REVIEW_INSTRUCTIONS.md`：面向独立审查者的说明（历史文件名）
- `repo/`：过滤后的完整仓库源码快照
- `diffs/`：排除敏感路径、媒体和符号链接后的 diff
- `logs/`：仅最近一轮检查日志
- `meta/`：清单、排除记录、指纹和 SHA256

## 独立审查步骤

1. 确认当前审查 Agent 没有参与本次开发。若参与了，停止并改派。
2. 在独立 checkout 中检出已推送的被审提交。不要沿用开发会话的工作区和未提交改动。
3. 运行 `scripts/rnd/record-review.sh fingerprint`，核对它与审查包 `meta/FINGERPRINT.txt`、`logs/latest.json` 中的指纹一致。
4. 自行阅读 diff、调用链、测试和台账。开发报告只作线索，不作结论依据。
5. 核对检查日志的范围、结果和指纹。需要补证时，要求测试 Agent 执行并交付带相同指纹的日志。
6. 导出结论文件：

```bash
scripts/rnd/record-review.sh export --task <编号> --developer <开发者> --reviewer <审查者> --conclusion <approved|changes_requested|rejected> --fingerprint <指纹> --output /tmp/review-result.json --no-push
```

`--no-push` 与 `--output-only` 只写本地文件，不推送 `rnd-state`。审查者必须使用这种用法。
7. 把结论文件交回开发侧。开发侧运行 `scripts/rnd/record-review.sh import <结论文件> --task <编号>`。导入会从该提交复算指纹并与当前代码树核对。
8. 无法导出时，开发侧按审查者书面结论原样执行 `record-review.sh record`，不得改写结论或身份。

## 整改与复审

- 结论为 `changes_requested` 或 `rejected`：任务回到开发。开发 Agent 按审查意见整改、提交、重跑检查、重新打包。
- 整改后的复审必须由独立审查 Agent 在新的独立上下文中执行，针对新的被审提交。
- 开发 Agent 不得把整改说明写成复审通过。
- 复审通过后，才进入 `docs/rnd/LOOP.md` 的 PR 步骤。`paused` 时仍禁止合并。

## 暂停的 Codex / DeepSeek 路径

以下路径当前暂停，不得作为本阶段审查调用：

- Codex 审查
- DeepSeek 审查
- `scripts/rnd/invoke-ai-review.sh run`

`invoke-ai-review.sh validate` 只做关闭状态校验，不发起 HTTP。默认关闭时退出码 2。不要把 Codex 或 DeepSeek 的本地配置文件复制成项目密钥文件。不要读取仓库中的密钥文件。

历史说明里若仍出现 Codex 或 DeepSeek 字样，以本节的暂停状态为准。自动把 ZIP 上传给 Codex 或 DeepSeek 的通道未接通，本阶段也不接通。

## 审查要求摘要

- 开发者不能审查自己的改动并宣布通过。
- 远程审查者克隆仓库并检出被审提交，用 `scripts/rnd/record-review.sh fingerprint` 复算指纹。
- 审查者用 `export --no-push` 生成可携带的结论文件。
- 开发侧用 `import` 写入共享状态。`paused` 时允许 export/import，但共享分支必须已经存在。
- `record` 或 `import` 失败时不得留下本地结论。
- 不要把 Cursor 审查写成 DeepSeek Codex 审查。
- 审查不合并 PR。
