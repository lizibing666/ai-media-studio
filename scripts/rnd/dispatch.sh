#!/usr/bin/env bash
# Coordinator dispatch: resume interrupted work or select next task under limits.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/dispatch.py" "$@"