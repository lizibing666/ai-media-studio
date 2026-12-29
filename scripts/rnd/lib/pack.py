"""Build a filtered independent-review package."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

MAX_FILE = 8 * 1024 * 1024


def base_sha(root: Path) -> str:
    for ref in ("origin/main", "main"):
        sha = r.git_text(root, "merge-base", "HEAD", ref, check=False).strip()
        if sha:
            return sha
    r.die("无法找到与 origin/main 或 main 的 merge-base。")
    return ""


def symlink_in_tree(root: Path, revs: list[str]) -> set[str]:
    found = set()
    for rev in revs:
        for entry in r.nul_list(r.git(root, "ls-tree", "-r", "-z", rev)):
            meta, _, path = entry.partition("\t")
            if meta.startswith("120000"):
                found.add(path)
    for entry in r.nul_list(r.git(root, "ls-files", "-s", "-z")):
        meta, _, path = entry.partition("\t")
        if meta.startswith("120000"):
            found.add(path)
    return found


def filtered_diff(root: Path, spec: list[str], links: set[str], excluded: dict[str, str]) -> bytes:
    names = r.nul_list(r.git(root, "diff", "--no-renames", "--name-only", "-z", *spec))
    keep = []
    for name in names:
        reason = "symlink" if name in links or r.has_symlink(root, name) else r.exclusion_reason(name)
        if reason:
            excluded.setdefault(name, reason)
        else:
            keep.append(name)
    chunks = []
    for start in range(0, len(keep), 200):
        paths = [f":(literal){name}" for name in keep[start:start + 200]]
        chunks.append(r.git(root, "diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color", *spec, "--", *paths))
    return b"".join(chunks)


def latest_logs(root: Path) -> list[Path]:
    logs = r.log_dir(root)
    latest = r.read_json(logs / "latest.json")
    if not isinstance(latest, dict):
        return []
    run_id = str(latest.get("run_id", ""))
    if not re.fullmatch(r"[0-9A-Za-z_-]+", run_id):
        return []
    run = logs / run_id
    if run.is_symlink() or not run.is_dir():
        return []
    files = [logs / "latest.json"]
    files += sorted(p for p in run.iterdir() if p.is_file() and not p.is_symlink())
    return files


CODEX_TEXT = """# 外部独立审查说明

本文件供 Cursor 独立审查者或其他外部审查者阅读本审查包。审查者必须与开发者分离，并使用独立上下文，不能只复述开发结论。仅凭本包可以阅读源码和 diff；复算指纹和导出审查结论需要 git 仓库中的被审提交。Codex 与 DeepSeek 审查调用当前暂停。

## 包内容

- `repo/`：仓库当前工作树的完整源码快照（已排除密钥路径、媒体文件和符号链接）。
- `diffs/committed.diff`：merge-base 到 HEAD 的已提交改动。
- `diffs/staged.diff`、`diffs/unstaged.diff`：暂存和未暂存改动。三份 diff 都排除了敏感路径、媒体和符号链接。
- `logs/`：仅最近一轮 `scripts/rnd/run-checks.sh` 的结果。
- `meta/MANIFEST.md`：分支、HEAD、merge-base、代码树指纹和变更清单。
- `meta/EXCLUDED.txt`：被排除的路径及原因，不含内容。
- `meta/SHA256.txt`：除自身外每个文件的 SHA256。校验：在包根目录执行 `sha256sum -c meta/SHA256.txt`（macOS 用 `shasum -a 256 -c`）。

## 审查对象

- 分支：{branch}
- HEAD：{head}
- merge-base：{base}
- 代码树指纹：{fp}（不含状态台账 docs/rnd/STATUS.md、DELIVERY_REPORT.md、TASK_LEDGER.md、ISSUE_LEDGER.md；任务状态列和授权列不进入指纹）
- 任务：{task}

## 建议审查顺序

