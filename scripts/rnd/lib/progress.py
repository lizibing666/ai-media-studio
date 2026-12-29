"""Git-backed R&D progress (excluded from code-tree fingerprint)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import rnd_state  # noqa: E402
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
    "max_deepseek_calls_per_day": 0,
}


def limits_path() -> Path:
    return r.ROOT / "docs" / "rnd" / "LIMITS.json"


def load_limits() -> dict:
    data = r.read_json(limits_path())
    out = dict(DEFAULT_LIMITS)
    if isinstance(data, dict):
        out.update(data)
    return out


def progress_path() -> Path:
    return doc("PROGRESS.md")


def _progress_from_shared(root: Path) -> dict:
    state = rnd_state.load_state(root)
    return state.get("progress") or {"version": 1, "active": "", "tasks": {}, "round_tasks": 0}


def read_state(root: Path | None = None) -> dict:
    root = root or r.ROOT
    path = root / "docs" / "rnd" / "PROGRESS.md"
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        m = re.search(re.escape(BEGIN) + r"(.*?)" + re.escape(END), text, flags=re.S)
        if m:
            try:
                data = json.loads(m.group(1).strip())
                if isinstance(data, dict):
                    data.setdefault("tasks", {})
                    data.setdefault("round_tasks", 0)
                    return data
            except json.JSONDecodeError:
                pass
    return _progress_from_shared(root)


def write_state(state: dict, root: Path | None = None) -> None:
    root = root or r.ROOT
    path = progress_path()
    block = json.dumps(state, ensure_ascii=False, indent=2)
    if not path.exists():
        path.write_text(
            "# 研发闭环进度\n\n修订：{date}。流程见 docs/rnd/LOOP.md。\n\n{begin}\n{body}\n{end}\n".format(
                date=r.now()[:10], begin=BEGIN, end=END, body=block,
            ),
            encoding="utf-8",
        )
        return
    text = path.read_text(encoding="utf-8")
    if BEGIN in text and END in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), f"{BEGIN}\n{block}\n{END}", text, count=1, flags=re.S)
    else:
        text = text.rstrip() + f"\n\n{BEGIN}\n{block}\n{END}\n"
    r.write_text(path, text)


def _push_progress(root: Path, state: dict) -> None:
    def editor(shared, review):
        shared = dict(shared)
        shared["progress"] = state
        return shared, review

    rnd_state.mutate(root, editor)
    write_state(state, root)


def task_row(task_id: str) -> dict:
    return Table(doc("TASK_LEDGER.md")).find(task_id)


def update_progress(args) -> int:
    root = r.ROOT
    cg.require_running("写入进度", root)
    state = read_state(root)
    tasks = state.setdefault("tasks", {})
    tid = args.task
    entry = tasks.setdefault(tid, {"attempt": 0})
    entry["phase"] = args.phase
    entry["branch"] = args.branch or r.branch(root)
    entry["head"] = args.head or r.head_sha(root)
    entry["fingerprint"] = args.fingerprint or r.fingerprint(root)
    entry["attempt"] = int(entry.get("attempt") or 0) + (1 if args.bump_attempt else 0)
    entry["updated_at"] = r.now()
    if args.note:
        entry["note"] = args.note
    state["active"] = tid
    state.setdefault("round_tasks", 0)
    if args.phase == "develop" and not args.bump_attempt:
        state["round_tasks"] = int(state.get("round_tasks") or 0) + 1
    _push_progress(root, state)
    print(json.dumps(entry, ensure_ascii=False))
    return 0


def boot_hint(root: Path | None = None) -> dict:
    root = root or r.ROOT
    limits = load_limits()
    mode = cg.control_mode(root)
    hint: dict = {"action": "idle", "limits": limits, "control": mode}
    if mode != "running":
        hint["action"] = "refuse"
        hint["reason"] = f"CONTROL 为 {mode}，禁止调度与续跑"
        return hint
    target = cg.resume_target(root)
    if not target:
        return hint
    task_id, row, entry = target
    attempt = int(entry.get("attempt") or 0)
    if attempt >= int(limits.get("max_retries", 3)):
        return {
            **hint,
            "action": "blocked",
            "reason": "超过 max_retries",
            "task": task_id,
        }
    return {
        **hint,
        "action": "resume",
        "task": task_id,
        "status": row.get("状态"),
        "phase": entry.get("phase", "develop"),
        "branch": entry.get("branch"),
        "head": entry.get("head"),
        "next": "见 docs/rnd/LOOP.md 对应阶段",
    }


def cmd_boot(_args) -> int:
    root = r.ROOT
    try:
        rnd_state.pull_mirror(root)
    except SystemExit:
        pass
    hint = boot_hint(root)
    print(json.dumps(hint, ensure_ascii=False, indent=2))
    if hint.get("action") == "refuse":
        return 3
    return 0


def cmd_recover(_args) -> int:
    root = r.ROOT
    rnd_state.pull_mirror(root)
    snap = root / "docs" / "rnd" / "REVIEW_SNAPSHOT.json"
    if not snap.is_file():
        r.die("缺少 docs/rnd/REVIEW_SNAPSHOT.json", 2)
    data = r.read_json(snap)
    if not isinstance(data, dict) or data.get("format") != "ai-media-studio-review/1":
        r.die("REVIEW_SNAPSHOT.json 不是有效审查结论", 2)
    out = root / "tmp" / "recovered-review.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(out, data)
    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/record-review.sh"), "import", str(out), "--task", data.get("task", "")],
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
    p.add_argument("--bump-attempt", action="store_true")
    sub.add_parser("boot").set_defaults(fn=cmd_boot)
    sub.add_parser("recover-review").set_defaults(fn=cmd_recover)
    args = parser.parse_args(argv)
    if args.cmd == "update":
        return update_progress(args)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))