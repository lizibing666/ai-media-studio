#!/usr/bin/env bash
# Control shared rnd-state. Usage:
#   set-control.sh init-paused --owner-authorization <text> [reason]
#   set-control.sh pause [reason]
#   set-control.sh resume --owner-authorization <text> [reason]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/ledger.py" control "$@"
