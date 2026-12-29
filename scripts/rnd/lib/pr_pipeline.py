"""Create/update PR, monitor CI, and merge after gates."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import review  # noqa: E402
import rndlib as r  # noqa: E402

REQUIRED_CI = ("rnd", "backend", "frontend")
TASK_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_-])([A-Z]{2,10}-\d{2,4}|[A-Z]+-\d+)(?![A-Za-z0-9_-])")


def gh_run(root: Path, args: list[str], *, json_output: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = ["gh", *args]
    if json_output:
        pass  # caller adds --json fields to args
    try:
        return subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        r.die(f"gh 不可用：{type(exc).__name__}", 3)


def gh_json(root: Path, args: list[str]) -> object:
    out = gh_run(root, args)
    if out.returncode != 0:
        r.die(f"gh 失败：{out.stderr.strip() or out.stdout.strip()}", out.returncode or 3)
    try:
        return json.loads(out.stdout)
    except ValueError:
        r.die("gh 输出不是 JSON。", 3)


def parse_pr_url(text: str) -> tuple[int, str]:
    for line in reversed(text.splitlines()):
        line = line.strip()
        m = re.search(r"github\.com/[^/]+/[^/]+/pull/(\d+)", line)
        if m:
            num = int(m.group(1))
            url = m.group(0) if line.startswith("http") else f"https://{m.group(0)}"
            if not url.startswith("http"):
                url = "https://" + line if line.startswith("github") else line
            return num, line if line.startswith("http") else f"https://github.com/placeholder/pull/{num}"
    r.die("无法从 gh pr create 输出解析 PR URL。", 2)


def ensure_task_marker(task: str, title: str, body: str) -> tuple[str, str]:
    if task not in title:
        title = f"{task}: {title}"
    if task not in body:
        body = f"{task}\n\n{body}"
    return title, body


def run_prepare(root: Path, task: str) -> dict:
    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/prepare-pr.sh"), "--task", task],
        cwd=root,
    )
    if proc.returncode != 0:
        r.die("prepare-pr 闸门未通过。", proc.returncode or 2)
    plan = r.read_json(r.state_dir(root) / "pr-plan.json")
    if not isinstance(plan, dict):
        r.die("prepare-pr 未生成计划。", 2)
    return plan


def _exempt_only_after(root: Path, reviewed: str, head: str) -> None:
    if reviewed == head:
        return
    names = r.git_text(root, "diff", "--name-only", f"{reviewed}..{head}").splitlines()
    extra = [n for n in names if n and n not in r.STATUS_LEDGERS]
    if extra:
        r.die("闸门：审查后的提交改动了非豁免文件：" + ", ".join(extra), 2)


def gate_local(root: Path, task: str) -> str:
    run_prepare(root, task)
    current = r.fingerprint(root)
    head = r.head_sha(root)
    head_fp = r.commit_fingerprint(root, head)
    if head_fp is None:
        r.die("闸门：无法计算当前 HEAD 的提交指纹。", 2)
    rec = r.read_json(review.record_path(root))
    problems = review.validate(rec, current, task)
    if problems:
        r.die("闸门：独立审查无效 — " + "; ".join(problems), 2)
    reviewed = rec.get("head") if isinstance(rec, dict) else ""
    if not reviewed:
        r.die("闸门：审查结论缺少被审提交。", 2)
    anc = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", reviewed, head])
    if anc.returncode != 0:
        r.die("闸门：当前 HEAD 不是被审提交或其后代。", 2)
    _exempt_only_after(root, reviewed, head)
    if rec.get("fingerprint") != current or rec.get("fingerprint") != head_fp:
        r.die("闸门：功能代码指纹与审查或 commit_fingerprint(HEAD) 不一致。", 2)
    checks = r.read_json(r.log_dir(root) / "latest.json")
    if not isinstance(checks, dict) or checks.get("result") != "PASS" or checks.get("scope") != "all":
        r.die("闸门：需要最近一次 run-checks.sh --all 且 PASS。", 2)
    if checks.get("fingerprint") != current:
        r.die("闸门：检查指纹与当前代码树不一致。", 2)
    pushed = r.git_text(root, "rev-parse", f"origin/{r.branch(root)}", check=False).strip()
    if pushed != head:
        r.die("闸门：当前 HEAD 尚未推送到 origin。", 2)
    return head


def _check_name(item: dict) -> str:
    return str(item.get("name") or item.get("context") or "")


def _check_pending(item: dict) -> bool:
    status = str(item.get("status") or "").upper()
    state = str(item.get("state") or "").upper()
    concl = str(item.get("conclusion") or "").upper()
    if status in ("IN_PROGRESS", "QUEUED", "PENDING", "WAITING", "REQUESTED"):
        return True
    if state in ("PENDING", "EXPECTED"):
        return True
    if not concl and not state and status not in ("COMPLETED",):
        return True
    return False


def _check_failed(item: dict) -> bool:
    concl = str(item.get("conclusion") or "").upper()
    state = str(item.get("state") or "").upper()
    if concl in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"):
        return True
    if state in ("FAILURE", "ERROR"):
        return True
    return False


def _check_ok_optional(item: dict) -> bool:
    concl = str(item.get("conclusion") or "").upper()
    state = str(item.get("state") or "").upper()
    return concl in ("SUCCESS", "SKIPPED", "NEUTRAL") or state in ("SUCCESS",)


def analyze_ci(checks: list) -> dict:
    if not checks:
        return {"ok": False, "reason": "empty_check_list", "pending": 0, "failed": 0}
    by_name: dict[str, list] = {}
    for item in checks:
        if not isinstance(item, dict):
            continue
        name = _check_name(item)
        if name:
            by_name.setdefault(name, []).append(item)
        if _check_failed(item):
            return {"ok": False, "reason": f"failed:{name or 'unknown'}", "pending": 0, "failed": 1}
        if _check_pending(item):
            return {"ok": False, "reason": f"pending:{name or 'unknown'}", "pending": 1, "failed": 0}
        if name not in REQUIRED_CI and not _check_ok_optional(item):
            return {"ok": False, "reason": f"incomplete:{name or 'unknown'}", "pending": 0, "failed": 1}
    for name in REQUIRED_CI:
        items = by_name.get(name, [])
        if not items:
            return {"ok": False, "reason": f"missing:{name}", "pending": 0, "failed": 1}
        for c in items:
            concl = str(c.get("conclusion") or "").upper()
            state = str(c.get("state") or "").upper()
            if concl != "SUCCESS" and state != "SUCCESS":
                return {"ok": False, "reason": f"{name}:{concl or state or c.get('status')}", "pending": 0, "failed": 1}
    return {"ok": True, "reason": "ok", "pending": 0, "failed": 0, "checks": checks}


def pr_view(root: Path, number: int) -> dict:
    data = gh_json(root, [
        "pr", "view", str(number),
        "--json", "number,url,headRefName,headRefOid,baseRefName,statusCheckRollup",
    ])
    if not isinstance(data, dict):
        r.die("PR 数据无效。", 3)
    return data


def cmd_create_or_update(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--title", default="")
    parser.add_argument("--body-file", default="")
    args = parser.parse_args(argv)

    cg.require_running("创建或更新 PR", root)
    gate_local(root, args.task)
    plan = r.read_json(r.state_dir(root) / "pr-plan.json")
    if not isinstance(plan, dict):
        r.die("prepare-pr 未生成计划。", 2)
    branch = plan["branch"]
    title = args.title or f"{args.task} 研发改动"
    body = ""
    if args.body_file:
        body = Path(args.body_file).expanduser().read_text(encoding="utf-8")
    else:
        body = title
    title, body = ensure_task_marker(args.task, title, body)

    subprocess.run(["git", "-C", str(root), "push", "-u", "origin", branch], check=True)

    pr_number = plan.get("pr")
    if plan.get("decision") == "update" and pr_number:
        if args.title or args.body_file:
            edit_args = ["pr", "edit", str(pr_number)]
            if args.title:
                edit_args += ["--title", title]
            if args.body_file:
                edit_args += ["--body", body]
            out = gh_run(root, edit_args)
            if out.returncode != 0:
                r.die(out.stderr or out.stdout, out.returncode)
        print(f"pr_number: {pr_number}")
        print(f"url: {plan.get('url', '')}")
        print(f"expected_head: {r.head_sha(root)}")
        return 0

    out = gh_run(root, ["pr", "create", "--base", "main", "--head", branch, "--title", title, "--body", body])
    if out.returncode != 0:
        r.die(out.stderr or out.stdout, out.returncode)
    num, url = parse_pr_url((out.stdout or "") + "\n" + (out.stderr or ""))
    print(f"pr_number: {num}")
    print(f"url: {url}")
    print(f"expected_head: {r.head_sha(root)}")
    return 0


def cmd_monitor(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--branch", default="")
    parser.add_argument("--pr", type=int, default=0)
    args = parser.parse_args(argv)
    pr_number = args.pr
    if not pr_number:
        branch = args.branch or r.branch(root)
        listing = gh_json(root, ["pr", "list", "--head", branch, "--state", "open", "--json", "number,url"])
        if not isinstance(listing, list) or not listing:
            r.die("没有 Open PR。", 2)
        pr_number = int(listing[0]["number"])
    pr = pr_view(root, pr_number)
    analysis = analyze_ci(pr.get("statusCheckRollup") or [])
    payload = {"pr": pr_number, "url": pr.get("url"), **analysis}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not analysis.get("ok"):
        return 2 if analysis.get("failed") else 3
    return 0


def cmd_merge(argv: list[str]) -> int:
    root = r.ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--pr", type=int, default=0)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    cg.require_running("合并", root)

    head = gate_local(root, args.task)
    branch = r.branch(root)
    pr_number = args.pr
    if not pr_number:
        listing = gh_json(root, ["pr", "list", "--head", branch, "--state", "open", "--json", "number"])
        if not isinstance(listing, list) or not listing:
            r.die("没有 Open PR。", 2)
        pr_number = int(listing[0]["number"])

    pr = pr_view(root, pr_number)
    if pr.get("headRefName") != branch:
        r.die(f"PR head 分支 {pr.get('headRefName')} != 当前 {branch}", 2)
    if pr.get("headRefOid") != head:
        r.die(f"PR head OID != 本地 HEAD {head}", 2)
    if pr.get("baseRefName") != "main":
        r.die("PR base 必须是 main。", 2)

    analysis = analyze_ci(pr.get("statusCheckRollup") or [])
    if not analysis.get("ok"):
        r.die(f"CI 未满足：{analysis.get('reason')}", 2)

    cmd = ["gh", "pr", "merge", str(pr_number), "--merge", "--match-head-commit", head]
    print(f"pr_number: {pr_number}")
    print(f"expected_head: {head}")
    print(f"expected_head_sha: {head}")
    print("gates: prepare-pr, review, checks, CI rnd/backend/frontend SUCCESS")
    if not args.execute:
        print("dry-run: " + " ".join(cmd))
        print("note: Agent Shell Hook 仍拦截直接 gh pr merge；平台 PR 工具或所有者环境可用 --execute。")
        return 0
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
    if proc.returncode != 0:
        r.die(proc.stderr or proc.stdout, proc.returncode)
    print(f"merged: PR #{pr_number}")
    return 0


def cmd_prepare(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    args = parser.parse_args(argv)
    run_prepare(r.ROOT, args.task)
    print("prepare: ok")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        r.die("usage: pr-pipeline.sh prepare|create-or-update|monitor-ci|merge-if-ready ...", 2)
    name = argv[0]
    rest = argv[1:]
    if name == "prepare":
        return cmd_prepare(rest)
    if name == "create-or-update":
        return cmd_create_or_update(rest)
    if name == "monitor-ci":
        return cmd_monitor(rest)
    if name == "merge-if-ready":
        return cmd_merge(rest)
    r.die(f"unknown: {name}", 2)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))