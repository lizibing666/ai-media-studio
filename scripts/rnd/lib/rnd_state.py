"""Shared R&D state on git branch rnd-state (ordinary push, retry on conflict)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

BRANCH = "rnd-state"
REL_DIR = "rnd-remote"
STATE_NAME = "state.json"
REVIEW_NAME = "review-snapshot.json"
MAX_PUSH_TRIES = 5


def _run(root: Path, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd or root), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def fetch(root: Path) -> None:
    _run(root, "fetch", "origin", BRANCH, check=False)


def remote_has_branch(root: Path) -> bool:
    fetch(root)
    return _run(root, "rev-parse", "--verify", f"refs/remotes/origin/{BRANCH}", check=False).returncode == 0


def empty_state() -> dict:
    return {
        "version": 1,
        "progress": {"version": 1, "active": "", "tasks": {}, "round_tasks": 0},
        "usage": {"day": "", "calls": 0, "spent_usd": 0.0},
        "lease": {"holder": "", "task": "", "branch": ""},
    }


def read_file_from_ref(root: Path, ref: str, rel: str) -> dict | None:
    out = _run(root, "show", f"{ref}:{REL_DIR}/{rel}", check=False)
    if out.returncode != 0:
        return None
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError:
        r.die(f"拒绝：origin/{BRANCH} 上 {rel} 不是有效 JSON。", 2)
    return data if isinstance(data, dict) else None


def load_state(root: Path) -> dict:
    if remote_has_branch(root):
        data = read_file_from_ref(root, f"origin/{BRANCH}", STATE_NAME)
        if data is not None:
            return data
    return empty_state()


def load_review_snapshot(root: Path) -> dict | None:
    if not remote_has_branch(root):
        return None
    return read_file_from_ref(root, f"origin/{BRANCH}", REVIEW_NAME)


def _worktree_push(root: Path, editor) -> None:
    fetch(root)
    tmp = tempfile.mkdtemp(prefix="rnd-state-wt.")
    wt = Path(tmp)
    base = f"origin/{BRANCH}" if remote_has_branch(root) else None
    try:
        if base:
            _run(root, "worktree", "add", "-B", BRANCH, str(wt), base)
        else:
            _run(root, "worktree", "add", "-B", BRANCH, str(wt), "HEAD")
            _run(root, "rm", "-rf", str(wt / REL_DIR), cwd=wt, check=False)
        (wt / REL_DIR).mkdir(parents=True, exist_ok=True)
        state_path = wt / REL_DIR / STATE_NAME
        review_path = wt / REL_DIR / REVIEW_NAME
        state = empty_state()
        if state_path.is_file():
            state = json.loads(state_path.read_text(encoding="utf-8"))
        review = None
        if review_path.is_file():
            review = json.loads(review_path.read_text(encoding="utf-8"))
        state, review = editor(state, review)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if review is None:
            if review_path.is_file():
                review_path.unlink()
        else:
            review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _run(root, "add", REL_DIR, cwd=wt)
        if _run(root, "diff", "--cached", "--quiet", cwd=wt, check=False).returncode != 0:
            _run(root, "-c", "user.email=rnd-state@local", "-c", "user.name=rnd-state",
                 "commit", "-m", "rnd-state: update", cwd=wt)
        last_err = ""
        for attempt in range(MAX_PUSH_TRIES):
            push = _run(root, "push", "origin", BRANCH, cwd=wt, check=False)
            if push.returncode == 0:
                return
            last_err = push.stderr or push.stdout
            fetch(root)
            _run(root, "fetch", "origin", BRANCH, cwd=wt, check=False)
            _run(root, "pull", "--no-rebase", "origin", BRANCH, cwd=wt, check=False)
            time.sleep(0.2 * (attempt + 1))
        r.die(f"拒绝：推送 {BRANCH} 失败（已重试）：{last_err}", 2)
    finally:
        _run(root, "worktree", "remove", "--force", str(wt), check=False)


def mutate(root: Path, editor) -> None:
    def wrap(state, review):
        return editor(state, review)

    _worktree_push(root, wrap)


def sync_local_progress_file(root: Path, state: dict) -> None:
    from progress import BEGIN, END, progress_path  # noqa: E402

    prog = state.get("progress") or empty_state()["progress"]
    path = progress_path()
    body = json.dumps(prog, ensure_ascii=False, indent=2)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"# 研发闭环进度\n\n修订：{r.now()[:10]}。镜像自 origin/{BRANCH}，流程见 docs/rnd/LOOP.md。\n\n{BEGIN}\n{body}\n{END}\n",
            encoding="utf-8",
        )
        return
    text = path.read_text(encoding="utf-8")
    import re as _re

    block = f"{BEGIN}\n{body}\n{END}"
    if BEGIN in text:
        text = _re.sub(_re.escape(BEGIN) + r".*?" + _re.escape(END), block, text, count=1, flags=_re.S)
    else:
        text = text.rstrip() + f"\n\n{block}\n"
    r.write_text(path, text)


def pull_mirror(root: Path) -> dict:
    state = load_state(root)
    sync_local_progress_file(root, state)
    snap = load_review_snapshot(root)
    if snap:
        r.write_json(root / "docs" / "rnd" / "REVIEW_SNAPSHOT.json", snap)
    return state


def init_bare_remote_for_tests(bare: Path, seed: dict | None = None) -> None:
    bare.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
    tmp = tempfile.mkdtemp()
    repo = Path(tmp) / "seed"
    subprocess.run(["git", "init", "-q", "-b", BRANCH, str(repo)], check=True)
    (repo / REL_DIR).mkdir()
    (repo / REL_DIR / STATE_NAME).write_text(json.dumps(seed or empty_state(), indent=2) + "\n")
    subprocess.run(["git", "-C", str(repo), "add", REL_DIR], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@t.invalid", "-c", "user.name=t", "commit", "-qm", "init"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "push", "-u", str(bare), BRANCH], check=True)


def point_origin_at(root: Path, bare: Path) -> None:
    if _run(root, "remote", "get-url", "origin", check=False).returncode != 0:
        _run(root, "remote", "add", "origin", str(bare))
    else:
        _run(root, "remote", "set-url", "origin", str(bare))


def cmd_pull(_args) -> int:
    pull_mirror(r.ROOT)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="rnd-state")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pull").set_defaults(fn=cmd_pull)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))