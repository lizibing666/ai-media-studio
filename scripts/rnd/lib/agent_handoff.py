"""Coordinator handoff. Registers spawned agents and collected results.

Never creates Cloud Agents. Never calls the Cursor platform agent-creation API. Never resumes.
paused: plan/next refuse with exit 3; writes are rejected.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import dispatch_plan  # noqa: E402
import progress  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

ROLES = ("developer", "independent-reviewer", "coordinator")
DEV_DONE = frozenset({"develop_complete", "checks_passed", "ready_for_review"})
DEV_REMEDIATE_DONE = frozenset({"remediation_complete"})
DEV_FAIL = frozenset({"checks_failed", "error"})
REVIEW_FAIL = frozenset({"changes_requested", "rejected"})
REVIEW_PASS = frozenset({"approved"})
SELF_REVIEW_CONCLUSIONS = frozenset({
    "approved",
    "independent_review_passed",
    "review_passed",
    "review_approved",
})
COORD_PR = frozenset({"pr_opened", "pr_updated"})
COORD_CI_OK = frozenset({"ci_success"})
COORD_CI_FAIL = frozenset({"ci_failed", "ci_failure"})
COORD_MERGED = frozenset({"merged"})

FORBIDDEN = dispatch_plan.FORBIDDEN


def _limits_or_die() -> dict:
    return dispatch_plan._limits_or_die()


def _agents(active: dict | None) -> dict:
    if not isinstance(active, dict):
        return {}
    agents = active.get("agents")
    return dict(agents) if isinstance(agents, dict) else {}


def _last_result(active: dict | None) -> dict | None:
    if not isinstance(active, dict):
        return None
    last = active.get("last_result")
    return dict(last) if isinstance(last, dict) else None


def _checkout(active: dict | None) -> str:
    if not isinstance(active, dict):
        return ""
    branch = str(active.get("branch") or "")
    if branch:
        return f"git fetch origin {branch} && git switch {branch}"
    return "git fetch origin main && git switch -c feat/<名称> origin/main"


def _pr_commands(task: str, pr: object = None) -> list[str]:
    monitor = (
        f"scripts/rnd/pr-pipeline.sh monitor-ci --pr {pr}"
        if pr not in (None, "", 0, "0")
        else "scripts/rnd/pr-pipeline.sh monitor-ci --pr <n>"
    )
    return [
        f"scripts/rnd/pr-pipeline.sh create-or-update --task {task}",
        monitor,
        f"scripts/rnd/pr-pipeline.sh merge-if-ready --task {task}",
        "merge-if-ready 默认 dry-run，输出 expected_head_sha；平台合并必须绑定该 SHA",
        "paused 时 create-or-update 与 merge-if-ready 拒绝，不得合并",
    ]


def _ledger_commands(task: str) -> list[str]:
    return [
        f"scripts/rnd/ledger.sh task-status {task} 已完成",
        "scripts/rnd/dispatch.sh once",
        "scripts/rnd/dispatch-plan.sh",
        "scripts/rnd/agent-handoff.sh plan",
    ]


def _base_payload(mode: str, limits: dict, state: dict) -> dict:
    return {
        "creates_cloud_agents": False,
        "resumes": False,
        "writes_shared_state": False,
        "control": mode,
        "limits": limits,
        "active": state.get("active"),
        "review": state.get("review"),
        "forbidden": list(FORBIDDEN),
    }


def _refuse_paused(mode: str, limits: dict, state: dict) -> tuple[dict, int]:
    payload = _base_payload(mode, limits, state)
    payload.update({
        "action": "refuse",
        "reason": f"CONTROL 为 {mode}，禁止衔接推进",
        "spawn": dispatch_plan.spawn_contract(role="none", reason="paused 时不派发 Cloud Agent"),
        "collect": None,
        "sync": None,
        "next": "停止本轮。不要 dispatch，不要创建 Cloud Agent，不要 resume，不要写 rnd-state。",
    })
    return payload, 3


def _require_active(state: dict, task: str) -> dict:
    active = state.get("active")
    if not isinstance(active, dict) or not active.get("task"):
        r.die("拒绝：没有活动任务。先 dispatch.sh once。", 2)
    if task and str(active.get("task")) != task:
        r.die(f"拒绝：当前活动任务是 {active.get('task')}。", 2)
    return dict(active)


def _self_review_claimed(result: dict) -> bool:
    if result.get("independent_review_passed") is True:
        return True
    if result.get("review_passed") is True:
        return True
    conclusion = str(result.get("conclusion") or "").strip()
    if conclusion in SELF_REVIEW_CONCLUSIONS:
        return True
    review = result.get("review")
    if isinstance(review, dict) and str(review.get("conclusion") or "") in SELF_REVIEW_CONCLUSIONS:
        return True
    return False


def _load_result(path: Path) -> dict:
    if not path.is_file():
        r.die(f"拒绝：结果文件不存在：{path}", 2)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        r.die("拒绝：结果文件不是有效 JSON。", 2)
    if not isinstance(data, dict):
        r.die("拒绝：结果文件必须是对象。", 2)
    return data


def decide_next(state: dict, limits: dict) -> dict:
    """Read-only next step from shared state and last collected result."""
    active = state.get("active") if isinstance(state.get("active"), dict) else None
    agents = _agents(active)
    last = _last_result(active)
    task = str((active or {}).get("task") or "")
    checkout = _checkout(active)
    developer_ids = dispatch_plan.known_developer_ids(active)
    developer_id = developer_ids[0] if developer_ids else str(agents.get("developer") or "")
    max_retries = limits.get("max_retries", 3)

    if active and progress.retries_exhausted(active.get("attempt"), max_retries):
        return {
            "action": "blocked",
            "reason": "超过 max_retries",
            "spawn": dispatch_plan.spawn_contract(role="none", reason="超过 max_retries"),
            "collect": None,
            "sync": None,
            "next": "停止本轮。",
        }
    if active and str(active.get("phase") or "") == "blocked":
        return {
            "action": "blocked",
            "reason": "活动任务 phase 为 blocked",
            "spawn": dispatch_plan.spawn_contract(role="none", reason="phase blocked"),
            "collect": None,
            "sync": None,
            "next": "停止本轮。",
        }

    spawned_role = str((active or {}).get("spawned_role") or "")
    spawned_id = str((active or {}).get("spawned_agent_id") or "")
    collected_id = str((last or {}).get("agent_id") or "")
    collected_role = str((last or {}).get("role") or "")
    lease_lost = bool(active and active.get("recoverable") and progress.lease_expired(active))
    awaiting_collect = bool(
        spawned_role
        and spawned_id
        and not lease_lost
        and (not last or collected_id != spawned_id or collected_role != spawned_role)
    )
    if awaiting_collect:
        return {
            "action": "collect",
            "reason": "已登记 spawn，等待回收结构化结果",
            "spawn": dispatch_plan.spawn_contract(role="none", reason="先回收当前 Agent 结果"),
            "collect": {
                "role": spawned_role,
                "agent_id": spawned_id,
                "command": (
                    "scripts/rnd/agent-handoff.sh collect --role "
                    f"{spawned_role} --agent-id {spawned_id} --result-file <json>"
                ),
            },
            "sync": None,
            "next": "等待当前角色 Agent 结束后 collect。本脚本不创建 Cloud Agent。",
        }

    if last:
        role = str(last.get("role") or "")
        conclusion = str(last.get("conclusion") or "")
        if role == "developer" and conclusion in SELF_REVIEW_CONCLUSIONS:
            return {
                "action": "refuse",
                "reason": "开发者结果不得自行宣布独立审查通过",
                "spawn": dispatch_plan.spawn_contract(role="none", reason="开发者不得自审"),
                "collect": None,
                "sync": None,
                "next": "拒绝。另开独立审查 Agent。",
            }
        if role == "developer" and (conclusion in DEV_DONE or conclusion in DEV_REMEDIATE_DONE):
            spawn = dispatch_plan.spawn_contract(
                role="independent-reviewer",
                reason=(
                    "整改完成，另开独立审查 Agent 复审。开发者不得宣布通过。"
                    if conclusion in DEV_REMEDIATE_DONE
                    else "开发完成，另开独立审查 Agent。开发者不得审查自己。"
                ),
                checkout=checkout,
                task=task,
                developer_id=developer_id,
                developer_ids=developer_ids,
            )
            return {
                "action": "spawn",
                "kind": "rereview" if conclusion in DEV_REMEDIATE_DONE else "review",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": None,
                "next": "总控按 spawn 合同在平台侧创建独立审查 Cloud Agent，再 record-spawn。本脚本不创建 Agent。",
            }
        if role == "developer" and conclusion in DEV_FAIL:
            spawn = dispatch_plan.spawn_contract(
                role="developer",
                reason="开发或检查失败，派开发 Agent 整改后续跑。",
                checkout=checkout,
                task=task,
                developer_id=developer_id,
            )
            return {
                "action": "spawn",
                "kind": "retry",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": None,
                "next": "失败进入 retry。超过 max_retries 则 blocked。",
            }
        if role == "independent-reviewer" and conclusion in REVIEW_FAIL:
            spawn = dispatch_plan.spawn_contract(
                role="developer",
                reason="审查未通过，派开发 Agent 按审查意见整改。不得自行宣布复审通过。",
                checkout=checkout,
                task=task,
                developer_id=developer_id,
            )
            return {
                "action": "spawn",
                "kind": "remediate",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": None,
                "next": "开发整改、提交、重跑检查并重新打包后，再独立复审。",
            }
        if role == "independent-reviewer" and conclusion in REVIEW_PASS:
            spawn = dispatch_plan.spawn_contract(
                role="coordinator",
                reason="审查通过，进入 PR/CI/merge-if-ready。",
                checkout=checkout,
                task=task,
                developer_id=developer_id,
                developer_ids=developer_ids,
            )
            return {
                "action": "sync",
                "kind": "pr",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": {"commands": _pr_commands(task, last.get("pr"))},
                "next": "执行 create-or-update、monitor-ci、merge-if-ready dry-run。paused 时拒绝。",
            }
        if role == "coordinator" and conclusion in COORD_PR:
            return {
                "action": "sync",
                "kind": "ci",
                "reason": "PR 已创建或更新，监控 CI。",
                "spawn": dispatch_plan.spawn_contract(
                    role="coordinator",
                    reason="监控 CI。",
                    checkout=checkout,
                    task=task,
                    developer_id=developer_id,
                ),
                "collect": None,
                "sync": {"commands": _pr_commands(task, last.get("pr"))[1:]},
                "next": "monitor-ci 完成后 merge-if-ready dry-run。",
            }
        if role == "coordinator" and conclusion in COORD_CI_OK:
            return {
                "action": "sync",
                "kind": "merge",
                "reason": "CI 通过，merge-if-ready 默认 dry-run。",
                "spawn": dispatch_plan.spawn_contract(
                    role="coordinator",
                    reason="merge-if-ready dry-run，绑定 expected_head_sha。",
                    checkout=checkout,
                    task=task,
                    developer_id=developer_id,
                ),
                "collect": None,
                "sync": {"commands": _pr_commands(task, last.get("pr"))[2:]},
                "next": "仅 running 且闸门通过后，平台合并必须绑定 expected_head_sha。",
            }
        if role == "coordinator" and conclusion in COORD_CI_FAIL:
            spawn = dispatch_plan.spawn_contract(
                role="developer",
                reason="CI 失败，派开发 Agent 修复。",
                checkout=checkout,
                task=task,
                developer_id=developer_id,
            )
            return {
                "action": "spawn",
                "kind": "retry",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": None,
                "next": "修复后重跑检查并重新送审。",
            }
        if role == "coordinator" and conclusion in COORD_MERGED:
            return {
                "action": "sync",
                "kind": "ledger",
                "reason": "合并完成，台账结清并提示下一次 dispatch。",
                "spawn": dispatch_plan.spawn_contract(role="none", reason="本任务已合并"),
                "collect": None,
                "sync": {"commands": _ledger_commands(task)},
                "next": "台账标为已完成，再 dispatch.sh once。达到日上限则 deferred 到次日。",
            }
        if conclusion == "error" or last.get("error"):
            spawn = dispatch_plan.spawn_contract(
                role="developer" if role != "independent-reviewer" else "independent-reviewer",
                reason="回收到失败结果，按角色重试或整改。",
                checkout=checkout,
                task=task,
                developer_id=developer_id,
            )
            return {
                "action": "spawn",
                "kind": "retry",
                "reason": spawn["reason"],
                "spawn": spawn,
                "collect": None,
                "sync": None,
                "next": "失败进入 retry。超过 max_retries 则 blocked。",
            }

    plan, _code = dispatch_plan.build_plan()
    spawn = plan.get("spawn") if isinstance(plan.get("spawn"), dict) else dispatch_plan.spawn_contract(
        role="none", reason="无 spawn"
    )
    action = "spawn" if spawn.get("role") not in (None, "", "none") else str(plan.get("action") or "none")
    if plan.get("action") in ("deferred", "wait", "blocked", "refuse", "none"):
        action = str(plan.get("action"))
    return {
        "action": action,
        "kind": plan.get("kind"),
        "reason": plan.get("reason") or plan.get("next"),
        "spawn": spawn,
        "collect": None,
        "sync": {"commands": plan.get("steps")} if plan.get("kind") == "resume" and plan.get("phase") == "pr" else None,
        "next": plan.get("next"),
        "dispatch_plan_action": plan.get("action"),
        "task": plan.get("task") or task,
        "checkout": plan.get("checkout") or checkout,
    }


def cmd_plan(_args) -> int:
    root = r.ROOT
    limits = _limits_or_die()
    mode = cg.control_mode(root)
    state = rnd_state.load_state(root)
    if mode != "running":
        payload, code = _refuse_paused(mode, limits, state)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return code
    plan, plan_code = dispatch_plan.build_plan(root)
    decided = decide_next(state, limits)
    payload = _base_payload(mode, limits, state)
    payload.update({
        "action": decided.get("action"),
        "kind": decided.get("kind"),
        "reason": decided.get("reason"),
        "spawn": decided.get("spawn"),
        "collect": decided.get("collect"),
        "sync": decided.get("sync"),
        "next": decided.get("next"),
        "dispatch_plan": {
            "action": plan.get("action"),
            "kind": plan.get("kind"),
            "task": plan.get("task"),
            "spawn_role": (plan.get("spawn") or {}).get("role"),
        },
        "task": decided.get("task") or plan.get("task") or ((state.get("active") or {}) or {}).get("task"),
        "checkout": decided.get("checkout") or plan.get("checkout") or _checkout(
            state.get("active") if isinstance(state.get("active"), dict) else None
        ),
    })
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if decided.get("action") == "blocked" or plan.get("action") == "blocked":
        return 2
    if plan_code not in (0, 3) and decided.get("action") not in ("spawn", "collect", "sync"):
        return plan_code
    return 0


def cmd_next(_args) -> int:
    root = r.ROOT
    limits = _limits_or_die()
    mode = cg.control_mode(root)
    state = rnd_state.load_state(root)
    if mode != "running":
        payload, code = _refuse_paused(mode, limits, state)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return code
    decided = decide_next(state, limits)
    payload = _base_payload(mode, limits, state)
    payload.update(decided)
    payload["task"] = decided.get("task") or ((state.get("active") or {}) or {}).get("task")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if decided.get("action") == "blocked":
        return 2
    if decided.get("action") == "refuse":
        return 2
    return 0


def cmd_record_spawn(args) -> int:
    root = r.ROOT
    cg.require_running("登记 spawn", root)
    _limits_or_die()
    progress.agent_id(required=True)
    role = args.role
    agent_id = str(args.agent_id or "").strip()
    task = str(args.task or "").strip()
    if role not in ROLES:
        r.die("拒绝：role 必须是 developer、independent-reviewer 或 coordinator。", 2)
    if not agent_id:
        r.die("拒绝：缺少 --agent-id。", 2)
    if not task:
        r.die("拒绝：缺少 --task。", 2)

    def editor(state, review):
        state = dict(state)
        active = _require_active(state, task)
        agents = _agents(active)
        developer_ids = dispatch_plan.known_developer_ids(active)
        if role == "independent-reviewer" and agent_id in developer_ids:
            r.die("拒绝：审查者 ID 不得等于开发者 ID。", 2)
        if role == "developer" and agents.get("independent-reviewer") == agent_id:
            r.die("拒绝：开发者 ID 不得等于已登记的审查者 ID。", 2)
        agents[role] = agent_id
        active["agents"] = agents
        active["spawned_role"] = role
        active["spawned_agent_id"] = agent_id
        active["owner"] = agent_id
        active["lease_until"] = progress.lease_until()
        active["updated_at"] = r.now()
        if role == "independent-reviewer":
            active["phase"] = "review"
        elif role == "coordinator":
            active["phase"] = "pr"
        elif not active.get("phase"):
            active["phase"] = "develop"
        state["active"] = active
        return state, review

    state = rnd_state.mutate(root, editor)
    print(json.dumps({
        "action": "recorded",
        "creates_cloud_agents": False,
        "role": role,
        "agent_id": agent_id,
        "task": task,
        "active": state.get("active"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_collect(args) -> int:
    root = r.ROOT
    cg.require_running("回收结果", root)
    limits = _limits_or_die()
    progress.agent_id(required=True)
    role = args.role
    agent_id = str(args.agent_id or "").strip()
    result = _load_result(Path(args.result_file))
    if role not in ROLES:
        r.die("拒绝：role 必须是 developer、independent-reviewer 或 coordinator。", 2)
    if str(result.get("role") or role) != role:
        r.die("拒绝：结果文件 role 与 --role 不一致。", 2)
    if str(result.get("agent_id") or agent_id) != agent_id:
        r.die("拒绝：结果文件 agent_id 与 --agent-id 不一致。", 2)
    if role == "developer" and _self_review_claimed(result):
        r.die("拒绝：开发者结果不得自行宣布独立审查通过。", 2)

    conclusion = str(result.get("conclusion") or "").strip()
    if not conclusion:
        r.die("拒绝：结果缺少 conclusion。", 2)
    if role == "independent-reviewer" and conclusion == "approved":
        head = str(result.get("head") or "").strip()
        fingerprint = str(result.get("fingerprint") or "").strip()
        review_file = str(result.get("review_file") or result.get("conclusion_file") or "").strip()
        if not head:
            r.die("拒绝：审查 approved 必须提供 head。", 2)
        if not fingerprint and not review_file:
            r.die("拒绝：审查 approved 必须提供 fingerprint 或结论文件路径。", 2)

    def editor(state, review):
        state = dict(state)
        task = str(result.get("task") or "")
        active = _require_active(state, task)
        spawned_role = str(active.get("spawned_role") or "")
        spawned_id = str(active.get("spawned_agent_id") or "")
        if not spawned_role or not spawned_id:
            r.die("拒绝：collect 要求先 record-spawn。", 2)
        if spawned_role != role or spawned_id != agent_id:
            r.die("拒绝：collect 的 role 与 agent_id 必须与当前登记一致。", 2)
        agents = _agents(active)
        recorded = str(agents.get(role) or "")
        if recorded and recorded != agent_id:
            r.die("拒绝：回收的 agent_id 与已登记 spawn 不一致。", 2)
        if role == "independent-reviewer" and agent_id in dispatch_plan.known_developer_ids(active):
            r.die("拒绝：审查者 ID 不得等于开发者 ID。", 2)
        collected = {
            "role": role,
            "agent_id": agent_id,
            "task": str(active.get("task") or task),
            "head": result.get("head") or "",
            "branch": result.get("branch") or active.get("branch") or "",
            "pr": result.get("pr"),
            "conclusion": conclusion,
            "ci": result.get("ci"),
            "error": result.get("error"),
            "fingerprint": result.get("fingerprint") or "",
            "review_file": result.get("review_file") or result.get("conclusion_file") or "",
            "collected_at": r.now(),
        }
        active["last_result"] = collected
        if collected["head"]:
            active["head"] = collected["head"]
        if collected["branch"]:
            active["branch"] = collected["branch"]
        active["updated_at"] = r.now()
        failed = conclusion in DEV_FAIL or conclusion in COORD_CI_FAIL or conclusion == "error" or bool(result.get("error"))
        if failed:
            active["attempt"] = int(active.get("attempt") or 0) + 1
            if progress.retries_exhausted(active.get("attempt"), limits.get("max_retries", 3)):
                active["phase"] = "blocked"
        elif role == "developer" and conclusion in DEV_DONE | DEV_REMEDIATE_DONE:
            active["phase"] = "review"
        elif role == "independent-reviewer" and conclusion in REVIEW_FAIL:
            active["phase"] = "develop"
        elif role == "independent-reviewer" and conclusion in REVIEW_PASS:
            active["phase"] = "pr"
        elif role == "coordinator" and conclusion in COORD_MERGED:
            active["phase"] = "pr"
        state["active"] = active
        return state, review

    state = rnd_state.mutate(root, editor)
    print(json.dumps({
        "action": "collected",
        "creates_cloud_agents": False,
        "result": (state.get("active") or {}).get("last_result"),
        "active": state.get("active"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_heartbeat(_args) -> int:
    root = r.ROOT
    cg.require_running("续租", root)
    _limits_or_die()
    me = progress.agent_id(required=True)

    def editor(state, review):
        state = dict(state)
        active = _require_active(state, "")
        owner = str(active.get("owner") or "")
        if not owner or owner != me:
            r.die("拒绝：仅租约持有者可续租。", 2)
        if progress.lease_expired(active):
            r.die("拒绝：租约已过期，请 timeout-recover 或由后续 dispatch 接管。", 2)
        active["lease_until"] = progress.lease_until()
        active["updated_at"] = r.now()
        state["active"] = active
        return state, review

    state = rnd_state.mutate(root, editor)
    print(json.dumps({
        "action": "heartbeat",
        "owner": me,
        "lease_until": (state.get("active") or {}).get("lease_until"),
        "active": state.get("active"),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_timeout_recover(_args) -> int:
    root = r.ROOT
    cg.require_running("超时回收", root)
    limits = _limits_or_die()
    progress.agent_id(required=True)
    max_retries = limits.get("max_retries", 3)

    def editor(state, review):
        state = dict(state)
        active = state.get("active")
        if not isinstance(active, dict) or not active.get("task"):
            r.die("拒绝：没有活动任务可回收。", 2)
        active = dict(active)
        if not progress.lease_expired(active):
            r.die("拒绝：租约尚未过期，不能超时回收。", 2)
        active.pop("spawned_role", None)
        active.pop("spawned_agent_id", None)
        if progress.retries_exhausted(active.get("attempt"), max_retries) or str(active.get("phase") or "") == "blocked":
            active["phase"] = "blocked"
            active["note"] = "超过 max_retries，timeout-recover 标为 blocked"
            active["updated_at"] = r.now()
            state["active"] = active
            return state, review
        active["recoverable"] = True
        active["note"] = "租约过期，可续跑；后续 dispatch 可接管"
        active["updated_at"] = r.now()
        state["active"] = active
        return state, review

    state = rnd_state.mutate(root, editor)
    active = state.get("active") or {}
    blocked = str(active.get("phase") or "") == "blocked"
    print(json.dumps({
        "action": "blocked" if blocked else "recoverable",
        "creates_cloud_agents": False,
        "active": active,
        "next": "停止本轮。" if blocked else "后续 dispatch.sh once 可接管过期租约。",
    }, ensure_ascii=False, indent=2))
    return 2 if blocked else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/agent-handoff.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan").set_defaults(fn=cmd_plan)
    sub.add_parser("next").set_defaults(fn=cmd_next)
    p = sub.add_parser("record-spawn")
    p.add_argument("--role", required=True, choices=ROLES)
    p.add_argument("--agent-id", required=True)
    p.add_argument("--task", required=True)
    p.set_defaults(fn=cmd_record_spawn)
    c = sub.add_parser("collect")
    c.add_argument("--role", required=True, choices=ROLES)
    c.add_argument("--agent-id", required=True)
    c.add_argument("--result-file", required=True)
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("heartbeat").set_defaults(fn=cmd_heartbeat)
    sub.add_parser("timeout-recover").set_defaults(fn=cmd_timeout_recover)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
