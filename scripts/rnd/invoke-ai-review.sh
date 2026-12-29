#!/usr/bin/env bash
# Optional DeepSeek / OpenAI-compatible independent review helper.
# Default: disabled. Never reads .env. Keys only from process environment.
# Does not call paid APIs unless RND_AI_REVIEW_ALLOW_NETWORK=1 (not set in CI or Cloud Agents).
# Usage: invoke-ai-review.sh [--task ID] [--validate-only]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/ai_review.py" "$@"