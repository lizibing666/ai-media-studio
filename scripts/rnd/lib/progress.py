"""R&D progress stored only on origin/rnd-state."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

PHASES = ("develop", "checks", "review", "pr", "blocked")
LEASE_HOURS = 4
DEFAULT_LIMITS = {
    "extra_budget_usd": 0,
    "deepseek_real_calls": False,
    "max_concurrent": 1,
    "max_tasks_per_day": 1,
    "max_retries": 3,
    "max_deepseek_calls_per_day": 0,
}


def limits_path() -> Path:
    return r.ROOT / "docs" / "rnd" / "LIMITS.json"


def load_limits() -> dict:
    path = limits_path()
    if not path.is_file():
        r.die("拒绝：缺少 docs/rnd/LIMITS.json。", 2)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        r.die("拒绝：LIMITS.json 不是有效 JSON。", 2)
    if not isinstance(data, dict):
        r.die("拒绝：LIMITS.json 必须是对象。", 2)
    out = dict(DEFAULT_LIMITS)
    out.update(data)
    if "max_tasks_per_round" in data and "max_tasks_per_day" not in data:
        out["max_tasks_per_day"] = data["max_tasks_per_round"]
    return out


def today() -> str:
    import os
    import re

    override = os.environ.get("RND_TODAY", "").strip()
    if override:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", override):
            r.die("拒绝：RND_TODAY 必须是 YYYY-MM-DD。", 2)
        return override
    return r.now()[:10]


def lease_until() -> str:
    stamp = datetime.now(r.SHANGHAI) + timedelta(hours=LEASE_HOURS)
    return stamp.strftime("%Y-%m-%d %H:%M:%S Asia/Shanghai")


def lease_expired(active: dict | None) -> bool:
    if not active:
        return True
    until = str(active.get("lease_until") or "")
    if not until:
        return True
    try:
        parsed = datetime.strptime(until.replace(" Asia/Shanghai", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=r.SHANGHAI)
    except ValueError:
        return True
    return datetime.now(r.SHANGHAI) >= parsed


def agent_id(*, required: bool = False) -> str:
    import os

    explicit = os.environ.get("RND_AGENT_ID", "").strip()
    if explicit:
        return explicit
    session = os.environ.get("CURSOR_CONVERSATION_ID", "").strip()
    if session:
        return session
    if required:
        r.die("拒绝：缺少 RND_AGENT_ID，且没有 Cloud Agent 会话标识 CURSOR_CONVERSATION_ID。", 2)
    return ""


def retries_exhausted(attempt: object, max_retries: object) -> bool:
    try:
        return int(attempt or 0) >= int(max_retries)
    except (TypeError, ValueError):
        r.die("拒绝：max_retries 无效。", 2)
    return True


def update_progress(args) -> int:
    root = r.ROOT
    cg.require_running("写入进度", root)
    me = agent_id(required=True)
    current_branch = r.branch(root)
    if args.branch and args.branch != current_branch:
        r.die(f"拒绝：进度分支 {args.branch} 与当前分支 {current_branch} 不一致。", 2)

    def editor(state, review):
        state = dict(state)
        active = dict(state.get("active") or {})
        if active.get("task") and active.get("task") != args.task:
            r.die(f"拒绝：当前活动任务是 {active.get('task')}。", 2)
        owner = str(active.get("owner") or "")
        if owner and owner != me and not lease_expired(active):
            r.die("拒绝：活动任务租约仍由其他 Agent 持有。", 2)
        recorded_branch = str(active.get("branch") or "")
        if recorded_branch and recorded_branch != current_branch:
            r.die(f"拒绝：活动任务分支是 {recorded_branch}，当前分支是 {current_branch}。", 2)
        active.update({
            "task": args.task,
            "phase": args.phase,
            "branch": current_branch,
            "head": args.head or r.head_sha(root),
            "fingerprint": args.fingerprint or r.fingerprint(root),
            "owner": me,
            "lease_until": lease_until(),
            "attempt": int(active.get("attempt") or 0),
            "updated_at": r.now(),
        })
        if args.note:
            active["note"] = args.note
        state["active"] = active
        return state, review

    state = rnd_state.mutate(root, editor)
    print(json.dumps(state.get("active"), ensure_ascii=False))
    return 0


def boot_hint(root: Path | None = None) -> dict:
    root = root or r.ROOT
    limits = load_limits()
    mode = cg.control_mode(root)
    state = rnd_state.load_state(root)
    hint: dict = {"action": "idle", "limits": limits, "control": mode, "active": state.get("active")}
    if mode != "running":
        hint["action"] = "refuse"
        hint["reason"] = f"CONTROL 为 {mode}，禁止调度与续跑"
        return hint
    active = state.get("active")
    if not isinstance(active, dict) or not active.get("task"):
        return hint
    row = cg.task_row(root, active["task"])
    if row is None:
        hint.update({"action": "blocked", "reason": "活动任务不在当前台账", "task": active.get("task")})
        return hint
    if row.get("授权") != "已授权" or row.get("状态") not in cg.RESUMABLE_STATUS:
        hint.update({"action": "blocked", "reason": "活动任务未授权或状态不可续跑", "task": active["task"]})
        return hint
    if active.get("phase") not in cg.RESUMABLE_PHASES:
        hint.update({"action": "blocked", "reason": "phase 不可续跑", "task": active["task"]})
        return hint
    if retries_exhausted(active.get("attempt"), limits.get("max_retries", 3)):
        hint.update({"action": "blocked", "reason": "超过 max_retries", "task": active["task"]})
        return hint
    branch_name = active.get("branch") or ""
    return {
        **hint,
        "action": "resume",
        "task": active["task"],
        "status": row.get("状态"),
        "phase": active.get("phase", "develop"),
        "branch": branch_name,
        "head": active.get("head"),
        "checkout": f"git fetch origin {branch_name} && git switch {branch_name}" if branch_name else "",
        "next": "按 docs/rnd/LOOP.md 对应阶段继续",
    }


def cmd_boot(_args) -> int:
    hint = boot_hint()
    print(json.dumps(hint, ensure_ascii=False, indent=2))
    if hint.get("action") == "refuse":
        return 3
    if hint.get("action") == "blocked":
        return 2
    return 0


def cmd_recover(_args) -> int:
    import subprocess

    root = r.ROOT
    state = rnd_state.load_state(root)
    data = state.get("review")
    if not isinstance(data, dict) or data.get("format") != "ai-media-studio-review/1":
        r.die("拒绝：共享状态中没有有效审查结论。", 2)
    reviewed = str(data.get("head") or "")
    local = r.head_sha(root)
    if not r.is_exempt_only_descendant(root, reviewed, local):
        r.die("拒绝：本地 HEAD 必须等于审查结论的 head，或处于只修改豁免文件的后代。", 2)
    out = root / "tmp" / "recovered-review.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(out, data)
    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/record-review.sh"), "import", str(out), "--task", str(data.get("task", ""))],
        cwd=root,
    )
    if proc.returncode != 0:
        r.die("recover-review：import 校验未通过。", proc.returncode or 2)
    print(f"recovered+imported: {out}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/progress.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("update")
    p.add_argument("--task", required=True)
    p.add_argument("--phase", required=True, choices=PHASES)
    p.add_argument("--branch", default="")
    p.add_argument("--head", default="")
    p.add_argument("--fingerprint", default="")
    p.add_argument("--note", default="")
    sub.add_parser("boot").set_defaults(fn=cmd_boot)
    sub.add_parser("recover-review").set_defaults(fn=cmd_recover)
    args = parser.parse_args(argv)
    if args.cmd == "update":
        return update_progress(args)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
