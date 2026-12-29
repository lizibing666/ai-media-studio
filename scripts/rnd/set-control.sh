#!/usr/bin/env bash
# Pause or resume. Usage: set-control.sh pause [reason] | resume --owner-authorization <text> [reason]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/ledger.py" control "$@"
