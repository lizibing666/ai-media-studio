"""Shared R&D state on orphan branch rnd-state.

All writes: fetch latest → apply editor → ordinary push; on conflict re-fetch and re-apply.
Never force-push. Never mirror into tracked working-tree files.
"""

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
STATE_FILE = "state.json"
MAX_PUSH_TRIES = 6
FETCH_REFSPEC = f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}"
MISSING_MARKERS = (
    "couldn't find remote ref",
    "could not find remote ref",
    "remote ref does not exist",
    "not found in upstream",
)


def _git(root: Path, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd or root), *args],
        capture_output=True,
        text=True,
        check=check,
    )


def empty_state() -> dict:
    return {
        "version": 1,
        "control": {
            "mode": "paused",
            "updated": "",
            "last_reason": "default paused until shared state exists",
            "owner_authorization": "none",
        },
        "active": None,
        "day": "",
        "tasks_started_today": 0,
        "usage": {"day": "", "calls": 0, "spent_usd": 0.0},
        "review": None,
        "tasks": {},
    }


def _is_missing_ref(stderr: str, stdout: str) -> bool:
    text = f"{stderr}\n{stdout}".lower()
    return any(m in text for m in MISSING_MARKERS)


def fetch(root: Path) -> bool:
    """Fetch rnd-state. Return True if the remote branch exists. Other failures die."""
    proc = _git(root, "fetch", "origin", FETCH_REFSPEC, check=False)
    if proc.returncode == 0:
        return True
    if _is_missing_ref(proc.stderr, proc.stdout):
        return False
    r.die(f"拒绝：无法获取 origin/{BRANCH}：{(proc.stderr or proc.stdout).strip()}", 2)
    return False


def _read_state_blob(root: Path) -> dict | None:
    out = _git(root, "show", f"refs/remotes/origin/{BRANCH}:{STATE_FILE}", check=False)
    if out.returncode != 0:
        r.die(f"拒绝：origin/{BRANCH} 缺少 {STATE_FILE}。", 2)
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError:
        r.die(f"拒绝：origin/{BRANCH}:{STATE_FILE} 不是有效 JSON。", 2)
    if not isinstance(data, dict):
        r.die(f"拒绝：origin/{BRANCH}:{STATE_FILE} 必须是对象。", 2)
    return data


def load_state(root: Path) -> dict:
    if fetch(root):
        data = _read_state_blob(root)
        merged = empty_state()
        merged.update(data)
        if not isinstance(merged.get("control"), dict):
            merged["control"] = empty_state()["control"]
        if not isinstance(merged.get("tasks"), dict):
            merged["tasks"] = {}
        return merged
    return empty_state()


def control_mode(root: Path) -> str:
    mode = (load_state(root).get("control") or {}).get("mode")
    return mode if mode in ("running", "paused") else "invalid"


def _commit_state_tree(work: Path, state: dict) -> str:
    path = work / STATE_FILE
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _git(work, "add", STATE_FILE)
    env_commit = [
        "-c", "user.email=rnd-state@local", "-c", "user.name=rnd-state",
        "commit", "-q", "-m", "rnd-state: update",
    ]
    _git(work, *env_commit)
    return _git(work, "rev-parse", "HEAD").stdout.strip()


def _init_orphan_and_push(root: Path, state: dict) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="rnd-state-init."))
    try:
        _git(root, "init", "-q", str(tmp), check=True)
        sha = _commit_state_tree(tmp, state)
        push = _git(root, "push", "origin", f"{sha}:refs/heads/{BRANCH}", check=False)
        if push.returncode != 0:
            # Another writer may have created the branch; caller retries via mutate loop.
            raise RuntimeError(push.stderr or push.stdout)
    finally:
        subprocess.run(["rm", "-rf", str(tmp)], check=False)


