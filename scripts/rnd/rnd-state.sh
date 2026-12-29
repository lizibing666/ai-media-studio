#!/usr/bin/env bash
# Show shared rnd-state JSON. Usage: scripts/rnd/rnd-state.sh show

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/rnd_state.py" "$@"
