#!/usr/bin/env bash
# Independent read-only coordinator inspection.
# Never writes rnd-state, never dispatches, never executes boot or bootstrap.
# paused: exit 0 with a status report. Scheduling refuse is reported, not executed.
# Usage: scripts/rnd/inspect.sh [--open-prs FILE]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/inspect.py" "$@"
