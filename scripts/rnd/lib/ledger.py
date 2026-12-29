"""Update the docs/rnd ledgers, select the next task, and switch CONTROL."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

TASK_STATES = ("未开始", "进行中", "待审查", "待授权", "已完成", "阻塞")
ISSUE_STATES = ("开放", "处理中", "待复审", "已关闭")
SEVERITIES = ("P0", "P1", "P2", "P3")
BEGIN = "<!-- rnd:auto:begin -->"
END = "<!-- rnd:auto:end -->"


def doc(name: str) -> Path:
    path = r.ROOT / "docs" / "rnd" / name
    if not path.is_file():
        r.die(f"缺少 docs/rnd/{name}")
    return path


def cell(value: str) -> str:
    text = " ".join((value or "").split()).replace("|", "\\|")
    if not text:
        r.die("内容不能为空。")
    return text


class Table:
    def __init__(self, path: Path):
        self.path = path
        self.lines = path.read_text(encoding="utf-8").split("\n")
        start = next((i for i, l in enumerate(self.lines) if l.startswith("|")), None)
        if start is None or start + 1 >= len(self.lines):
            r.die(f"{path.name} 中没有台账表格。")
        self.header = self.split(self.lines[start])
        self.first = start + 2
        end = self.first
        while end < len(self.lines) and self.lines[end].startswith("|"):
            end += 1
        self.end = end
        self.rows = [dict(zip(self.header, self.split(l))) for l in self.lines[self.first:end]]

    @staticmethod
    def split(line: str) -> list[str]:
        parts = re.split(r"(?<!\\)\|", line.strip())[1:-1]
        return [p.strip() for p in parts]

    def join(self, row: dict) -> str:
        return "| " + " | ".join(row.get(h, "") for h in self.header) + " |"

    def find(self, key: str) -> dict:
        for row in self.rows:
            if row.get("编号") == key:
                return row
        r.die(f"找不到编号 {key}。")
        return {}

    def save(self) -> None:
        self.lines[self.first:self.end] = [self.join(row) for row in self.rows]
        text = "\n".join(self.lines)
        text = re.sub(r"^修订：\d{4}-\d{2}-\d{2}", f"修订：{r.now()[:10]}", text, count=1, flags=re.M)
        r.write_text(self.path, text)


def control_mode() -> str:
    text = doc("CONTROL.md").read_text(encoding="utf-8")
    modes = re.findall(r"^mode:\s*(\S+)\s*$", text, flags=re.M)
    return modes[0] if len(modes) == 1 else "invalid"


def task_status(args) -> None:
    table = Table(doc("TASK_LEDGER.md"))
    row = table.find(args.id)
    if args.owner_authorization is not None or (row["状态"] == "待授权" and args.status != "待授权"):
        args.owner_authorization = r.authorization(args.owner_authorization)
    if args.require_review:
        import review
        problems = review.validate(r.read_json(review.record_path(r.ROOT)), r.fingerprint(r.ROOT), args.id)
        if problems:
            r.die("拒绝：" + "；".join(problems), 2)
    previous = row["状态"]
    row["状态"] = args.status
    if "授权" in row:
        if args.status == "待授权":
            row["授权"] = "未授权"
        elif args.owner_authorization:
            row["授权"] = "已授权"
    if args.note:
        row["说明"] = cell(args.note)
    if args.owner_authorization:
        row["说明"] = f"{row['说明']}（授权说明：{cell(args.owner_authorization)}）"
    table.save()
    print(f"{args.id}: {previous} -> {args.status}")


def add_task(args) -> None:
    table = Table(doc("TASK_LEDGER.md"))
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]*", args.id):
        r.die("任务编号格式无效。")
    if any(row["编号"] == args.id for row in table.rows):
        r.die(f"{args.id} 已存在。")
    authorized = args.owner_authorization is not None
    if authorized:
        args.owner_authorization = r.authorization(args.owner_authorization)
    note = cell(args.note)
    if authorized:
        note += f"（授权说明：{cell(args.owner_authorization)}）"
    table.rows.append({
        "编号": args.id, "任务": cell(args.title), "优先级": args.priority,
        "状态": "未开始" if authorized else "待授权",
        "授权": "已授权" if authorized else "未授权", "说明": note,
    })
    table.save()
    print(f"added {args.id}")


def add_issue(args) -> None:
    table = Table(doc("ISSUE_LEDGER.md"))
    numbers = [int(m.group(1)) for row in table.rows if (m := re.fullmatch(r"ISS-(\d+)", row["编号"]))]
    key = f"ISS-{max(numbers, default=0) + 1:02d}"
    table.rows.append({"编号": key, "严重程度": args.severity, "状态": args.status,
                       "问题": cell(args.problem), "处理": cell(args.action)})
    table.save()
    print(f"added {key}")


def update_issue(args) -> None:
    table = Table(doc("ISSUE_LEDGER.md"))
    row = table.find(args.id)
    row["状态"] = args.status
    if args.action:
        row["处理"] = cell(args.action)
    table.save()
    print(f"{args.id}: {args.status}")


def add_decision(args) -> None:
    path = doc("DECISIONS.md")
    text = path.read_text(encoding="utf-8")
    numbers = [int(n) for n in re.findall(r"^## D-(\d+)", text, flags=re.M)]
    key = f"D-{max(numbers, default=0) + 1:02d}"
    r.write_text(path, text.rstrip("\n") + f"\n\n## {key} {cell(args.title)}\n\n{cell(args.body)}\n")
    print(f"added {key}")


def replace_auto(path: Path, block: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    content = BEGIN + "\n" + "\n".join(block).rstrip() + "\n" + END
    if BEGIN in text and END in text:
        start, stop = text.index(BEGIN), text.index(END) + len(END)
        text = text[:start] + content + text[stop:]
    else:
        text = text.rstrip("\n") + "\n\n" + content + "\n"
    r.write_text(path, text)


def check_lines(checks) -> list[str]:
    if not isinstance(checks, dict):
        return ["- 尚无检查结果。不能声称检查已通过。"]
    lines = [
        f"- 检查轮次：`{checks.get('run_id')}`（{checks.get('finished_at')}）",
        f"- 范围：`{checks.get('scope')}`；结果：**{checks.get('result')}**",
        f"- 检查时 HEAD：`{checks.get('head')}`",
        f"- 检查时指纹：`{checks.get('fingerprint')}`",
    ]
    for c in checks.get("checks", []):
        extra = c.get("summary") or c.get("detail") or ""
        lines.append(f"- {c.get('name')}：{c.get('status')} {extra}".rstrip())
    for f in checks.get("failures", []):
        for item in f.get("items", [])[:20]:
            lines.append(f"- 失败明细 {f.get('check')}：`{item}`")
    return lines


def review_line() -> str:
    import review
    record = r.read_json(review.record_path(r.ROOT))
    if not isinstance(record, dict):
        return "- 独立审查：本工作区没有登记独立审查记录。"
    problems = review.validate(record, r.fingerprint(r.ROOT))
    state = "有效" if not problems else "无效（" + "；".join(problems) + "）"
    return (f"- 独立审查记录：{record.get('task')}，开发者 {record.get('developer')}，审查者 {record.get('reviewer')}，"
            f"结论 {record.get('conclusion')}，指纹 `{record.get('fingerprint')}`，回写时校验为{state}。身份为自报。")


def refresh_status(_args) -> None:
    tasks = Table(doc("TASK_LEDGER.md")).rows
    issues = Table(doc("ISSUE_LEDGER.md")).rows
    tc = Counter(t["状态"] for t in tasks)
    ic = Counter(i["状态"] for i in issues)
    block = [
        "## 自动刷新状态", "",
        f"- 刷新时间：{r.now()}",
        f"- 分支：`{r.branch(r.ROOT)}`；刷新时 HEAD：`{r.head_sha(r.ROOT)}`",
        f"- 控制开关：`{control_mode()}`",
        "- 任务：" + "，".join(f"{s} {tc[s]}" for s in TASK_STATES if tc[s]),
        "- 问题：" + "，".join(f"{s} {ic[s]}" for s in ISSUE_STATES if ic[s]),
        review_line(),
        "", "### 最近一轮检查", "",
        *check_lines(r.read_json(r.log_dir() / "latest.json")),
    ]
    replace_auto(doc("STATUS.md"), block)
    print("refreshed docs/rnd/STATUS.md")


def delivery(args) -> None:
    checks = r.read_json(r.log_dir() / "latest.json")
    if not isinstance(checks, dict):
        r.die("没有最新检查结果，不能生成交付报告。", 2)
    block = ["## 自动生成的交付数据", "", f"- 生成时间：{r.now()}", "- 性质：开发自检记录。"]
    if args.task:
        row = Table(doc("TASK_LEDGER.md")).find(args.task)
        block.append(f"- 任务：{row['编号']} {row['任务']}（{row['状态']}）")
    block.append(review_line())
    block += ["", "### 检查结果", "", *check_lines(checks)]
    open_issues = [i for i in Table(doc("ISSUE_LEDGER.md")).rows if i["状态"] != "已关闭"]
    block += ["", "### 未关闭问题", ""]
    block += [f"- {i['编号']}（{i['严重程度']}，{i['状态']}）：{i['问题']}" for i in open_issues] or ["- 无"]
    replace_auto(Path(args.output) if args.output else doc("DELIVERY_REPORT.md"), block)
    print("generated delivery data")


def select_next(args) -> int:
    mode = control_mode()
    if mode != "running":
        print(f"拒绝：CONTROL 为 {mode}，不选择新任务。", file=sys.stderr)
        return 3
    rows = Table(doc("TASK_LEDGER.md")).rows
    ready = []
    for index, row in enumerate(rows):
        if row.get("状态") == "待授权" or row.get("授权") != "已授权":
            continue
        if row.get("状态") != "未开始":
            continue
        prio = row.get("优先级", "P9")
        ready.append((int(prio[1:]) if re.fullmatch(r"P\d", prio) else 9, index, row))
    if not ready:
        print("没有已授权的可执行任务。", file=sys.stderr)
        return 4
    ready.sort(key=lambda item: item[:2])
    print(json.dumps(ready[0][2], ensure_ascii=False))
    return 0


def control(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/set-control.sh")
    parser.add_argument("action", choices=("pause", "resume"))
    parser.add_argument("reason", nargs="?", default="")
    parser.add_argument("--owner-authorization", default="")
    args = parser.parse_args(argv)
    if args.action == "resume":
        import control_gate as cg  # noqa: E402

        cg.assert_resume_allowed(r.ROOT)
    auth = r.authorization(args.owner_authorization) if args.action == "resume" else ""
    path = doc("CONTROL.md")
    lines = path.read_text(encoding="utf-8").split("\n")
    values = {"mode": "running" if args.action == "resume" else "paused", "updated": r.now()}
    reason = " ".join(args.reason.split())
    if reason or auth:
        values["last_reason"] = reason or auth
    values["owner_authorization"] = auth if args.action == "resume" else "none"
    for i, line in enumerate(lines):
        key = line.split(":", 1)[0]
        if key in values and ":" in line:
            lines[i] = f"{key}: {values.pop(key)}"
            if not values:
                break
    if values:
        idx = next((i for i, l in enumerate(lines) if l.startswith("last_reason:")), 1) + 1
        lines[idx:idx] = [f"{k}: {v}" for k, v in values.items()]
    r.write_text(path, "\n".join(lines))
    print(f"CONTROL mode is now {'running' if args.action == 'resume' else 'paused'}")
    if args.action == "resume":
        print("授权说明由调用方自报，脚本无法验证真人身份。")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["control"]:
        return control(argv[1:])
    parser = argparse.ArgumentParser(prog="scripts/rnd/ledger.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("task-status")
    p.add_argument("id")
    p.add_argument("status", choices=TASK_STATES)
    p.add_argument("--note")
    p.add_argument("--owner-authorization")
    p.add_argument("--require-review", action="store_true")
    p.set_defaults(fn=task_status)
    p = sub.add_parser("add-task")
    p.add_argument("id")
    p.add_argument("title")
    p.add_argument("--priority", default="P2", choices=SEVERITIES)
    p.add_argument("--note", required=True)
    p.add_argument("--owner-authorization")
    p.set_defaults(fn=add_task)
    p = sub.add_parser("add-issue")
    p.add_argument("--severity", required=True, choices=SEVERITIES)
    p.add_argument("--status", default="开放", choices=ISSUE_STATES)
    p.add_argument("--problem", required=True)
    p.add_argument("--action", required=True)
    p.set_defaults(fn=add_issue)
    p = sub.add_parser("update-issue")
    p.add_argument("id")
    p.add_argument("status", choices=ISSUE_STATES)
    p.add_argument("--action")
    p.set_defaults(fn=update_issue)
    p = sub.add_parser("add-decision")
    p.add_argument("title")
    p.add_argument("body")
    p.set_defaults(fn=add_decision)
    sub.add_parser("refresh-status").set_defaults(fn=refresh_status)
    p = sub.add_parser("delivery-report")
    p.add_argument("--task")
    p.add_argument("--output", help="existing file to update instead of docs/rnd/DELIVERY_REPORT.md")
    p.set_defaults(fn=delivery)
    sub.add_parser("next-task").set_defaults(fn=select_next)
    args = parser.parse_args(argv)
    return args.fn(args) or 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
