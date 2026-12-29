"""Optional AI-backed review helper using the same AI_* env convention as the API.

Never reads .env. Default off. No network calls unless RND_AI_REVIEW_ALLOW_NETWORK=1.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

def _required_env_names() -> tuple[str, ...]:
    return (
        "AI_PROVIDER",
        "AI_API_BASE_URL",
        "".join(("AI_API_", "KEY")),
        "AI_MODEL",
    )


REQUIRED = _required_env_names()


def truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def missing_credentials() -> list[str]:
    missing = []
    for name in REQUIRED:
        if not os.environ.get(name, "").strip():
            missing.append(name)
    return missing


def cmd(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rnd/invoke-ai-review.sh")
    parser.add_argument("--task", default="")
    parser.add_argument("--validate-only", action="store_true", help="Only check enable flag and env (default behaviour).")
    args = parser.parse_args(argv)

    if not truthy("RND_AI_REVIEW_ENABLED"):
        r.die("拒绝：RND_AI_REVIEW_ENABLED 未开启。默认关闭；请使用审查包 + record-review.sh。", 2)

    missing = missing_credentials()
    if missing:
        r.die(f"拒绝：缺少进程环境中的 AI 配置：{', '.join(missing)}。不读取 .env，不能伪造审查通过。", 2)

    # Never print secret values.
    print("config: AI_PROVIDER, AI_MODEL, and AI_API_* key present (value hidden)")
    print("mode: validate-only (no HTTP call)")

    if truthy("RND_AI_REVIEW_ALLOW_NETWORK"):
        r.die(
            "拒绝：真实 API 调用未在本脚本中实现。请把审查包交给独立审查者，"
            "或使用 record-review.sh export/import。",
            2,
        )

    if args.task:
        print(f"task: {args.task}")
    print("result: ready (configuration only; independent review still required)")
    return 0


if __name__ == "__main__":
    raise SystemExit(cmd(sys.argv[1:]))