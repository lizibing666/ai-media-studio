"""Scheduling entry for the coordinator Cloud Agent."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import progress  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

TASK_RE = re.compile(r"(?<![A-Za-z0-9_-])([A-Z]{2,10}-\d{2,4}|[A-Z]+-\d+)(?![A-Za-z0-9_-])")


def _limits_ok(limits: dict) -> None:
    if float(limits.get("extra_budget_usd", 0)) != 0:
        r.die("拒绝：extra_budget_usd 必须为 0。", 2)
    if limits.get("deepseek_real_calls"):
        r.die("拒绝：deepseek_real_calls 必须为 false。", 2)
    if int(limits.get("max_tasks_per_round", 1)) == 0:
        r.die("拒绝：max_tasks_per_round 为 0。", 2)


def open_pr_conflicts(root: Path, task_id: str, branch: str) -> list[str]:
    try:
        out = subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--limit", "50", "--json", "number,headRefName,title,body"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if out.returncode != 0:
        return []
    try:
        items = json.loads(out.stdout)
    except ValueError:
        return []
    hits = []
    if not isinstance(items, list):
        return hits
    for pr in items:
        text = f"{pr.get('title','')}\n{pr.get('body','')}\n{pr.get('headRefName','')}"
        if TASK_RE.search(text) and pr.get("headRefName") != branch and task_id in text:
            hits.append(f"#{pr.get('number')} {pr.get('headRefName')}")
    return hits


def reconcile_merged(root: Path) -> int:
    state = rnd_state.load_state(root)
    prog = state.get("progress") or {}
    active = (prog.get("active") or "").strip()
    if not active:
        return 0
    entry = (prog.get("tasks") or {}).get(active, {})
    branch = entry.get("branch") or ""
    if not branch:
        return 0
    try:
        out = subprocess.run(
            ["gh", "pr", "list", "--head", branch, "--state", "merged", "--json", "number,mergedAt"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return 0
        items = json.loads(out.stdout)
        if isinstance(items, list) and items:
            def _clear(s, _r):
                p = s.get("progress") or {}
                p["active"] = ""
                if active in (p.get("tasks") or {}):
                    p["tasks"][active]["phase"] = "done"
                s["progress"] = p
                return s, None

            rnd_state.mutate(root, _clear)
            print(json.dumps({"action": "reconciled", "task": active, "pr_merged": items[0].get("number")}))
    except (ValueError, OSError, subprocess.TimeoutExpired):
        pass
    return 0


def dispatch(_args) -> int:
    root = r.ROOT
    limits = progress.load_limits()
    _limits_ok(limits)
    try:
        rnd_state.pull_mirror(root)
    except SystemExit:
        pass
    reconcile_merged(root)

    mode = cg.control_mode(root)
    if mode != "running":
        out = {"action": "refuse", "reason": f"CONTROL 为 {mode}，调度与续跑均已停止"}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 3

    state = rnd_state.load_state(root)
    prog = state.get("progress") or {}
    active = (prog.get("active") or "").strip()
    max_conc = int(limits.get("max_concurrent", 1))
    if max_conc == 0:
        r.die("拒绝：max_concurrent 为 0。", 2)

    target = cg.resume_target(root)
    if target:
        task_id, row, entry = target
        attempt = int(entry.get("attempt") or 0)
        if attempt >= int(limits.get("max_retries", 3)):
            r.die("拒绝：超过 max_retries。", 2)
        branch = entry.get("branch") or r.branch(root)
        conflicts = open_pr_conflicts(root, task_id, branch)
        if conflicts:
            r.die(f"拒绝：任务 {task_id} 已有 Open PR：{', '.join(conflicts)}", 2)
        hint = {
            "action": "resume",
            "task": task_id,
            "status": row.get("状态"),
            "phase": entry.get("phase"),
            "branch": branch,
            "head": entry.get("head"),
        }
        print(json.dumps(hint, ensure_ascii=False, indent=2))
        return 0

    round_tasks = int(prog.get("round_tasks") or 0)
    if round_tasks >= int(limits.get("max_tasks_per_round", 1)):
        r.die("拒绝：本轮已达 max_tasks_per_round。", 2)

    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/next-task.sh")],
        cwd=root, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(json.dumps({"action": "none", "exit": proc.returncode, "stderr": proc.stderr.strip()}, ensure_ascii=False))
        return proc.returncode
    print(proc.stdout.strip())
    print(json.dumps({"action": "next", "limits": limits}, ensure_ascii=False))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/dispatch.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("once").set_defaults(fn=dispatch)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))