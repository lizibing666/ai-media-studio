"""Scheduling entry. Reads shared rnd-state; paused paths never write."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import progress  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402


def _int_limit(limits: dict, key: str) -> int:
    try:
        return int(limits.get(key, 0))
    except (TypeError, ValueError):
        r.die(f"拒绝：{key} 不是整数。", 2)
    return 0


def open_prs(root: Path) -> list[dict]:
    try:
        out = subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", "number,headRefName,title,body"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        r.die(f"拒绝：无法查询 Open PR（{type(exc).__name__}）。", 2)
    if out.returncode != 0:
        r.die("拒绝：gh pr list 失败，调度保持关闭。", 2)
    try:
        items = json.loads(out.stdout)
    except ValueError:
        r.die("拒绝：Open PR 列表不是 JSON。", 2)
    if not isinstance(items, list):
        r.die("拒绝：Open PR 列表无效。", 2)
    return items


def ledger_ids(root: Path) -> list[str]:
    tasks = rnd_state.load_state(root).get("tasks") or {}
    return [task_id for task_id in tasks if task_id]


def pr_covers_task(pr: dict, task_id: str) -> bool:
    text = f"{pr.get('title', '')}\n{pr.get('body', '')}\n{pr.get('headRefName', '')}"
    return task_id in text


def reconcile_merged(root: Path, state: dict) -> dict:
    active = state.get("active")
    if not isinstance(active, dict) or not active.get("branch"):
        return state
    try:
        out = subprocess.run(
            ["gh", "pr", "list", "--head", active["branch"], "--state", "merged", "--json", "number"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        r.die("拒绝：无法查询已合并 PR。", 2)
    if out.returncode != 0:
        r.die("拒绝：查询已合并 PR 失败。", 2)
    try:
        items = json.loads(out.stdout or "[]")
    except ValueError:
        r.die("拒绝：已合并 PR 列表无效。", 2)
    if not (isinstance(items, list) and items):
        return state

    task_id = str(active.get("task") or "")

    def editor(s, review):
        s = dict(s)
        s["active"] = None
        if task_id:
            tasks = dict(s.get("tasks") or {})
            item = dict(tasks.get(task_id) or {})
            if item:
                item["status"] = "已完成"
                tasks[task_id] = item
                s["tasks"] = tasks
        return s, review

    return rnd_state.mutate(root, editor)


def dispatch(_args) -> int:
    root = r.ROOT
    limits = progress.load_limits()
    if float(limits.get("extra_budget_usd", 0) or 0) != 0:
        r.die("拒绝：extra_budget_usd 必须为 0。", 2)
    if limits.get("deepseek_real_calls"):
        r.die("拒绝：deepseek_real_calls 必须为 false。", 2)

    mode = cg.control_mode(root)
    if mode != "running":
        print(json.dumps({"action": "refuse", "reason": f"CONTROL 为 {mode}，调度与续跑均已停止"}, ensure_ascii=False, indent=2))
        return 3

    owner = progress.agent_id(required=True)
    max_conc = _int_limit(limits, "max_concurrent")
    max_day = _int_limit(limits, "max_tasks_per_day")
    max_retries = _int_limit(limits, "max_retries")
    if max_conc <= 0:
        r.die("拒绝：max_concurrent 为 0 或负数。", 2)
    if max_day <= 0:
        r.die("拒绝：max_tasks_per_day 为 0 或负数。", 2)
    if max_retries < 0:
        r.die("拒绝：max_retries 无效。", 2)

    state = rnd_state.load_state(root)
    hint = progress.boot_hint(root)
    if hint.get("action") == "resume":
        active = dict(state.get("active") or {})
        if progress.retries_exhausted(active.get("attempt"), max_retries):
            r.die("拒绝：超过 max_retries。", 2)
        if not progress.lease_expired(active) and active.get("owner") and active.get("owner") != owner:
            r.die("拒绝：活动任务租约仍由其他 Agent 持有。", 2)
        task_id = str(active.get("task") or "")
        for pr in open_prs(root):
            if task_id and pr_covers_task(pr, task_id):
                r.die(f"拒绝：任务 {task_id} 已有 Open PR #{pr.get('number')} {pr.get('headRefName')}", 2)

        def bump(s, review):
            s = dict(s)
            cur = dict(s.get("active") or {})
            if progress.retries_exhausted(cur.get("attempt"), max_retries):
                r.die("拒绝：超过 max_retries。", 2)
            cur["attempt"] = int(cur.get("attempt") or 0) + 1
            cur["owner"] = owner
            cur["lease_until"] = progress.lease_until()
            cur["updated_at"] = r.now()
            s["active"] = cur
            return s, review

        state = rnd_state.mutate(root, bump)
        active = state.get("active") or {}
        print(json.dumps({
            "action": "resume",
            "task": active.get("task"),
            "branch": active.get("branch"),
            "phase": active.get("phase"),
            "head": active.get("head"),
            "attempt": active.get("attempt"),
            "checkout": f"git fetch origin {active.get('branch')} && git switch {active.get('branch')}",
            "next": "按 docs/rnd/LOOP.md 对应阶段继续",
        }, ensure_ascii=False, indent=2))
        return 0

    state = reconcile_merged(root, state)
    hint = progress.boot_hint(root)
    if hint.get("action") == "blocked":
        print(json.dumps(hint, ensure_ascii=False, indent=2))
        return 2
    if hint.get("action") == "resume":
        r.die("拒绝：合并结清后仍有可续跑任务，请重新 dispatch。", 2)
    active = state.get("active")
    if isinstance(active, dict) and active.get("task") and not progress.lease_expired(active):
        r.die("拒绝：已有未过期租约的活动任务，达到并发上限。", 2)

    day = progress.today()
    started = int(state.get("tasks_started_today") or 0) if state.get("day") == day else 0
    if started >= max_day:
        print(json.dumps({
            "action": "deferred",
            "reason": "本日已达 max_tasks_per_day，下一项保留到次日",
            "day": day,
        }, ensure_ascii=False, indent=2))
        return 0

    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/next-task.sh")],
        cwd=root, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(json.dumps({"action": "none", "exit": proc.returncode, "stderr": proc.stderr.strip()}, ensure_ascii=False))
        return proc.returncode
    task = json.loads(proc.stdout)
    task_id = task.get("编号")
    ids = set(ledger_ids(root))
    if task_id not in ids:
        r.die("拒绝：选出的任务编号不在台账中。", 2)
    for pr in open_prs(root):
        if pr_covers_task(pr, task_id):
            r.die(f"拒绝：任务 {task_id} 已有 Open PR #{pr.get('number')} {pr.get('headRefName')}", 2)

    def start(s, review):
        s = dict(s)
        day_now = progress.today()
        if s.get("day") != day_now:
            s["day"] = day_now
            s["tasks_started_today"] = 0
        s["tasks_started_today"] = int(s.get("tasks_started_today") or 0) + 1
        s["active"] = {
            "task": task_id,
            "phase": "develop",
            "branch": "",
            "head": "",
            "fingerprint": "",
            "owner": owner,
            "lease_until": progress.lease_until(),
            "attempt": 0,
            "updated_at": r.now(),
        }
        return s, review

    rnd_state.mutate(root, start)
    print(proc.stdout.strip())
    print(json.dumps({
        "action": "next",
        "task": task_id,
        "next": "从 origin/main 新建功能分支，然后按 docs/rnd/LOOP.md 第 4 步继续",
        "limits": limits,
    }, ensure_ascii=False))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/dispatch.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("once").set_defaults(fn=dispatch)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
