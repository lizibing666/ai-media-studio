#!/usr/bin/env bash
# Record or verify an independent review. Usage: record-review.sh record|export|import|verify|fingerprint
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/review.py" "$@"
