# Codex 与 DeepSeek 独立审查接入

修订：2026-12-29。

当前云端 Worker 模型列表没有 DeepSeek Codex。本机也没有把 Codex 审查写成可自动调用的仓库接口。可用集成方式是审查包，而不是直接读取 Codex 或 DeepSeek 的密钥配置。

## 打包

任务开始时准备命令：

```bash
scripts/rnd/pack-review-zip.sh --prepare --task <编号>
```

开发完成后执行输出的命令，把生成的 ZIP 交给独立审查者。包内有：

- `CODEX_REVIEW_INSTRUCTIONS.md`：面向外部审查者的说明
- `repo/`：过滤后的完整仓库源码快照
- `diffs/`：排除敏感路径、媒体和符号链接后的 diff
- `logs/`：仅最近一轮检查日志
- `meta/`：清单、排除记录、指纹和 SHA256

## 审查要求

- 开发者不能审查自己的改动并宣布通过。
- 结论回传后用 `scripts/rnd/record-review.sh record` 登记开发者、审查者、结论和指纹。
- Cursor 本地审查必须标明审查者，不能写成 DeepSeek Codex 审查。
- 不要把 Codex 或 DeepSeek 的本地配置文件复制成项目 `.env`。
- 审查不合并 PR。

## 未接通

自动把 ZIP 上传给 Codex 或 DeepSeek 的通道尚未实现。项目所有者仍需把审查包交给指定审查者。