1. 校验 `meta/SHA256.txt`，确认 `repo/` 和 `diffs/` 中没有密钥或媒体。
2. 阅读 `repo/AGENTS.md`、`repo/docs/TECHNICAL_ARCHITECTURE.md`、`repo/docs/rnd/`。
3. 阅读 `diffs/`，并在 `repo/` 中追踪调用链、并发、事务和安全边界。
4. 核对 `logs/latest.json` 的 `fingerprint` 是否与上面的指纹一致。开发自测日志只作参考。
5. 需要复跑时，克隆并检出上面的 HEAD，再按 `.github/workflows/rnd-checks.yml` 运行 `scripts/rnd/run-checks.sh`。`repo/` 快照不是 git 仓库。不要接入正式数据库或真实密钥。

## 回传结论

1. 克隆仓库并检出 `meta/HEAD.txt` 中的提交，保持工作区干净。
2. 运行 `scripts/rnd/record-review.sh fingerprint`，确认结果等于 `meta/FINGERPRINT.txt`。
3. 导出可携带的结论文件：
   `scripts/rnd/record-review.sh export --task {task} --developer <开发者> --reviewer <审查者> --conclusion <approved|changes_requested|rejected> --fingerprint <指纹> --output /tmp/review-result.json --notes <摘要> --no-push`
   审查者必须使用 `--no-push` 或 `--output-only`，只写本地文件，不推送共享状态。
4. 把结论文件连同问题分级和复现证据交回开发侧。
5. 开发侧运行 `scripts/rnd/record-review.sh import /tmp/review-result.json --task {task}`。导入时会按被审提交复算并核对指纹。

无法导出时，由开发侧按审查者书面结论原样用 `record-review.sh record` 登记。代码在审查后若再改动，结论自动失效。

