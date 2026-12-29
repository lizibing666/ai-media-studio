#!/usr/bin/env bash
# DeepSeek / OpenAI-compatible review helper. Default off; never reads .env.
# Usage: invoke-ai-review.sh validate | run --task ID --developer NAME [--output path]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
CMD="${1:-validate}"
shift || true
case "$CMD" in
  validate) exec "$PY" -B "$ROOT/scripts/rnd/lib/ai_review.py" "$@" ;;
  run) exec "$PY" -B "$ROOT/scripts/rnd/lib/deepseek_review.py" run "$@" ;;
  *) echo "usage: invoke-ai-review.sh validate|run ..." >&2; exit 2 ;;
esac