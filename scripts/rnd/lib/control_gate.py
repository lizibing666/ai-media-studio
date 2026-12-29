"""Shared CONTROL gate. Authoritative mode lives on origin/rnd-state."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

RESUMABLE_STATUS = frozenset({"进行中", "待审查"})
RESUMABLE_PHASES = frozenset({"develop", "checks", "review", "pr"})


def control_mode(root: Path | None = None) -> str:
    return rnd_state.control_mode(root or r.ROOT)


def require_running(action: str, root: Path | None = None) -> None:
    mode = control_mode(root)
    if mode != "running":
        r.die(f"拒绝：CONTROL 为 {mode}，禁止{action}。", 2)


def task_row(root: Path, task_id: str) -> dict | None:
    from ledger import Table  # noqa: E402

    path = root / "docs" / "rnd" / "TASK_LEDGER.md"
    if not path.is_file():
        return None
    for row in Table(path).rows:
        if row.get("编号") == task_id:
            return row
    return None
