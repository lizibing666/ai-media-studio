"""DeepSeek independent review (stub injectable in tests only)."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402

API_HOST = "https://api.deepseek.com"
MAX_INPUT_CHARS = 120_000
MAX_OUTPUT_TOKENS = 2048
MAX_TIMEOUT = 120.0
EST_COST_PER_CALL_USD = 0.01


def truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def ai_config() -> dict[str, str]:
    key_name = "".join(("AI_API_", "KEY"))
    return {
        "AI_PROVIDER": os.environ.get("AI_PROVIDER", "").strip(),
        "AI_API_BASE_URL": os.environ.get("AI_API_BASE_URL", "").strip(),
        "AI_API_KEY": os.environ.get(key_name, "").strip(),
        "AI_MODEL": os.environ.get("AI_MODEL", "").strip(),
    }


def _validate_endpoint(cfg: dict) -> None:
    if os.environ.get("RND_DEEPSEEK_TEST_INJECT") == "1":
        parsed = urlparse(cfg["AI_API_BASE_URL"])
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "http" or host not in ("127.0.0.1", "localhost"):
            r.die("拒绝：测试注入只允许 http://127.0.0.1 或 localhost。", 2)
        return
    if cfg["AI_PROVIDER"] != "deepseek":
        r.die("拒绝：AI_PROVIDER 必须是 deepseek。", 2)
    if cfg["AI_API_BASE_URL"].rstrip("/") != API_HOST:
        r.die("拒绝：真实调用仅允许 https://api.deepseek.com。", 2)


def _scan_or_die(text: str, where: str) -> None:
    hits = r.scan_text(text)
    if hits:
        r.die(f"拒绝：{where} 内容扫描命中 {hits[0][1]}。", 2)


def _open_url(req: urllib.request.Request, timeout: float):
    if os.environ.get("RND_DEEPSEEK_TEST_INJECT") == "1":
        return urllib.request.urlopen(req, timeout=timeout)

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ARG002
            return None

    opener = urllib.request.build_opener(NoRedirect)
    return opener.open(req, timeout=timeout)


def filtered_diff_text(root: Path) -> tuple[str, bool]:
    base = pack.base_sha(root)
    head = r.head_sha(root)
    excluded: dict[str, str] = {}
    links = pack.symlink_in_tree(root, [base, head])
    text = pack.filtered_diff(root, [f"{base}...HEAD"], links, excluded).decode("utf-8", errors="replace")
    truncated = len(text) > MAX_INPUT_CHARS
    if truncated:
        text = text[:MAX_INPUT_CHARS] + "\n... [truncated]"
    return text, truncated


def _parse_body(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("body")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("choices")
    msg = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(msg, dict):
        raise ValueError("message")
    content = msg.get("content")
    if not isinstance(content, str):
        raise ValueError("content")
    text = content.strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("json")
    concl = parsed.get("conclusion")
    if not isinstance(concl, str) or concl not in ("approved", "changes_requested", "rejected"):
        raise ValueError("conclusion")
    return parsed


def _budget(limits: dict) -> float:
    raw = limits.get("extra_budget_usd", 0)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        r.die("拒绝：extra_budget_usd 不是有效数字。", 2)
    if not math.isfinite(value):
        r.die("拒绝：extra_budget_usd 必须是有限数字。", 2)
    return value


def _check_limits(limits: dict) -> None:
    if _budget(limits) <= 0:
        r.die("拒绝：extra_budget_usd 为 0。", 2)
    if not truthy("RND_AI_REVIEW_ENABLED"):
        r.die("拒绝：RND_AI_REVIEW_ENABLED 未开启。", 2)
    if not limits.get("deepseek_real_calls") and os.environ.get("RND_DEEPSEEK_TEST_INJECT") != "1":
        r.die("拒绝：deepseek_real_calls 未开启。", 2)
    if limits.get("deepseek_real_calls") and not truthy("RND_AI_REVIEW_ALLOW_NETWORK"):
        if os.environ.get("RND_DEEPSEEK_TEST_INJECT") != "1":
            r.die("拒绝：未设置 RND_AI_REVIEW_ALLOW_NETWORK。", 2)


def _usage_from_state(state: dict) -> dict:
    usage = state.get("usage") or {}
    day = r.now()[:10]
    if usage.get("day") != day:
        return {"day": day, "calls": 0, "spent_usd": float(usage.get("spent_usd") or 0)}
    return {
        "day": day,
        "calls": int(usage.get("calls") or 0),
        "spent_usd": float(usage.get("spent_usd") or 0),
    }


def _reserve_usage(state: dict, limits: dict) -> dict:
    usage = _usage_from_state(state)
    try:
        max_daily = int(limits.get("max_deepseek_calls_per_day", 0))
    except (TypeError, ValueError):
        r.die("拒绝：max_deepseek_calls_per_day 无效。", 2)
    if max_daily <= 0:
        r.die("拒绝：max_deepseek_calls_per_day 为 0。", 2)
    if usage["calls"] >= max_daily:
        r.die("拒绝：超过每日 DeepSeek 审查次数上限。", 2)
    budget = _budget(limits)
    if usage["spent_usd"] + EST_COST_PER_CALL_USD > budget:
        r.die("拒绝：DeepSeek 预算不足。", 2)
    usage["calls"] += 1
    usage["spent_usd"] = round(usage["spent_usd"] + EST_COST_PER_CALL_USD, 4)
    state["usage"] = usage
    return state


def _resolve_output(root: Path, raw: str) -> Path:
    out = Path(raw).expanduser()
    if not out.is_absolute():
        out = root / out
    resolved = out.resolve()
    allowed = (root / "tmp").resolve()
    if resolved != allowed and allowed not in resolved.parents:
        r.die("拒绝：输出路径必须在 tmp/ 下。", 2)
    return resolved


def cmd_run(argv: list[str]) -> int:
    from progress import load_limits  # noqa: E402

    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--developer", required=True)
    parser.add_argument("--reviewer", default="deepseek-review-bot")
    parser.add_argument("--output", default="tmp/deepseek-review.json")
    parser.add_argument("--timeout", default="30")
    args = parser.parse_args(argv)

    try:
        timeout = float(args.timeout)
    except (TypeError, ValueError):
        r.die("拒绝：--timeout 必须是数字。", 2)
    if not math.isfinite(timeout) or timeout <= 0 or timeout > MAX_TIMEOUT:
        r.die("拒绝：--timeout 必须在 (0, 120]。", 2)
    args.timeout = timeout

    root = r.ROOT
    out = _resolve_output(root, args.output)

    limits = load_limits()
    _check_limits(limits)
    cfg = ai_config()
    if not all(cfg.values()):
        r.die("拒绝：缺少 AI_* 环境变量。", 2)
    _validate_endpoint(cfg)

    diff, truncated = filtered_diff_text(root)
    _scan_or_die(diff, "diff")

    def _reserve_editor(s, rev):
        s = dict(s)
        _reserve_usage(s, limits)
        return s, rev

    rnd_state.mutate(root, _reserve_editor)

    prompt = (
        f"任务 {args.task}。只根据 diff 回复 JSON："
        '{"conclusion":"approved|changes_requested|rejected","notes":"..."}。\n\n'
        + diff
    )
    url = cfg["AI_API_BASE_URL"].rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": cfg["AI_MODEL"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MAX_OUTPUT_TOKENS,
        "temperature": 0,
    }).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {cfg['AI_API_KEY']}"},
        method="POST",
    )
    try:
        with _open_url(req, args.timeout) as resp:
            payload = json.loads(resp.read().decode())
        parsed = _parse_body(payload)
    except urllib.error.HTTPError:
        r.die("拒绝：DeepSeek HTTP 错误。", 2)
    except urllib.error.URLError:
        r.die("拒绝：DeepSeek 网络错误。", 2)
    except TimeoutError:
        r.die("拒绝：DeepSeek 调用超时。", 2)
    except (ValueError, json.JSONDecodeError, KeyError, TypeError, OSError):
        r.die("拒绝：DeepSeek 返回格式无效。", 2)

    if truncated and parsed.get("conclusion") == "approved":
        parsed["conclusion"] = "changes_requested"
        parsed["notes"] = "diff 已截断，不得 approved。" + str(parsed.get("notes", ""))

    notes = r.redact_text(str(parsed.get("notes", "")), (cfg["AI_API_KEY"],))
    _scan_or_die(notes, "审查输出")
    record = {
        "format": "ai-media-studio-review/1",
        "task": args.task,
        "developer": args.developer.strip(),
        "reviewer": args.reviewer.strip(),
        "conclusion": parsed["conclusion"],
        "fingerprint": r.fingerprint(root),
        "head": r.head_sha(root),
        "notes": notes,
        "recorded_at": r.now(),
        "identity": "deepseek",
        "disclaimer": "DeepSeek 辅助；须 import 校验。",
    }

    out.parent.mkdir(parents=True, exist_ok=True)
    r.write_json(out, record)
    rnd_state.mutate(root, lambda s, _rev: (s, record))
    print(f"written: {out}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "run":
        r.die("usage: deepseek_review.py run ...", 2)
    try:
        return cmd_run(argv[1:])
    except SystemExit as exc:
        if exc.code not in (0, 2):
            r.die("拒绝：DeepSeek 审查异常。", 2)
        raise
    except Exception:
        r.die("拒绝：DeepSeek 审查异常。", 2)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
