"""Independent-review record and PR readiness gate.

Identities are self-reported by the caller. This is a process gate only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

DISCLAIMER = "身份由调用方自报，脚本无法做密码学证明；这只是流程闸门。"
CONCLUSIONS = ("approved", "changes_requested", "rejected")


def identities(value: str) -> list[str]:
    return [" ".join(part.split()).casefold() for part in re.split(r"[,，;]", value or "") if part.strip()]


def record_path(root: Path) -> Path:
    return r.state_dir(root) / "review.json"


def validate(record: object, current: str, task: str | None = None, root: Path | None = None) -> list[str]:
    if not isinstance(record, dict):
        return ["缺少独立审查记录"]
    problems = []
    if not str(record.get("task") or "").strip():
        problems.append("审查记录缺少任务编号")
    if task is not None and record.get("task") != task:
        problems.append("审查记录的任务编号与本次不一致")
    devs = identities(str(record.get("developer", "")))
    revs = identities(str(record.get("reviewer", "")))
    if not devs:
        problems.append("缺少开发者身份")
    if not revs:
        problems.append("缺少审查者身份")
    if set(devs) & set(revs):
        problems.append("审查者与开发者相同")
    if record.get("conclusion") != "approved":
        problems.append(f"独立审查结论不是 approved：{record.get('conclusion')}")
    if record.get("fingerprint") != current:
        problems.append("代码在审查后已改动，审查失效")
    reviewed = str(record.get("head") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", reviewed):
        problems.append("审查记录缺少被审提交")
    if root is not None and re.fullmatch(r"[0-9a-f]{40}", reviewed):
        local = r.head_sha(root)
        if not r.is_exempt_only_descendant(root, reviewed, local):
            problems.append("当前 HEAD 必须等于被审提交，或处于只修改豁免文件的后代")
        commit_fp = r.commit_fingerprint(root, reviewed)
        if commit_fp != record.get("fingerprint"):
            problems.append("按被审提交复算的指纹与审查记录不一致")
    return problems


FORMAT = "ai-media-studio-review/1"


def check_identities(developer: str, reviewer: str) -> None:
    devs, revs = identities(developer), identities(reviewer)
    if not devs:
        r.die("拒绝：缺少开发者身份。", 2)
    if not revs:
        r.die("拒绝：缺少审查者身份。", 2)
    if set(devs) & set(revs):
        r.die("拒绝：审查者不能与开发者相同。", 2)


def store(root: Path, record: dict) -> None:
    import rnd_state  # noqa: E402

    if record.get("format") == FORMAT:
        def editor(shared, _review):
            return shared, dict(record)

        rnd_state.mutate(root, editor)
    state = r.state_dir(root)
    state.mkdir(parents=True, exist_ok=True)
    r.write_json(record_path(root), record)
    with (state / "review-history.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_record(args) -> int:
    root = r.ROOT
    check_identities(args.developer, args.reviewer)
    current = r.fingerprint(root)
    if args.fingerprint != current:
        r.die("拒绝：提交的指纹与当前代码树不一致。", 2)
    head = r.head_sha(root)
    if args.cmd == "export":
        if r.git_text(root, "status", "--porcelain").strip() or r.commit_fingerprint(root, head) != current:
            r.die("拒绝：导出审查结论需要干净地检出被审提交。", 2)
    record = {
        "format": FORMAT,
        "task": args.task,
        "developer": args.developer.strip(),
        "reviewer": args.reviewer.strip(),
        "conclusion": args.conclusion,
        "fingerprint": current,
        "head": head,
        "branch": r.branch(root),
        "recorded_at": r.now(),
        "notes": args.notes,
        "identity": "self-reported",
        "disclaimer": DISCLAIMER,
    }
    if args.cmd == "export":
        out = Path(args.output).expanduser()
        if out.exists():
            r.die(f"拒绝覆盖已有文件：{out}", 2)
        resolved = out.resolve()
        if root in resolved.parents and (root / "tmp") not in resolved.parents:
            r.die("拒绝：结论文件请写到 tmp/ 或仓库之外。", 2)
        r.write_json(out, record)
        if not getattr(args, "no_push", False) and not getattr(args, "output_only", False):
            store(root, record)
        print(f"exported: {out}")
    else:
        store(root, record)
        print(f"recorded: {record['conclusion']} {current}")
    print(DISCLAIMER)
    return 0


def cmd_import(args) -> int:
    root = r.ROOT
    source = Path(args.file).expanduser()
    data = r.read_json(source)
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        r.die("拒绝：不是有效的审查结论文件。", 2)
    fields = {k: data.get(k) for k in ("task", "developer", "reviewer", "conclusion", "fingerprint", "head", "notes", "recorded_at")}
    if not all(isinstance(v, str) for v in fields.values()):
        r.die("拒绝：审查结论文件字段不完整。", 2)
    check_identities(fields["developer"], fields["reviewer"])
    if fields["conclusion"] not in CONCLUSIONS:
        r.die("拒绝：未知的审查结论。", 2)
    if args.task and fields["task"] != args.task:
        r.die("拒绝：审查结论的任务编号不一致。", 2)
    head = fields["head"]
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        r.die("拒绝：被审提交 SHA 无效。", 2)
    if r.commit_fingerprint(root, head) != fields["fingerprint"]:
        r.die("拒绝：按被审提交复算的指纹与结论文件不一致，或本地没有该提交。", 2)
    if not r.is_exempt_only_descendant(root, head, r.head_sha(root)):
        r.die("拒绝：本地 HEAD 必须等于被审提交，或处于只修改豁免文件的后代。", 2)
    if r.fingerprint(root) != fields["fingerprint"]:
        r.die("拒绝：当前代码树在被审提交之后已改动。", 2)
    raw = source.read_bytes()
    store(root, {
        "format": FORMAT, **fields,
        "branch": r.branch(root),
        "imported_at": r.now(),
        "imported_sha256": hashlib.sha256(raw).hexdigest(),
        "identity": "self-reported",
        "disclaimer": DISCLAIMER,
    })
    print(f"imported: {fields['conclusion']} {fields['fingerprint']}")
    print(DISCLAIMER)
    return 0


def cmd_verify(_args) -> int:
    root = r.ROOT
    current = r.fingerprint(root)
    problems = validate(r.read_json(record_path(root)), current, root=root)
    print(f"fingerprint: {current}")
    if problems:
        for p in problems:
            print(f"invalid: {p}", file=sys.stderr)
        return 2
    print("valid: approved")
    print(DISCLAIMER)
    return 0


def open_prs(root: Path, source: str | None) -> list[dict]:
    if source:
        data = r.read_json(Path(source))
    else:
        try:
            out = subprocess.run(
                ["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", "number,title,body,headRefName,url"],
                cwd=root, capture_output=True, text=True, timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            r.die(f"无法查询 Open PR：{type(exc).__name__}", 3)
        if out.returncode != 0:
            r.die("无法查询 Open PR，闸门保持关闭。", 3)
        try:
            data = json.loads(out.stdout)
        except ValueError:
            data = None
    if not isinstance(data, list):
        r.die("Open PR 列表无效。", 3)
    return data


def _dirty_outside_ledgers(root: Path) -> bool:
    for line in r.git_text(root, "status", "--porcelain").splitlines():
        if not line.strip():
            continue
        raw = line[3:].strip()
        for path in (p.strip() for p in raw.split(" -> ")):
            if path not in r.STATUS_LEDGERS:
                return True
    return False


def prepare_pr(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/prepare-pr.sh")
    parser.add_argument("--task", required=True)
    parser.add_argument("--open-prs", help="JSON file of open PRs; default queries gh")
    args = parser.parse_args(argv)
    root = r.ROOT
    current = r.fingerprint(root)
    problems = []
    import rnd_state  # noqa: E402

    shared = rnd_state.load_state(root)
    mode = (shared.get("control") or {}).get("mode")
    if mode != "running":
        problems.append(f"共享开关为 {mode}，不能准备 PR")
    if _dirty_outside_ledgers(root):
        problems.append("工作区有未提交改动")
    checks = r.read_json(r.log_dir(root) / "latest.json")
    problems += r.check_gate_problems(checks, root, current)
    review = r.read_json(record_path(root))
    problems += validate(review, current, args.task, root)
    shared_review = shared.get("review")
    if not isinstance(shared_review, dict):
        problems.append("共享状态中没有审查结论")
    else:
        problems += validate(shared_review, current, args.task, root)
        if isinstance(review, dict):
            for key in ("task", "developer", "reviewer", "conclusion", "fingerprint", "head"):
                if review.get(key) != shared_review.get(key):
                    problems.append("本地审查结论与共享状态不一致")
                    break
    if problems:
        for p in problems:
            print(f"blocked: {p}", file=sys.stderr)
        return 2

    branch = r.branch(root)
    if branch in ("main", "master", "HEAD"):
        r.die("blocked: 必须在功能分支上准备 PR。", 2)
    pattern = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(args.task)}(?![A-Za-z0-9_-])")
    prs = open_prs(root, args.open_prs)
    same_task = [p for p in prs if pattern.search(f"{p.get('title', '')}\n{p.get('body', '')}\n{p.get('headRefName', '')}")]
    same_branch = [p for p in prs if p.get("headRefName") == branch]
    others = [p for p in same_task if p.get("headRefName") != branch]
    if others:
        for p in others:
            print(f"blocked: 任务 {args.task} 已有 Open PR #{p.get('number')} {p.get('url', '')}", file=sys.stderr)
        return 2
    existing = same_branch[0] if same_branch else None
    plan = {
        "decision": "update" if existing else "create",
        "task": args.task,
        "branch": branch,
        "base": "main",
        "head": r.head_sha(root),
        "fingerprint": current,
        "pr": existing.get("number") if existing else None,
        "url": existing.get("url") if existing else None,
        "prepared_at": r.now(),
        "disclaimer": DISCLAIMER,
    }
    r.write_json(r.state_dir(root) / "pr-plan.json", plan)
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["prepare-pr"]:
        return prepare_pr(argv[1:])
    parser = argparse.ArgumentParser(prog="scripts/rnd/record-review.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("--task", required=True)
    rec.add_argument("--developer", default="")
    rec.add_argument("--reviewer", default="")
    rec.add_argument("--conclusion", required=True, choices=CONCLUSIONS)
    rec.add_argument("--fingerprint", required=True)
    rec.add_argument("--notes", default="")
    sub.add_parser("verify")
    sub.add_parser("fingerprint")
    exp = sub.add_parser("export")
    exp.add_argument("--task", required=True)
    exp.add_argument("--developer", default="")
    exp.add_argument("--reviewer", default="")
    exp.add_argument("--conclusion", required=True, choices=CONCLUSIONS)
    exp.add_argument("--fingerprint", required=True)
    exp.add_argument("--notes", default="")
    exp.add_argument("--output", required=True)
    exp.add_argument("--no-push", action="store_true")
    exp.add_argument("--output-only", action="store_true")
    imp = sub.add_parser("import")
    imp.add_argument("file")
    imp.add_argument("--task")
    args = parser.parse_args(argv)
    if args.cmd in ("record", "export"):
        return cmd_record(args)
    if args.cmd == "import":
        return cmd_import(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    print(r.fingerprint(r.ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