审查结论不等于项目所有者验收，也不授权合并。
"""


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/pack-review-zip.sh")
    parser.add_argument("output_dir", nargs="?")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--task", default=os.environ.get("RND_TASK_ID", ""))
    parser.add_argument("--name", default=os.environ.get("RND_REVIEW_NAME", ""))
    parser.add_argument("--note", default=os.environ.get("RND_REVIEW_NOTE", ""))
    args = parser.parse_args(argv)
    root = r.ROOT

    if args.task and not re.fullmatch(r"[A-Za-z0-9_-]+", args.task):
        r.die("任务编号只能包含字母、数字、下划线和连字符。")
    out_arg = args.output_dir or str(root / "tmp" / "review-packages")
    out = Path(out_arg).expanduser().resolve()
    head = r.head_sha(root)
    base = base_sha(root)
    branch = r.branch(root)

    if args.prepare:
        for rel in ("docs/rnd/CONTROL.md", "docs/rnd/TASK_LEDGER.md", "docs/rnd/CODEX_REVIEW.md"):
            if not (root / rel).is_file():
                r.die(f"缺少 {rel}")
        probe = out
        while not probe.exists():
            probe = probe.parent
        if not os.access(probe, os.W_OK):
            r.die(f"输出目录不可写：{out}")
        name = args.name or f"rnd-review-{args.task or branch.replace('/', '-')}"
        cmd = ["scripts/rnd/pack-review-zip.sh", str(out_arg if args.output_dir else "tmp/review-packages"), "--name", name]
        if args.task:
            cmd += ["--task", args.task]
        if args.note:
            cmd += ["--note", args.note]
        print("prepare: ok")
        print(f"branch: {branch}")
        print(f"head: {head}")
        print(f"merge_base: {base}")
        print("command: " + " ".join(shlex.quote(c) for c in cmd))
        return 0

    stamp = datetime.now(r.SHANGHAI).strftime("%Y%m%d-%H%M%S")
    name = args.name or f"rnd-review-{args.task or head[:7]}-{stamp}"
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        r.die("审查包名称只能包含字母、数字、点、下划线和连字符。")
    out.mkdir(parents=True, exist_ok=True)
    fp = r.fingerprint(root)
    checks = r.read_json(r.log_dir(root) / "latest.json")
    problems = r.check_record_integrity(checks, root)
    if problems:
        r.die("拒绝：" + "；".join(problems), 2)
    stage = Path(tempfile.mkdtemp(prefix="rnd-review."))
    try:
        for d in ("repo", "meta", "diffs", "logs"):
            (stage / d).mkdir()
        excluded: dict[str, str] = {}
        links = symlink_in_tree(root, [base, head])

        diffs = {
            "committed.diff": [f"{base}...HEAD"],
            "staged.diff": ["--cached"],
            "unstaged.diff": [],
        }
        for fname, spec in diffs.items():
            (stage / "diffs" / fname).write_bytes(filtered_diff(root, spec, links, excluded))

        for rel in r.worktree_files(root):
            src = root / rel
            if r.has_symlink(root, rel) or rel in links:
                excluded.setdefault(rel, "symlink")
                continue
            if not src.is_file():
                continue
            if root in out.parents and out in src.parents:
                excluded.setdefault(rel, "output directory")
                continue
            reason = r.exclusion_reason(rel)
            if reason:
                excluded.setdefault(rel, reason)
                continue
            if src.stat().st_size > MAX_FILE:
                excluded.setdefault(rel, "file too large")
                continue
            data = src.read_bytes()
            if b"\0" in data[:8192]:
                excluded.setdefault(rel, "binary file")
                continue
            dst = stage / "repo" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            dst.chmod(0o755 if os.access(src, os.X_OK) else 0o644)

        for log in latest_logs(root):
            shutil.copyfile(log, stage / "logs" / log.name)
        review = r.state_dir(root) / "review.json"
        if review.is_file() and not review.is_symlink():
            shutil.copyfile(review, stage / "meta" / "review.json")

        changes = []
        for spec in diffs.values():
            for rel in r.nul_list(r.git(root, "diff", "--no-renames", "--name-only", "-z", *spec)):
                changes.append(rel)
        untracked = r.nul_list(r.git(root, "ls-files", "-z", "--others", "--exclude-standard"))
        manifest = [
            "# Independent review package", "",
            f"- generated_at: {r.now()}",
            f"- branch: {branch}",
            f"- head: {head}",
            f"- merge_base: {base}",
            f"- fingerprint: {fp}",
            f"- task: {args.task or 'none'}",
            f"- note: {args.note or 'none'}",
            "- contents: full filtered source snapshot in repo/, filtered diffs, latest check logs",
            "", "## changed files versus merge-base", "",
            *sorted(set(changes)),
            "", "## untracked files", "", *untracked, "",
        ]
        (stage / "meta" / "MANIFEST.md").write_text("\n".join(manifest), encoding="utf-8")
        (stage / "meta" / "HEAD.txt").write_text(head + "\n")
        (stage / "meta" / "FINGERPRINT.txt").write_text(fp + "\n")
        (stage / "meta" / "STATUS.txt").write_text(r.git_text(root, "status", "--short", "--branch"), encoding="utf-8")
        (stage / "meta" / "COMMITS.txt").write_text(r.git_text(root, "log", "--oneline", f"{base}..HEAD"), encoding="utf-8")
        (stage / "meta" / "EXCLUDED.txt").write_text(
            "".join(f"skip {reason}: {rel}\n" for rel, reason in sorted(excluded.items())), encoding="utf-8")
        (stage / "CODEX_REVIEW_INSTRUCTIONS.md").write_text(
            CODEX_TEXT.format(branch=branch, head=head, base=base, fp=fp, task=args.task or "none"), encoding="utf-8")

        findings = []
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        for path in files:
            rel = path.relative_to(stage).as_posix()
            if rel.startswith("repo/") and r.exclusion_reason(rel[5:]):
                findings.append(f"excluded path leaked: {rel}")
            for number, kind in r.scan_text(path.read_bytes().decode("utf-8", errors="replace")):
                findings.append(f"{kind} in {rel}:{number}")
        if findings:
            for item in findings[:50]:
                print(item, file=sys.stderr)
            r.die("Review package aborted because a secret scan failed.", 2)

        lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(stage).as_posix()}\n" for p in files]
        (stage / "meta" / "SHA256.txt").write_text("".join(lines), encoding="utf-8")

        target = out / f"{name}.zip"
        tmp = out / f".{name}.zip.tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(p for p in stage.rglob("*") if p.is_file()):
                archive.write(path, path.relative_to(stage).as_posix())
        os.replace(tmp, target)
        print(target)
        return 0
    finally:
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
