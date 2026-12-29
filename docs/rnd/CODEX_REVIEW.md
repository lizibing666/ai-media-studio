# Codex 与 DeepSeek 独立审查接入

修订：2026-12-29。

当前云端 Worker 模型列表没有 DeepSeek Codex。本机也没有把 Codex 审查写成可自动调用的仓库接口。可用集成方式是审查包，而不是直接读取 Codex 或 DeepSeek 的密钥配置。

## 打包

任务开始时执行：

```bash
scripts/rnd/pack-review-zip.sh
```

把生成的 ZIP 交给独立审查者。包内只有文档、diff、变更文件和测试日志，不含 `.env`、密钥和真实媒体。

## 审查要求

- 开发者不能审查自己的改动并宣布通过。
- Cursor 本地审查必须标明审查者，不能写成 DeepSeek Codex 审查。
- 不要把 Codex 或 DeepSeek 的本地配置文件复制成项目 `.env`。
- 审查不合并 PR。

## 未接通

自动把 ZIP 上传给 Codex 或 DeepSeek 的通道尚未实现。项目所有者仍需把审查包交给指定审查者。
