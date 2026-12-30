#!/usr/bin/env bash
# Read-only coordinator inspection. Never writes rnd-state, never dispatches.
# paused: exit 0 with a status report. Does not treat boot/bootstrap exit 3 as success.
# Usage: scripts/rnd/inspect.sh [--open-prs FILE]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/inspect.py" "$@"
