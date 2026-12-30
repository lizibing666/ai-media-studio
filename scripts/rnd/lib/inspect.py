"""Read-only coordinator inspection.

Never writes origin/rnd-state, never resumes, never dispatches, never creates
Cloud Agents or pull requests. Does not execute progress.sh boot or
bootstrap-from-git.sh. Reports the current control mode and the expected refuse
rules of scheduling entries. State or PR/CI read failures exit non-zero and do
not print a success report.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr_pipeline  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

FORBIDDEN = (
    "本脚本不创建 Cloud Agent",
    "本脚本不调用 set-control.sh resume",
    "本脚本不写 origin/rnd-state",
    "本脚本不执行 progress.sh boot 或 bootstrap-from-git.sh",
    "paused 时不得 dispatch、不得建 PR、不得合并",
    "不得把 bootstrap-from-git.sh 或 progress.sh boot 的退出码 3 当成巡检成功",
    "不得调用 Codex、DeepSeek 或真实付费 API",
)

READONLY_GH = frozenset({
    ("pr", "list"),
    ("pr", "view"),
})


def leftover_tasks(state: dict) -> list[dict]:
    leftover: list[dict] = []
    tasks = state.get("tasks") if isinstance(state.get("tasks"), dict) else {}
    for task_id, item in tasks.items():
        if not task_id or not isinstance(item, dict):
            continue
        status = str(item.get("status") or "")
        if status == "已完成":
            continue
        leftover.append({
            "id": task_id,
            "title": item.get("title") or "",
            "status": status,
            "auth": item.get("auth") or "",
            "priority": item.get("priority") or "",
        })
    return leftover


def control_mode_of(state: dict) -> str:
    mode = (state.get("control") or {}).get("mode")
    return mode if mode in ("running", "paused") else "invalid"


def expected_scheduling_gates(mode: str) -> dict:
    paused = mode == "paused"
    refuse_exit = 3 if paused else 0
    refuse_action = "refuse" if paused else "allow"
    return {
        "executed": False,
        "progress_boot": {
            "command": "scripts/rnd/progress.sh boot",
            "executed": False,
            "expected_exit": refuse_exit,
            "expected_action": refuse_action,
            "treated_as_inspect_success": False,
        },
        "bootstrap_from_git": {
            "command": "scripts/rnd/bootstrap-from-git.sh",
            "executed": False,
            "expected_exit": refuse_exit,
            "treated_as_inspect_success": False,
        },
        "dispatch_once": {
            "command": "scripts/rnd/dispatch.sh once",
            "executed": False,
            "expected_exit": refuse_exit,
            "expected_action": refuse_action,
        },
        "dispatch_plan": {
            "command": "scripts/rnd/dispatch-plan.sh",
            "executed": False,
            "expected_exit": refuse_exit,
            "expected_action": refuse_action,
        },
        "note": (
            "巡检不执行 progress.sh boot 或 bootstrap-from-git.sh。"
            "paused 时这两项以及 dispatch 入口的预期退出码为 3，boot / dispatch-plan 的 action 为 refuse。"
            "这是根据共享开关给出的预期拒绝规则，不是只读巡检成功。"
            if paused
            else "巡检不执行调度入口。running 时原有 bootstrap / boot / dispatch 行为保持不变，本报告只读。"
        ),
    }


def assert_readonly_gh(args: list[str]) -> None:
    if len(args) < 2 or (args[0], args[1]) not in READONLY_GH:
        r.die("拒绝：巡检只允许 gh pr list 与 gh pr view。", 2)


def gh_json_readonly(root: Path, args: list[str]) -> object:
    assert_readonly_gh(args)
    try:
        out = subprocess.run(
            ["gh", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        r.die(f"拒绝：无法查询 GitHub（{type(exc).__name__}）。", 2)
    if out.returncode != 0:
        r.die("拒绝：GitHub 只读查询失败，巡检保持关闭。", 2)
    try:
        return json.loads(out.stdout)
    except ValueError:
        r.die("拒绝：GitHub 只读查询不是 JSON。", 2)


def load_open_prs(root: Path, source: str | None) -> list[dict]:
    if source:
        path = Path(source)
        if not path.is_file():
            r.die("拒绝：Open PR 夹具不可读。", 2)
        data = r.read_json(path)
        if not isinstance(data, list):
            r.die("拒绝：Open PR 夹具不是列表。", 2)
        return data
    items = gh_json_readonly(root, [
        "pr", "list", "--state", "open", "--limit", "100",
        "--json", "number,title,body,headRefName,url,headRefOid,statusCheckRollup",
    ])
    if not isinstance(items, list):
        r.die("拒绝：Open PR 列表无效。", 2)
    return items


def ci_for_pr(root: Path, pr: dict, *, live: bool) -> dict:
    if not isinstance(pr, dict) or not pr.get("number"):
        r.die("拒绝：Open PR 条目无效。", 2)
    number = pr.get("number")
    rollup = pr.get("statusCheckRollup")
    viewed = pr
    if not isinstance(rollup, list):
        if not live:
            r.die("拒绝：Open PR 夹具缺少 CI 状态。", 2)
        data = gh_json_readonly(root, [
            "pr", "view", str(int(number)),
            "--json", "number,url,headRefName,headRefOid,statusCheckRollup",
        ])
        if not isinstance(data, dict):
            r.die("拒绝：无法读取 PR CI 状态。", 2)
        viewed = {**pr, **data}
        rollup = viewed.get("statusCheckRollup")
    if not isinstance(rollup, list):
        r.die("拒绝：无法读取 PR CI 状态。", 2)
    analysis = pr_pipeline.analyze_ci(rollup)
    return {
        "pr": number,
        "url": viewed.get("url") or pr.get("url") or "",
        "head": viewed.get("headRefOid") or pr.get("headRefOid") or pr.get("headRefName") or "",
        "ok": bool(analysis.get("ok")),
        "reason": analysis.get("reason"),
        "pending": analysis.get("pending", 0),
        "failed": analysis.get("failed", 0),
    }


def load_shared_state(root: Path) -> dict:
    try:
        state = rnd_state.load_state(root)
    except SystemExit:
        raise
    except Exception as exc:
        r.die(f"拒绝：共享状态不可读（{type(exc).__name__}）。", 2)
    if not isinstance(state, dict):
        r.die("拒绝：共享状态无效。", 2)
    if not isinstance(state.get("control"), dict):
        r.die("拒绝：控制开关不可读。", 2)
    return state


def build_report(root: Path, *, open_prs_file: str | None = None) -> dict:
    state = load_shared_state(root)
    mode = control_mode_of(state)
    if mode not in ("paused", "running"):
        r.die("拒绝：控制开关无效。", 2)
    live = open_prs_file is None
    prs = load_open_prs(root, open_prs_file)
    ci = [ci_for_pr(root, pr if isinstance(pr, dict) else {}, live=live) for pr in prs]
    return {
        "action": "inspect",
        "control": mode,
        "readonly": True,
        "writes_shared_state": False,
        "dispatches": False,
        "creates_cloud_agents": False,
        "creates_prs": False,
        "merges_prs": False,
        "resumes": False,
        "executes_boot": False,
        "executes_bootstrap": False,
        "time": r.now(),
        "active": state.get("active"),
        "tasks_started_today": state.get("tasks_started_today"),
        "day": state.get("day"),
        "review": state.get("review"),
        "leftover_tasks": leftover_tasks(state),
        "open_prs": [
            {
                "number": pr.get("number"),
                "title": pr.get("title") or "",
                "headRefName": pr.get("headRefName") or "",
                "url": pr.get("url") or "",
            }
            for pr in prs if isinstance(pr, dict)
        ],
        "ci": ci,
        "scheduling_gates": expected_scheduling_gates(mode),
        "forbidden": list(FORBIDDEN),
        "next": (
            "paused 时生成本报告后停止本轮。不要 dispatch，不要写 rnd-state，"
            "不要创建 Cloud Agent，不要创建或合并 PR，不要 resume。"
            if mode != "running"
            else "running 时本报告只读。调度仍走 bootstrap-from-git.sh、progress.sh boot、dispatch-plan.sh、agent-handoff.sh plan 与 dispatch.sh once。"
        ),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/inspect.sh")
    parser.add_argument("--open-prs", default="", help="JSON file of open PRs; default queries gh")
    args = parser.parse_args(argv)
    root = r.ROOT
    try:
        report = build_report(root, open_prs_file=args.open_prs or None)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code or 2
    if report.get("action") != "inspect" or report.get("readonly") is not True:
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
