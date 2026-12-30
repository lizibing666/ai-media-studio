"""Read-only coordinator inspection.

Never writes origin/rnd-state, never resumes, never dispatches, never creates
Cloud Agents or pull requests. paused 时 progress.sh boot 与
bootstrap-from-git.sh 仍退出码 3；本脚本记录这些退出码，但不把它们当成巡检成功。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import pr_pipeline  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

FORBIDDEN = (
    "本脚本不创建 Cloud Agent",
    "本脚本不调用 set-control.sh resume",
    "本脚本不写 origin/rnd-state",
    "paused 时不得 dispatch、不得建 PR、不得合并",
    "不得把 bootstrap-from-git.sh 或 progress.sh boot 的退出码 3 当成巡检成功",
    "不得调用 Codex、DeepSeek 或真实付费 API",
)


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


def observe_script(root: Path, name: str, *args: str) -> dict:
    proc = subprocess.run(
        ["bash", str(root / "scripts" / "rnd" / name), *args],
        cwd=root,
        capture_output=True,
        text=True,
    )
    payload: dict = {
        "command": " ".join(["scripts/rnd/" + name, *args]).strip(),
        "exit": proc.returncode,
        "treated_as_inspect_success": False,
    }
    text = (proc.stdout or "").strip()
    if text.startswith("{") or text.startswith("["):
        try:
            payload["output"] = json.loads(text)
        except ValueError:
            payload["output_text"] = text[-2000:]
    else:
        payload["output_text"] = text[-2000:]
    if proc.returncode != 0 and (proc.stderr or "").strip():
        payload["stderr"] = proc.stderr.strip()[-1000:]
    return payload


def load_open_prs(root: Path, source: str | None) -> list[dict]:
    if source:
        data = r.read_json(Path(source))
        if not isinstance(data, list):
            r.die("拒绝：Open PR 夹具不是列表。", 2)
        return data
    try:
        out = subprocess.run(
            [
                "gh", "pr", "list", "--state", "open", "--limit", "100",
                "--json", "number,title,body,headRefName,url,headRefOid,statusCheckRollup",
            ],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        r.die(f"拒绝：无法查询 Open PR（{type(exc).__name__}）。", 2)
    if out.returncode != 0:
        r.die("拒绝：gh pr list 失败，巡检保持关闭。", 2)
    try:
        items = json.loads(out.stdout)
    except ValueError:
        r.die("拒绝：Open PR 列表不是 JSON。", 2)
    if not isinstance(items, list):
        r.die("拒绝：Open PR 列表无效。", 2)
    return items


def ci_for_pr(root: Path, pr: dict, *, live: bool) -> dict:
    number = pr.get("number")
    rollup = pr.get("statusCheckRollup")
    if not isinstance(rollup, list) and live and number:
        try:
            viewed = pr_pipeline.pr_view(root, int(number))
        except SystemExit as exc:
            return {
                "pr": number,
                "ok": False,
                "reason": f"ci_query_failed:{exc.code}",
                "pending": 0,
                "failed": 1,
            }
        rollup = viewed.get("statusCheckRollup") or []
        pr = {**pr, "url": viewed.get("url") or pr.get("url"), "headRefOid": viewed.get("headRefOid")}
    if not isinstance(rollup, list):
        rollup = []
    analysis = pr_pipeline.analyze_ci(rollup)
    return {
        "pr": number,
        "url": pr.get("url") or "",
        "head": pr.get("headRefOid") or pr.get("headRefName") or "",
        "ok": bool(analysis.get("ok")),
        "reason": analysis.get("reason"),
        "pending": analysis.get("pending", 0),
        "failed": analysis.get("failed", 0),
    }


def build_report(root: Path, *, open_prs_file: str | None = None) -> dict:
    try:
        state = rnd_state.load_state(root)
    except SystemExit:
        raise
    mode = cg.control_mode(root)
    boot = observe_script(root, "progress.sh", "boot")
    bootstrap = observe_script(root, "bootstrap-from-git.sh")
    live = open_prs_file is None
    prs = load_open_prs(root, open_prs_file)
    ci = [ci_for_pr(root, pr if isinstance(pr, dict) else {}, live=live) for pr in prs]
    boot_out = boot.get("output") if isinstance(boot.get("output"), dict) else {}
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
        "scheduling_gates": {
            "progress_boot": {
                "exit": boot["exit"],
                "action": boot_out.get("action"),
                "treated_as_inspect_success": False,
            },
            "bootstrap_from_git": {
                "exit": bootstrap["exit"],
                "treated_as_inspect_success": False,
            },
            "note": (
                "paused 时 progress.sh boot 与 bootstrap-from-git.sh 退出码 3 仍是 refuse，"
                "不是只读巡检成功。本脚本是独立巡检路径。"
            ),
        },
        "forbidden": list(FORBIDDEN),
        "next": (
            "paused 时生成本报告后停止本轮。不要 dispatch，不要写 rnd-state，"
            "不要创建 Cloud Agent，不要创建或合并 PR，不要 resume。"
            if mode != "running"
            else "running 时本报告只读。调度仍走 dispatch-plan.sh、agent-handoff.sh plan 与 dispatch.sh once。"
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
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report.get("control") not in ("paused", "running"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
