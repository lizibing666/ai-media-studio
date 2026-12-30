"""Read-only coordinator plan. Never creates Cloud Agents, never resumes, never writes rnd-state."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_gate as cg  # noqa: E402
import progress  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

LOOP_STEPS = (
    {
        "id": 1,
        "name": "云端自动初始化依赖和测试环境",
        "commands": ["scripts/rnd/cloud-bootstrap.sh", "scripts/rnd/bootstrap-from-git.sh"],
        "paused": "cloud-bootstrap 可安装依赖。paused 时不执行 bootstrap-from-git.sh 或 progress.sh boot；这两项若被执行则退出码 3，不是只读成功。scripts/rnd/inspect.sh 直接读取共享状态做独立只读巡检并生成状态报告。不写共享状态。",
    },
    {
        "id": 2,
        "name": "总控自动读取任务台账并拆解任务",
        "commands": ["scripts/rnd/status.sh", "scripts/rnd/rnd-state.sh show", "scripts/rnd/inspect.sh", "scripts/rnd/dispatch-plan.sh", "scripts/rnd/agent-handoff.sh plan"],
        "paused": "status/show 与 inspect.sh 允许。dispatch-plan 与 agent-handoff.sh plan 退出码 3 并 refuse。",
    },
    {
        "id": 3,
        "name": "自动派发 Cloud Agent",
        "commands": ["scripts/rnd/dispatch-plan.sh", "scripts/rnd/dispatch.sh once", "scripts/rnd/agent-handoff.sh record-spawn"],
        "paused": "两者都拒绝。本脚本即使在 running 时也不创建 Cloud Agent。",
    },
    {
        "id": 4,
        "name": "自动开发、测试、失败修复",
        "commands": ["scripts/rnd/run-checks.sh --all"],
        "paused": "检查可跑。progress.sh update 与 ledger 写入拒绝或不得用于自动推进。",
    },
    {
        "id": 5,
        "name": "独立 Cursor Agent 审查",
        "commands": ["scripts/rnd/pack-review-zip.sh --prepare --task <编号>", "scripts/rnd/record-review.sh export --no-push"],
        "paused": "export/import 允许，但共享分支必须已存在。审查 Agent 必须与开发 Agent 分离。",
    },
    {
        "id": 6,
        "name": "审查失败自动整改和复审",
        "commands": ["按 docs/rnd/CODEX_REVIEW.md 整改后重新打包", "另开独立审查 Agent 复审"],
        "paused": "不得把整改说明写成复审通过。",
    },
    {
        "id": 7,
        "name": "自动创建 PR",
        "commands": ["scripts/rnd/pr-pipeline.sh create-or-update --task <编号>"],
        "paused": "create-or-update 拒绝。",
    },
    {
        "id": 8,
        "name": "CI 和独立审查通过后自动合并",
        "commands": [
            "scripts/rnd/pr-pipeline.sh monitor-ci --pr <n>",
            "scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>",
        ],
        "paused": "merge-if-ready 拒绝。",
    },
    {
        "id": 9,
        "name": "自动更新台账并派发下一项",
        "commands": ["scripts/rnd/ledger.sh task-status <编号> 已完成", "scripts/rnd/dispatch.sh once"],
        "paused": "dispatch 拒绝。日上限达到时下一项保留到次日。",
    },
    {
        "id": 10,
        "name": "失败恢复、任务租约、跨日调度",
        "commands": [
            "scripts/rnd/progress.sh boot",
            "scripts/rnd/dispatch.sh once",
            "scripts/rnd/agent-handoff.sh heartbeat",
            "scripts/rnd/agent-handoff.sh timeout-recover",
        ],
        "paused": "boot、dispatch 与 agent-handoff plan 退出码 3。租约、max_retries、max_tasks_per_day 仍以共享状态和 LIMITS 为准。",
    },
)

REVIEW_FAILURE = {
    "developer": "开发 Agent 按审查意见整改、提交、重跑 run-checks.sh --all、重新打包。不得自行宣布复审通过。",
    "reviewer": "另开独立审查 Cloud Agent，使用独立上下文，针对新的被审提交复审。不能只复述开发结论。",
    "docs": "docs/rnd/CODEX_REVIEW.md",
}

FORBIDDEN = (
    "本脚本不创建 Cloud Agent",
    "仓库脚本不能调用 Cursor 平台创建 Cloud Agent 的接口",
    "本脚本不调用 set-control.sh resume",
    "本脚本不写 origin/rnd-state",
    "paused 时不得 dispatch、不得建 PR、不得合并",
    "不得调用 Codex、DeepSeek 或真实付费 API",
    "不得启用总控 Automation",
    "开发者不得自行宣布独立审查通过",
    "审查者 ID 不得等于开发者 ID",
)


def known_developer_ids(active: dict | None) -> list[str]:
    """Developer identities that a reviewer must stay separate from."""
    if not isinstance(active, dict):
        return []
    ids: list[str] = []

    def add(value: object) -> None:
        text = str(value or "").strip()
        if text and text not in ids:
            ids.append(text)

    agents = active.get("agents") if isinstance(active.get("agents"), dict) else {}
    add(agents.get("developer"))
    last = active.get("last_result") if isinstance(active.get("last_result"), dict) else {}
    if str(last.get("role") or "") == "developer":
        add(last.get("agent_id"))
    owner = str(active.get("owner") or "").strip()
    spawned_role = str(active.get("spawned_role") or "")
    phase = str(active.get("phase") or "develop")
    owner_is_developer = False
    if owner:
        if spawned_role == "developer":
            owner_is_developer = True
        elif str(agents.get("developer") or "") == owner:
            owner_is_developer = True
        elif str(last.get("role") or "") == "developer" and str(last.get("agent_id") or "") == owner:
            owner_is_developer = True
        elif phase in ("develop", "checks") and spawned_role not in ("independent-reviewer", "coordinator"):
            owner_is_developer = True
    if owner_is_developer:
        add(owner)
    return ids


def spawn_contract(
    *,
    role: str,
    reason: str,
    checkout: str = "",
    task: str = "",
    developer_id: str = "",
    developer_ids: list[str] | None = None,
    extra: dict | None = None,
) -> dict:
    """Machine-readable spawn contract. Never creates a Cloud Agent."""
    collect = ""
    prompt: list[str] = []
    must_separate: list[str] = []
    if role == "none":
        payload = {
            "role": "none",
            "must_separate_from": [],
            "checkout": "",
            "prompt": [],
            "collect_command": "",
            "forbidden": list(FORBIDDEN),
            "reason": reason,
        }
        if extra:
            payload.update(extra)
        return payload
    if role == "independent-reviewer":
        must_separate = ["developer"]
        for item in [developer_id, *(developer_ids or [])]:
            text = str(item or "").strip()
            if text and text not in must_separate:
                must_separate.append(text)
        prompt = [
            "使用独立上下文审查，不能只复述开发结论。",
            "自行检出被审提交、复算指纹、阅读 diff 和日志。",
            "record-review.sh export --no-push；不得与开发者使用同一 Agent ID。",
            "结论只能是 approved、changes_requested 或 rejected。",
        ]
    elif role == "coordinator":
        must_separate = ["developer"] if (developer_id or developer_ids) else []
        for item in [developer_id, *(developer_ids or [])]:
            text = str(item or "").strip()
            if text and text not in must_separate:
                must_separate.append(text)
        prompt = [
            "审查通过后执行 pr-pipeline.sh create-or-update、monitor-ci、merge-if-ready。",
            "merge-if-ready 默认 dry-run，合并必须绑定 expected_head_sha。",
            "paused 时这些入口拒绝，不得合并。",
        ]
    else:
        prompt = [
            "按 docs/rnd/LOOP.md 开发、提交、run-checks.sh --all。",
            "失败则修复后重跑。不得自行宣布独立审查通过。",
            "完成后由总控 collect，再由独立审查 Agent 审查。",
        ]
        if task:
            prompt.append(f"当前任务 {task}。")
    if role != "none":
        collect = (
            "scripts/rnd/agent-handoff.sh collect --role "
            f"{role} --agent-id <id> --result-file <json>"
        )
    payload = {
        "role": role,
        "must_separate_from": must_separate,
        "checkout": checkout,
        "prompt": prompt,
        "collect_command": collect,
        "forbidden": list(FORBIDDEN),
        "reason": reason,
        "separate_from_developer": role in ("independent-reviewer", "coordinator", "developer"),
    }
    if role == "independent-reviewer":
        payload["developer_must_not_review"] = True
    if extra:
        payload.update(extra)
    return payload


def _limits_or_die() -> dict:
    limits = progress.load_limits()
    if float(limits.get("extra_budget_usd", 0) or 0) != 0:
        r.die("拒绝：extra_budget_usd 必须为 0。", 2)
    if limits.get("deepseek_real_calls"):
        r.die("拒绝：deepseek_real_calls 必须为 false。", 2)
    return limits


def _base(mode: str, limits: dict, state: dict) -> dict:
    return {
        "creates_cloud_agents": False,
        "resumes": False,
        "writes_shared_state": False,
        "control": mode,
        "limits": limits,
        "active": state.get("active"),
        "review": state.get("review"),
        "loop": list(LOOP_STEPS),
        "on_review_failure": REVIEW_FAILURE,
        "forbidden": list(FORBIDDEN),
    }


def _preview_next(root: Path) -> dict:
    proc = subprocess.run(
        ["bash", str(root / "scripts/rnd/next-task.sh")],
        cwd=root, capture_output=True, text=True,
    )
    if proc.returncode == 0:
        try:
            task = json.loads(proc.stdout)
        except ValueError:
            return {"action": "none", "reason": "next-task 输出不是 JSON"}
        return {"action": "next", "task": task}
    if proc.returncode == 4:
        return {"action": "none", "reason": (proc.stderr or proc.stdout).strip() or "没有已授权的可执行任务"}
    return {
        "action": "refuse" if proc.returncode == 3 else "error",
        "exit": proc.returncode,
        "reason": (proc.stderr or proc.stdout).strip(),
    }


def _spawn_for_phase(
    phase: str,
    *,
    checkout: str = "",
    task: str = "",
    developer_id: str = "",
    developer_ids: list[str] | None = None,
) -> dict:
    if phase == "review":
        return spawn_contract(
            role="independent-reviewer",
            reason="phase=review：另开独立审查 Cloud Agent，独立上下文，不能由开发 Agent 审查自己。",
            checkout=checkout,
            task=task,
            developer_id=developer_id,
            developer_ids=developer_ids,
        )
    if phase == "pr":
        return spawn_contract(
            role="coordinator",
            reason="phase=pr：总控执行 create-or-update、monitor-ci、merge-if-ready dry-run。paused 时这些入口拒绝。",
            checkout=checkout,
            task=task,
            developer_id=developer_id,
            developer_ids=developer_ids,
        )
    return spawn_contract(
        role="developer",
        reason=f"phase={phase or 'develop'}：派开发 Agent 继续 LOOP 对应步骤。审查仍须另开独立 Agent。",
        checkout=checkout,
        task=task,
        developer_id=developer_id,
        developer_ids=developer_ids,
    )


def _steps_resume(active: dict) -> list[str]:
    branch = str(active.get("branch") or "")
    phase = str(active.get("phase") or "develop")
    checkout = f"git fetch origin {branch} && git switch {branch}" if branch else "按活动任务分支检出"
    steps = [
        "scripts/rnd/cloud-bootstrap.sh",
        "scripts/rnd/bootstrap-from-git.sh",
        checkout,
        "scripts/rnd/dispatch.sh once",
    ]
    if phase in ("develop", "checks"):
        steps.extend([
            "开发 Agent：按 docs/rnd/LOOP.md 第 5–7 步开发、提交、run-checks.sh --all；失败则修复后重跑",
            "progress.sh update 写入阶段；不得由开发 Agent 宣布独立审查通过",
        ])
    elif phase == "review":
        steps.extend([
            "开发侧：pack-review-zip.sh 并推送被审提交",
            "另开独立审查 Agent：检出被审提交、复算指纹、export --no-push",
            "若 changes_requested 或 rejected：开发整改后再次独立复审",
        ])
    elif phase == "pr":
        steps.extend([
            "scripts/rnd/pr-pipeline.sh create-or-update --task <编号>",
            "scripts/rnd/pr-pipeline.sh monitor-ci --pr <n>",
            "scripts/rnd/pr-pipeline.sh merge-if-ready --task <编号>",
            "仅 running 且闸门通过后，平台合并必须绑定 expected_head_sha",
        ])
    steps.append("失败恢复：租约过期后可由 dispatch.sh once 续跑；超过 max_retries 则停止")
    return steps


def build_plan(root: Path | None = None) -> tuple[dict, int]:
    root = root or r.ROOT
    limits = _limits_or_die()
    mode = cg.control_mode(root)
    state = rnd_state.load_state(root)
    payload = _base(mode, limits, state)

    if mode != "running":
        payload.update({
            "action": "refuse",
            "reason": f"CONTROL 为 {mode}，禁止输出派发计划与派工",
            "spawn": spawn_contract(role="none", reason="paused 时不派发 Cloud Agent"),
            "next": "停止本轮。不要 dispatch，不要创建 Cloud Agent，不要 resume，不要写 rnd-state。",
        })
        return payload, 3

    hint = progress.boot_hint(root)
    payload["boot"] = hint
    if hint.get("action") == "blocked":
        payload.update({
            "action": "blocked",
            "reason": hint.get("reason"),
            "spawn": spawn_contract(role="none", reason="活动任务不可续跑"),
            "next": "停止本轮并报告。不要创建 Cloud Agent。",
        })
        return payload, 2

    active = state.get("active") if isinstance(state.get("active"), dict) else None
    owner = progress.agent_id(required=False)
    max_retries = limits.get("max_retries", 3)
    if active and active.get("task"):
        if progress.retries_exhausted(active.get("attempt"), max_retries):
            payload.update({
                "action": "blocked",
                "reason": "超过 max_retries",
                "spawn": spawn_contract(role="none", reason="超过 max_retries"),
                "next": "停止本轮。",
            })
            return payload, 2
        if not progress.lease_expired(active) and active.get("owner") and owner and active.get("owner") != owner:
            payload.update({
                "action": "wait",
                "reason": "活动任务租约仍由其他 Agent 持有",
                "spawn": spawn_contract(role="none", reason="等待租约过期或原持有者完成"),
                "next": "本轮不派发。下一次触发再读 boot 与本计划。",
            })
            return payload, 0
        if hint.get("action") == "resume":
            phase = str(active.get("phase") or "develop")
            checkout = str(hint.get("checkout") or "")
            developer_ids = known_developer_ids(active)
            payload.update({
                "action": "plan",
                "kind": "resume",
                "task": active.get("task"),
                "phase": phase,
                "branch": active.get("branch"),
                "checkout": checkout,
                "spawn": _spawn_for_phase(
                    phase,
                    checkout=checkout,
                    task=str(active.get("task") or ""),
                    developer_id=developer_ids[0] if developer_ids else "",
                    developer_ids=developer_ids,
                ),
                "steps": _steps_resume(active),
                "next": "总控按 spawn.role 另开对应 Cloud Agent。本脚本不创建该 Agent。先 dispatch.sh once 领取或续租，再按 LOOP 执行。",
            })
            return payload, 0

    day = progress.today()
    started = int(state.get("tasks_started_today") or 0) if state.get("day") == day else 0
    max_day = int(limits.get("max_tasks_per_day") or 0)
    if started >= max_day > 0:
        payload.update({
            "action": "deferred",
            "reason": "本日已达 max_tasks_per_day，下一项保留到次日",
            "day": day,
            "spawn": spawn_contract(role="none", reason="本日已达 max_tasks_per_day"),
            "next": "本轮正常结束。下一次触发必须能接着做。",
        })
        return payload, 0

    preview = _preview_next(root)
    if preview.get("action") == "next":
        task = preview.get("task") or {}
        task_id = str(task.get("编号") or "")
        title = str(task.get("任务") or "")
        if re.search(r"字幕|配音|出图|成片|发布|n8n", title) or task_id.startswith(("P-", "N8N-", "OI-")):
            payload.update({
                "action": "blocked",
                "reason": f"预览到的任务 {task_id} 属于产品或未授权范围，本计划拒绝派发",
                "preview": preview,
                "spawn": spawn_contract(role="none", reason="产品或未授权范围，拒绝派发"),
                "next": "停止。产品任务保持待授权。",
            })
            return payload, 2
        payload.update({
            "action": "plan",
            "kind": "next",
            "task": task_id,
            "preview": preview,
            "spawn": spawn_contract(
                role="developer",
                reason="新任务先派开发 Agent。独立审查必须另开 Agent。",
                checkout="git fetch origin main && git switch -c feat/<名称> origin/main",
                task=task_id,
            ),
            "steps": [
                "scripts/rnd/dispatch.sh once",
                "从 origin/main 新建功能分支并推送",
                "开发 Agent 按 docs/rnd/LOOP.md 第 3–9 步开发、检查、打包",
                "另开独立审查 Agent 执行第 10–11 步；失败则整改并复审",
                "scripts/rnd/pr-pipeline.sh create-or-update --task <编号>",
                "monitor-ci 后 merge-if-ready dry-run；合并绑定 expected_head_sha",
                "合并后更新台账，再 dispatch.sh once 派发下一项或 deferred 到次日",
            ],
            "next": "总控先 dispatch.sh once 写入活动任务，再按 spawn.role 另开 Cloud Agent。本脚本不创建 Agent，不写共享状态。",
        })
        return payload, 0

    payload.update({
        "action": preview.get("action") or "none",
        "reason": preview.get("reason") or "当前没有可派发任务",
        "preview": preview,
        "spawn": spawn_contract(role="none", reason=str(preview.get("reason") or "当前没有可派发任务")),
        "next": "本轮正常结束。下一次触发继续。",
    })
    return payload, 0 if preview.get("action") in ("none", "deferred") else int(preview.get("exit") or 2)


def cmd_plan(_args) -> int:
    payload, code = build_plan()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/dispatch-plan.sh")
    parser.parse_args(argv)
    return cmd_plan(None)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
