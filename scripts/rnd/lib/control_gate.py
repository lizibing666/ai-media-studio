"""CONTROL.md gate shared by dispatch, resume, and merge."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

RESUMABLE_STATUS = frozenset({"进行中", "待审查"})
RESUMABLE_PHASES = frozenset({"develop", "checks", "review", "pr"})


def control_mode(root: Path | None = None) -> str:
    root = root or r.ROOT
    text = (root / "docs/rnd/CONTROL.md").read_text(encoding="utf-8")
    modes = re.findall(r"^mode:\s*(\S+)\s*$", text, flags=re.M)
    return modes[0] if len(modes) == 1 else "invalid"


def require_running(action: str, root: Path | None = None) -> None:
    mode = control_mode(root)
    if mode != "running":
        r.die(f"拒绝：CONTROL 为 {mode}，禁止{action}。", 2)


def task_row(root: Path, task_id: str) -> dict | None:
    from ledger import Table, doc  # noqa: E402

    for row in Table(doc("TASK_LEDGER.md")).rows:
        if row.get("编号") == task_id:
            return row
    return None


def resume_target(root: Path) -> tuple[str, dict, dict] | None:
    from progress import read_state  # noqa: E402
    from rnd_state import load_state  # noqa: E402

    state = load_state(root)
    prog = state.get("progress") or {}
    if not (prog.get("active") or "").strip():
        prog = read_state(root)
    active = (prog.get("active") or "").strip()
    if not active:
        return None
    row = task_row(root, active)
    if row is None:
        return None
    entry = (prog.get("tasks") or {}).get(active, {})
    if row.get("授权") != "已授权":
        return None
    if row.get("状态") not in RESUMABLE_STATUS:
        return None
    phase = entry.get("phase", "develop")
    if phase not in RESUMABLE_PHASES:
        return None
    return active, row, entry


def assert_resume_allowed(root: Path) -> None:
    if control_mode(root) != "paused":
        r.die("拒绝：仅在 CONTROL 为 paused 时可执行 resume。", 2)
    if resume_target(root) is None:
        r.die("拒绝：没有已授权且可续跑的任务，禁止恢复 running。", 2)