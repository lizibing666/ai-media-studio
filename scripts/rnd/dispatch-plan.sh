#!/usr/bin/env bash
# Coordinator Cloud Agent dispatch plan. Read-only: never creates agents, never resumes, never writes rnd-state.
# paused: exit 3 refuse. running: print plan only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/dispatch_plan.py" "$@"
