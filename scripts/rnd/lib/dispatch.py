"""Scheduling entry for the coordinator Cloud Agent."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import progress  # noqa: E402
import subprocess
import rndlib as r  # noqa: E402


def control_mode() -> str:
    text = (r.ROOT / "docs/rnd/CONTROL.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("mode:"):
            return line.split(":", 1)[1].strip()
    return "paused"


def dispatch(_args) -> int:
    limits = progress.load_limits()
    if limits.get("extra_budget_usd", 0) != 0:
        r.die("拒绝：extra_budget_usd 必须为 0。", 2)
    if limits.get("deepseek_real_calls"):
        r.die("拒绝：deepseek_real_calls 必须为 false。", 2)

    hint = progress.boot_hint()
    if hint.get("action") == "blocked":
        print(json.dumps(hint, ensure_ascii=False, indent=2))
        return 2
    if hint.get("action") == "resume":
        print(json.dumps(hint, ensure_ascii=False, indent=2))
        return 0

    mode = control_mode()
    if mode != "running":
        out = {"action": "refuse", "reason": f"CONTROL 为 {mode}，不选择新任务", "limits": limits}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 3

    state = progress.read_state()
    active = state.get("active") or ""
    if active and limits.get("max_concurrent", 1) < 1:
        r.die("拒绝：max_concurrent 配置无效。", 2)

    proc = subprocess.run(
        ["bash", str(r.ROOT / "scripts/rnd/next-task.sh")],
        cwd=r.ROOT,
        capture_output=True,
        text=True,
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