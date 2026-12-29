"""Create/update PR, monitor CI, and dry-run merge after gates."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review  # noqa: E402
import rndlib as r  # noqa: E402

PLAN = "pr-plan.json"


def gh_json(args: list[str], root: Path) -> object:
    try:
        out = subprocess.run(["gh", *args], cwd=root, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        r.die(f"gh 不可用：{type(exc).__name__}", 3)
    if out.returncode != 0:
        r.die(f"gh 失败：{out.stderr.strip() or out.stdout.strip()}", out.returncode or 3)
    try:
        return json.loads(out.stdout)
    except ValueError:
        r.die("gh 输出不是 JSON。", 3)


def plan_path(root: Path) -> Path:
    return r.state_dir(root) / PLAN


def cmd_prepare(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    args = parser.parse_args(argv)
    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/prepare-pr.sh"), "--task", args.task],
        cwd=root,
    )
    return proc.returncode


def load_plan(root: Path) -> dict:
    data = r.read_json(plan_path(root))
    if not isinstance(data, dict) or data.get("decision") not in ("create", "update"):
        r.die("缺少有效的 tmp/rnd-state/pr-plan.json，请先运行 pr-pipeline.sh prepare。", 2)
    return data


def cmd_create(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", default="")
    parser.add_argument("--body-file", default="")
    args = parser.parse_args(argv)
    plan = load_plan(root)
    branch = plan["branch"]
    title = args.title or f"{plan['task']}: {branch}"
    body = ""
    if args.body_file:
        body = Path(args.body_file).expanduser().read_text(encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "push", "-u", "origin", branch], check=True)
    if plan["decision"] == "update" and plan.get("pr"):
        gh_json(["pr", "edit", str(plan["pr"]), "--title", title, "--body", body or title], root)
        print(f"updated: PR #{plan['pr']} {plan.get('url', '')}")
        return 0
    out = gh_json(
        ["pr", "create", "--base", plan.get("base", "main"), "--head", branch, "--title", title, "--body", body or title],
        root,
    )
    if isinstance(out, dict):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def ci_state(root: Path, pr_number: int) -> dict:
    pr = gh_json(["pr", "view", str(pr_number), "--json", "number,url,headRefName,statusCheckRollup,mergeable,mergeStateStatus"], root)
    if not isinstance(pr, dict):
        r.die("PR 信息无效。", 3)
    checks = pr.get("statusCheckRollup") or []
    pending = [c for c in checks if isinstance(c, dict) and (c.get("status") or "").upper() in ("IN_PROGRESS", "QUEUED", "PENDING", "")]
    failed = [c for c in checks if isinstance(c, dict) and (c.get("conclusion") or "").upper() in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED")]
    return {"pr": pr_number, "url": pr.get("url"), "pending": len(pending), "failed": len(failed), "checks": checks}


def cmd_monitor(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--branch", default="")
    parser.add_argument("--pr", type=int, default=0)
    args = parser.parse_args(argv)
    pr_number = args.pr
    if not pr_number:
        branch = args.branch or r.branch(root)
        items = gh_json(["pr", "list", "--head", branch, "--state", "open", "--json", "number,url"], root)
        if not isinstance(items, list) or not items:
            r.die("没有与分支匹配的 Open PR。", 2)
        pr_number = int(items[0]["number"])
    state = ci_state(root, pr_number)
    print(json.dumps(state, ensure_ascii=False, indent=2))
    if state["failed"]:
        return 2
    if state["pending"]:
        return 3
    return 0


def cmd_merge(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--pr", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--execute", action="store_true", help="Actually run gh pr merge (owners only; blocked by repo hooks for Agents).")
    args = parser.parse_args(argv)
    dry = not args.execute
    pr_number = args.pr
    if not pr_number:
        plan = load_plan(root)
        pr_number = int(plan.get("pr") or 0)
    if not pr_number:
        branch = r.branch(root)
        items = gh_json(["pr", "list", "--head", branch, "--state", "open", "--json", "number"], root)
        if isinstance(items, list) and items:
            pr_number = int(items[0]["number"])
    if not pr_number:
        r.die("无法确定 PR 编号。", 2)

    current = r.fingerprint(root)
    problems = review.validate(r.read_json(review.record_path(root)), current)
    checks = r.read_json(r.log_dir(root) / "latest.json")
    if not isinstance(checks, dict) or checks.get("result") != "PASS" or checks.get("fingerprint") != current:
        r.die("闸门未满足：全量检查未通过或指纹不一致。", 2)
    if problems:
        r.die("闸门未满足：独立审查无效 — " + "; ".join(problems), 2)

    state = ci_state(root, pr_number)
    if state["failed"] or state["pending"]:
        r.die("CI 未全部通过。", 2)

    cmd = ["gh", "pr", "merge", str(pr_number), "--merge"]
    print("gates: checks PASS, review valid, CI green")
    if dry:
        print("dry-run: would run: " + " ".join(cmd))
        print("note: Cloud Agent Hooks 会拒绝 gh pr merge；仅项目所有者可在外部环境执行 --execute。")
        return 0
    subprocess.run(cmd, cwd=root, check=True)
    print(f"merged: PR #{pr_number}")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        r.die("usage: pr-pipeline.sh prepare|create-or-update|monitor-ci|merge-if-ready ...", 2)
    cmd_name = argv[0]
    rest = argv[1:]
    if cmd_name == "prepare":
        return cmd_prepare(rest)
    if cmd_name == "create-or-update":
        return cmd_create(rest)
    if cmd_name == "monitor-ci":
        return cmd_monitor(rest)
    if cmd_name == "merge-if-ready":
        return cmd_merge(rest)
    r.die(f"unknown command: {cmd_name}", 2)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))