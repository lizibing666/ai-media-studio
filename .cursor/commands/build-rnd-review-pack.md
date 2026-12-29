# 生成审查包

## 前置条件

- 已明确任务编号。
- 已完成 `scripts/rnd/run-checks.sh --all` 并回写状态台账。
- 被审提交已提交并推送到远端，工作区干净。

## 步骤

1. 运行 `scripts/rnd/pack-review-zip.sh --prepare --task <编号>`。
2. 执行输出的 `command:` 命令。
3. 查看包内 `meta/EXCLUDED.txt`，确认 ZIP 不含凭据文件和媒体。
4. 报告 ZIP 路径和 `meta/FINGERPRINT.txt`。不要把 ZIP 提交进 Git。

## 失败处理

- 退出码 2：按报告的文件和行号移除疑似密钥或改成占位符后重跑。
- 找不到 merge-base：先执行 `git fetch origin main`。
- 日志指纹与当前指纹不一致：重跑检查后再打包。