def mutate(root: Path, editor, *, allow_create: bool = False, create_only: bool = False) -> dict:
    """Read latest remote state, apply editor, ordinary push; retry on conflict."""
    if create_only and not allow_create:
        r.die("拒绝：create_only 需要 allow_create。", 2)
    last_err = ""
    for attempt in range(MAX_PUSH_TRIES):
        exists = fetch(root)
        if exists:
            if create_only:
                r.die("拒绝：origin/rnd-state 已存在，init-paused 不得改写现有共享状态。", 2)
            current = _read_state_blob(root)
            base = empty_state()
            base.update(current)
            if not isinstance(base.get("tasks"), dict):
                base["tasks"] = {}
            parent = _git(root, "rev-parse", f"refs/remotes/origin/{BRANCH}").stdout.strip()
        else:
            if not allow_create:
                r.die(
                    "拒绝：origin/rnd-state 尚未初始化。"
                    "只能由带所有者授权说明的 init-paused（paused）或 resume（running）创建。",
                    2,
                )
            base = empty_state()
            parent = None
        review = base.get("review")
        try:
            new_state, new_review = editor(dict(base), review)
        except SystemExit:
            raise
        except Exception as exc:
            r.die(f"拒绝：rnd-state 更新被拒绝：{exc}", 2)
        if not isinstance(new_state, dict):
            r.die("拒绝：rnd-state editor 必须返回状态对象。", 2)
        new_state = dict(new_state)
        new_state["review"] = new_review
        new_state.setdefault("version", 1)
        if not isinstance(new_state.get("tasks"), dict):
            new_state["tasks"] = dict(base.get("tasks") or {})

        tmp = Path(tempfile.mkdtemp(prefix="rnd-state-mut."))
        try:
            subprocess.run(["git", "init", "-q", str(tmp)], check=True, capture_output=True)
            url = _git(root, "remote", "get-url", "origin").stdout.strip()
            _git(tmp, "remote", "add", "origin", url)
            if parent:
                fetched = _git(tmp, "fetch", "origin", FETCH_REFSPEC, check=False)
                if fetched.returncode != 0:
                    last_err = fetched.stderr or fetched.stdout
                    time.sleep(0.15 * (attempt + 1))
                    continue
                _git(tmp, "checkout", "-q", "-B", BRANCH, f"refs/remotes/origin/{BRANCH}")
            else:
                _git(tmp, "checkout", "-q", "-b", BRANCH)
            (tmp / STATE_FILE).write_text(json.dumps(new_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _git(tmp, "add", STATE_FILE)
            status = _git(tmp, "status", "--porcelain")
            if status.stdout.strip():
                _git(tmp, "-c", "user.email=rnd-state@local", "-c", "user.name=rnd-state",
                     "commit", "-q", "-m", "rnd-state: update")
            push = _git(tmp, "push", "origin", f"HEAD:refs/heads/{BRANCH}", check=False)
            if push.returncode == 0:
                fetch(root)
                return new_state
            last_err = push.stderr or push.stdout
        finally:
            subprocess.run(["rm", "-rf", str(tmp)], check=False)
        time.sleep(0.15 * (attempt + 1))
    r.die(f"拒绝：推送 {BRANCH} 失败（已重试）：{last_err}", 2)
    return {}


def init_bare_remote_for_tests(bare: Path, seed: dict | None = None) -> None:
    bare.parent.mkdir(parents=True, exist_ok=True)
    if not bare.exists():
        subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
    tmp = Path(tempfile.mkdtemp(prefix="rnd-state-seed."))
    try:
        repo = tmp / "seed"
        subprocess.run(["git", "init", "-q", "-b", BRANCH, str(repo)], check=True)
        state = seed or empty_state()
        (repo / STATE_FILE).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", STATE_FILE], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.email=t@t.invalid", "-c", "user.name=t", "commit", "-qm", "init"],
            check=True,
        )
        subprocess.run(["git", "-C", str(repo), "push", str(bare), f"HEAD:refs/heads/{BRANCH}"], check=True)
    finally:
        subprocess.run(["rm", "-rf", str(tmp)], check=False)


def point_origin_at(root: Path, bare: Path) -> None:
    if _git(root, "remote", "get-url", "origin", check=False).returncode != 0:
        _git(root, "remote", "add", "origin", str(bare))
    else:
        _git(root, "remote", "set-url", "origin", str(bare))


def tasks_from_ledger(root: Path) -> dict:
    from ledger import Table  # noqa: E402

    path = root / "docs" / "rnd" / "TASK_LEDGER.md"
    if not path.is_file():
        return {}
    tasks = {}
    for row in Table(path).rows:
        task_id = (row.get("编号") or "").strip()
        if not task_id:
            continue
        tasks[task_id] = {
            "id": task_id,
            "title": row.get("任务") or "",
            "priority": row.get("优先级") or "P9",
            "status": row.get("状态") or "",
            "auth": row.get("授权") or "",
            "note": row.get("说明") or "",
        }
    return tasks


def task_as_row(task_id: str, item: dict) -> dict:
    return {
        "编号": task_id,
        "任务": item.get("title") or "",
        "优先级": item.get("priority") or "P9",
        "状态": item.get("status") or "",
        "授权": item.get("auth") or "",
        "说明": item.get("note") or "",
    }


def cmd_show(_args) -> int:
    print(json.dumps(load_state(r.ROOT), ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/rnd-state.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show").set_defaults(fn=cmd_show)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
