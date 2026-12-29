"""DeepSeek-compatible independent review via filtered diff (stub-safe)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack  # noqa: E402
import rndlib as r  # noqa: E402

USAGE_FILE = "tmp/rnd-state/deepseek-usage.json"
MAX_INPUT_CHARS = 120_000
MAX_OUTPUT_TOKENS = 2048


def truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def ai_config() -> dict[str, str]:
    key = "".join(("AI_API_", "KEY"))
    names = ("AI_PROVIDER", "AI_API_BASE_URL", key, "AI_MODEL")
    out = {n: os.environ.get(n, "").strip() for n in names}
    out["AI_API_KEY"] = out.pop(key)
    return out


def load_usage() -> dict:
    data = r.read_json(Path(USAGE_FILE))
    if isinstance(data, dict):
        return data
    return {"day": "", "calls": 0, "budget_usd": 0}


def save_usage(data: dict) -> None:
    p = r.ROOT / USAGE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(p, data)


def check_budget(limits: dict) -> None:
    if limits.get("extra_budget_usd", 0) <= 0:
        r.die("拒绝：预算为 0，不发起 DeepSeek 审查调用。", 2)
    if not truthy("RND_AI_REVIEW_ENABLED"):
        r.die("拒绝：RND_AI_REVIEW_ENABLED 未开启。", 2)
    cfg = ai_config()
    if not all(cfg.values()):
        r.die("拒绝：缺少进程环境中的 AI_* 配置。", 2)
    if limits.get("deepseek_real_calls") and not truthy("RND_AI_REVIEW_ALLOW_NETWORK"):
        r.die("拒绝：未允许真实网络调用。", 2)


def filtered_diff_text(root: Path) -> str:
    base = pack.base_sha(root)
    head = r.head_sha(root)
    excluded: dict[str, str] = {}
    links = pack.symlink_in_tree(root, [base, head])
    text = pack.filtered_diff(root, [f"{base}...HEAD"], links, excluded).decode("utf-8", errors="replace")
    if len(text) > MAX_INPUT_CHARS:
        text = text[:MAX_INPUT_CHARS] + "\n... [truncated]"
    return text


def call_chat(base: str, key: str, model: str, prompt: str, timeout: float) -> str:
    url = base.rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MAX_OUTPUT_TOKENS,
        "temperature": 0,
    }).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"]


def parse_conclusion(text: str) -> dict:
    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(text[start : end + 1])
    conclusion = data.get("conclusion")
    if conclusion not in ("approved", "changes_requested", "rejected"):
        r.die("拒绝：模型返回的结论字段无效。", 2)
    return data


def build_review_file(task: str, developer: str, reviewer: str, conclusion: str, notes: str) -> dict:
    root = r.ROOT
    fp = r.fingerprint(root)
    return {
        "format": "ai-media-studio-review/1",
        "task": task,
        "developer": developer,
        "reviewer": reviewer,
        "conclusion": conclusion,
        "fingerprint": fp,
        "head": r.head_sha(root),
        "notes": notes,
        "recorded_at": r.now(),
        "identity": "deepseek-stub-or-api",
        "disclaimer": "身份由调用方自报；预算为 0 时脚本拒绝。",
    }


def cmd_run(argv: list[str]) -> int:
    from progress import load_limits  # noqa: E402

    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--developer", required=True)
    parser.add_argument("--reviewer", default="deepseek-review-bot")
    parser.add_argument("--output", default="tmp/deepseek-review.json")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    limits = load_limits()
    if limits.get("extra_budget_usd", 0) <= 0:
        r.die("拒绝：extra_budget_usd 为 0。", 2)
    if not truthy("RND_AI_REVIEW_ENABLED"):
        r.die("拒绝：默认关闭。", 2)

    cfg = ai_config()
    if not all(cfg.values()):
        r.die("拒绝：缺少 AI_* 环境变量。", 2)

    usage = load_usage()
    day = r.now()[:10]
    if usage.get("day") != day:
        usage = {"day": day, "calls": 0}
    max_daily = int(limits.get("max_deepseek_calls_per_day", 3))
    if usage["calls"] >= max_daily:
        r.die("拒绝：超过每日 DeepSeek 审查次数上限。", 2)

    diff = filtered_diff_text(r.ROOT)
    prompt = (
        "你是独立审查者。只根据 diff 回复 JSON："
        '{"conclusion":"approved|changes_requested|rejected","notes":"..."}。\n\n'
        + diff
    )

    try:
        content = call_chat(cfg["AI_API_BASE_URL"], cfg["AI_API_KEY"], cfg["AI_MODEL"], prompt, args.timeout)
    except urllib.error.URLError as exc:
        r.die(f"拒绝：审查 HTTP 失败：{exc.reason}", 2)
    except TimeoutError:
        r.die("拒绝：审查调用超时。", 2)

    try:
        parsed = parse_conclusion(content)
    except (json.JSONDecodeError, KeyError, ValueError):
        r.die("拒绝：模型返回格式无效。", 2)
    record = build_review_file(
        args.task,
        args.developer,
        args.reviewer,
        parsed["conclusion"],
        str(parsed.get("notes", "")),
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(out, record)
    r.write_json(r.ROOT / "docs/rnd/REVIEW_SNAPSHOT.json", record)
    usage["calls"] += 1
    save_usage(usage)
    print(f"written: {out}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "run":
        r.die("usage: deepseek_review.py run --task ID --developer NAME ...", 2)
    return cmd_run(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))