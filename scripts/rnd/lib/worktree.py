"""Create a new-branch worktree and enforce parallel file ownership."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

BRANCH_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)+$")
# Shared files that only one owner at a time may change during parallel work.
SHARED = ("AGENTS.md", "docs/rnd", "docs/TECHNICAL_ARCHITECTURE.md", "packages/shared",
          ".github", ".cursor", "scripts/rnd", "apps/api/alembic", "apps/api/app/models")


def common_dir(root: Path) -> Path:
    raw = r.git_text(root, "rev-parse", "--git-common-dir").strip()
    path = Path(raw)
    return path if path.is_absolute() else (root / path).resolve()


def validate_branch(root: Path, name: str) -> None:
    if not BRANCH_RE.fullmatch(name) or len(name) > 100 or ".." in name or name.endswith(".lock"):
        r.die("分支名不合法：需要形如 prefix/name，只含小写字母、数字、. _ -。", 2)
    if subprocess.run(["git", "check-ref-format", f"refs/heads/{name}"]).returncode != 0:
        r.die("分支名不符合 git 规则。", 2)
    refs = [f"refs/heads/{name}", f"refs/remotes/origin/{name}"]
    for ref in refs:
        if subprocess.run(["git", "-C", str(root), "show-ref", "--verify", "--quiet", ref]).returncode == 0:
            r.die(f"分支 {name} 已存在。worktree-add 只用于新建分支。", 2)


def normalize(path: str) -> str:
    p = PurePosixPath(path.strip().rstrip("/"))
    if p.is_absolute() or ".." in p.parts or str(p) in ("", ".") or any(c in str(p) for c in "*?["):
        r.die(f"所有权路径必须是仓库内的相对文件或目录：{path}", 2)
    return str(p)


def overlaps(a: str, b: str) -> bool:
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def live_worktrees(root: Path) -> set[str]:
    out = r.git_text(root, "worktree", "list", "--porcelain")
    return {os.path.realpath(line[9:]) for line in out.splitlines() if line.startswith("worktree ")}


def registry(root: Path) -> Path:
    return common_dir(root) / "rnd-ownership.json"


def load(root: Path) -> list[dict]:
    data = r.read_json(registry(root)) or []
    live = live_worktrees(root)
    return [e for e in data if os.path.realpath(e["worktree"]) in live]


def main_add(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/worktree-add.sh")
    parser.add_argument("branch")
    parser.add_argument("--start", default="origin/main")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--paths", required=True, help="comma-separated owned files or directories")
    parser.add_argument("--dest")
    parser.add_argument("--no-fetch", action="store_true")
    parser.add_argument("--skip-setup", action="store_true")
    args = parser.parse_args(argv)
    root = r.ROOT
    if not args.no_fetch and r.git_text(root, "remote").split().count("origin"):
        r.git(root, "fetch", "origin", "main")
    validate_branch(root, args.branch)
    start = r.git_text(root, "rev-parse", "--verify", "-q", f"{args.start}^{{commit}}", check=False).strip()
    if not start or args.start.startswith("-"):
        r.die(f"起点不存在：{args.start}", 2)
    paths = [normalize(p) for p in args.paths.split(",") if p.strip()]
    if not paths or not args.owner.strip():
        r.die("需要所有者和至少一个所有权路径。", 2)
    dest = Path(args.dest).expanduser().resolve() if args.dest else root.parent / f"{args.branch.replace('/', '-')}-worktree"
    if dest.exists() or dest == root or root in dest.parents:
        r.die(f"worktree 目录不可用：{dest}", 2)
    script = "scripts/rnd/setup-worktree.sh"
    if not args.skip_setup and subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{start}:{script}"],
                                              capture_output=True).returncode != 0:
        r.die(f"起点 {args.start} 中没有 {script}。请用 --start 指定包含研发脚本的提交。", 2)

    reg = registry(root)
    with open(reg.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = load(root)
        for entry in entries:
            for mine in paths:
                for theirs in entry["paths"]:
                    if overlaps(mine, theirs):
                        r.die(f"文件所有权冲突：{mine} 与 {entry['owner']}（{entry['branch']}）的 {theirs} 重叠。", 3)
        r.git(root, "worktree", "add", "--no-track", "-b", args.branch, str(dest), start)
        entries.append({"branch": args.branch, "owner": args.owner.strip(), "paths": paths,
                        "worktree": str(dest), "start": start, "created_at": r.now()})
        r.write_json(reg, entries)
    shared = [p for p in paths if any(overlaps(p, s) for s in SHARED)]
    if shared:
        print(f"注意：已独占共享路径 {', '.join(shared)}", file=sys.stderr)
    if not args.skip_setup:
        if subprocess.run(["bash", script], cwd=dest).returncode != 0:
            r.die(f"worktree 已创建但安装失败：{dest}", 4)
    print(dest)
    return 0


def main_check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/worktree-ownership.sh")
    parser.add_argument("--check", action="store_true", help="verify this worktree only changed owned paths")
    args = parser.parse_args(argv)
    root = r.ROOT
    entries = load(root)
    if not args.check:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
        return 0
    here = os.path.realpath(root)
    entry = next((e for e in entries if os.path.realpath(e["worktree"]) == here), None)
    if entry is None:
        r.die("当前 worktree 没有登记文件所有权。", 2)
    changed = set(r.nul_list(r.git(root, "diff", "--no-renames", "--name-only", "-z", entry["start"])))
    changed |= set(r.nul_list(r.git(root, "ls-files", "-z", "--others", "--exclude-standard")))
    bad = sorted(c for c in changed - r.STATUS_LEDGERS
                 if not any(c == p or c.startswith(p + "/") for p in entry["paths"]))
    if bad:
        for c in bad:
            print(f"越权修改：{c}", file=sys.stderr)
        return 3
    print(f"ownership ok: {entry['owner']} {len(changed)} files")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1]
    raise SystemExit((main_add if mode == "add" else main_check)(sys.argv[2:]))
