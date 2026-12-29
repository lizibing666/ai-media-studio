# Codex 与 DeepSeek 独立审查接入

修订：2026-12-29。

当前云端 Worker 模型列表没有 DeepSeek Codex。本机也没有把 Codex 审查写成可自动调用的仓库接口。可用集成方式是审查包，而不是直接读取 Codex 或 DeepSeek 的密钥配置。

## 打包

任务开始时准备命令：

```bash
scripts/rnd/pack-review-zip.sh --prepare --task <编号>
```

按 `docs/rnd/LOOP.md` 完成全量检查和状态回写后，先提交并推送被审提交，再执行输出的命令，把生成的 ZIP 和被审提交 SHA 交给独立审查者。包内有：

- `CODEX_REVIEW_INSTRUCTIONS.md`：面向外部审查者的说明
- `repo/`：过滤后的完整仓库源码快照
- `diffs/`：排除敏感路径、媒体和符号链接后的 diff
- `logs/`：仅最近一轮检查日志
- `meta/`：清单、排除记录、指纹和 SHA256

## 审查要求

- 开发者不能审查自己的改动并宣布通过。
- 远程审查者克隆仓库并检出被审提交，用 `scripts/rnd/record-review.sh fingerprint` 复算指纹。
- 审查者用 `scripts/rnd/record-review.sh export --task <编号> --developer <开发者> --reviewer <审查者> --conclusion <结论> --fingerprint <指纹> --output /tmp/review-result.json` 生成可携带的结论文件。
- 开发侧用 `scripts/rnd/record-review.sh import <结论文件> --task <编号>` 导入。导入会从该提交复算指纹并与当前代码树核对。
- 无法导出时，开发侧按审查者书面结论原样执行 `record-review.sh record`。
- Cursor 本地审查必须标明审查者，不能写成 DeepSeek Codex 审查。
- 不要把 Codex 或 DeepSeek 的本地配置文件复制成项目 `.env`。
- 审查不合并 PR。

## 可选 `AI_*` 辅助脚本

`scripts/rnd/invoke-ai-review.sh` 与产品适配层共用 `AI_PROVIDER`、`AI_API_BASE_URL`、`AI_API_KEY`、`AI_MODEL` 命名约定，但：

- 默认关闭：需 `RND_AI_REVIEW_ENABLED=true`。
- **不读取** `.env`；密钥只来自进程环境。
- 无密钥或开关未开时**拒绝退出**，不会伪造审查通过。
- 不发起真实 HTTP 调用；`RND_AI_REVIEW_ALLOW_NETWORK=1` 也会拒绝并提示使用审查包。

独立审查结论仍以 `record-review.sh export` / `import` 为准。Cursor 审查不能写成 DeepSeek Codex 审查。

## 未接通

自动把 ZIP 上传给 Codex 或 DeepSeek 的通道尚未实现。项目所有者仍需把审查包交给指定审查者。
