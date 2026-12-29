"""Git-backed R&D progress (excluded from code-tree fingerprint)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

from ledger import Table, doc, TASK_STATES  # noqa: E402

BEGIN = "<!-- rnd:progress:begin -->"
END = "<!-- rnd:progress:end -->"
PHASES = ("develop", "checks", "review", "pr", "blocked")
DEFAULT_LIMITS = {
    "extra_budget_usd": 0,
    "deepseek_real_calls": False,
    "max_concurrent": 1,
    "max_tasks_per_round": 1,
    "max_retries": 3,
}


def limits_path() -> Path:
    return r.ROOT / "docs" / "rnd" / "LIMITS.json"


def load_limits() -> dict:
    data = r.read_json(limits_path())
    if not isinstance(data, dict):
        return dict(DEFAULT_LIMITS)
    out = dict(DEFAULT_LIMITS)
    out.update({k: data[k] for k in out if k in data})
    return out


def progress_path() -> Path:
    return doc("PROGRESS.md")


def read_state() -> dict:
    path = progress_path()
    if not path.exists():
        return {"version": 1, "active": "", "tasks": {}}
    text = path.read_text(encoding="utf-8")
    m = re.search(re.escape(BEGIN) + r"(.*?)" + re.escape(END), text, flags=re.S)
    if not m:
        return {"version": 1, "active": "", "tasks": {}}
    data = json.loads(m.group(1).strip())
    if not isinstance(data, dict):
        return {"version": 1, "active": "", "tasks": {}}
    data.setdefault("tasks", {})
    return data


def write_state(state: dict) -> None:
    path = progress_path()
    if not path.exists():
        path.write_text(
            "# 研发闭环进度\n\n修订：{date}。本文件不计入代码树指纹，可跨 Cloud Agent 重启恢复。\n\n{begin}\n{body}\n{end}\n".format(
                date=r.now()[:10],
                begin=BEGIN,
                end=END,
                body=json.dumps(state, ensure_ascii=False, indent=2),
            ),
            encoding="utf-8",
        )
        return
    text = path.read_text(encoding="utf-8")
    block = json.dumps(state, ensure_ascii=False, indent=2)
    if BEGIN in text and END in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), f"{BEGIN}\n{block}\n{END}", text, count=1, flags=re.S)
    else:
        text = text.rstrip() + f"\n\n{BEGIN}\n{block}\n{END}\n"
    r.write_text(path, text)


def task_row(task_id: str) -> dict:
    return Table(doc("TASK_LEDGER.md")).find(task_id)


def update_progress(args) -> int:
    state = read_state()
    tasks = state.setdefault("tasks", {})
    tid = args.task
    entry = tasks.setdefault(tid, {"attempt": 0})
    entry["phase"] = args.phase
    entry["branch"] = args.branch or r.branch(r.ROOT)
    entry["head"] = args.head or r.head_sha(r.ROOT)
    entry["fingerprint"] = args.fingerprint or r.fingerprint(r.ROOT)
    entry["attempt"] = int(entry.get("attempt") or 0) + (1 if args.bump_attempt else 0)
    entry["updated_at"] = r.now()
    if args.note:
        entry["note"] = args.note
    state["active"] = tid
    write_state(state)
    print(json.dumps(entry, ensure_ascii=False))
    return 0


def boot_hint() -> dict:
    state = read_state()
    limits = load_limits()
    active = state.get("active") or ""
    hint = {"action": "idle", "limits": limits, "active": active}
    if not active:
        return hint
    try:
        row = task_row(active)
    except SystemExit:
        return hint
    status = row.get("状态", "")
    entry = state.get("tasks", {}).get(active, {})
    attempt = int(entry.get("attempt") or 0)
    if attempt >= limits["max_retries"]:
        hint.update({"action": "blocked", "reason": "超过 max_retries", "task": active})
        return hint
    if status in ("进行中", "待审查"):
        hint.update({
            "action": "resume",
            "task": active,
            "status": status,
            "phase": entry.get("phase", "develop"),
            "branch": entry.get("branch"),
            "head": entry.get("head"),
            "next": "见 docs/rnd/LOOP.md 对应阶段",
        })
    return hint


def cmd_boot(_args) -> int:
    print(json.dumps(boot_hint(), ensure_ascii=False, indent=2))
    return 0


def cmd_recover(_args) -> int:
    snap = r.ROOT / "docs" / "rnd" / "REVIEW_SNAPSHOT.json"
    if not snap.is_file():
        r.die("缺少 docs/rnd/REVIEW_SNAPSHOT.json", 2)
    data = r.read_json(snap)
    if not isinstance(data, dict) or data.get("format") != "ai-media-studio-review/1":
        r.die("REVIEW_SNAPSHOT.json 不是有效审查结论", 2)
    out = r.ROOT / "tmp" / "recovered-review.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(out, data)
    print(f"recovered: {out}")
    print(f"import: scripts/rnd/record-review.sh import {out} --task {data.get('task', '')}")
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
    p.add_argument("--bump-attempt", action="store_true")
    sub.add_parser("boot").set_defaults(fn=cmd_boot)
    sub.add_parser("recover-review").set_defaults(fn=cmd_recover)
    args = parser.parse_args(argv)
    if args.cmd == "update":
        return update_progress(args)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))