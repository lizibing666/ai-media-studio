#!/usr/bin/env bash
# Maintain docs/rnd ledgers. Usage: ledger.sh task-status|add-task|add-issue|update-issue|add-decision|refresh-status|delivery-report|next-task
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/ledger.py" "$@"
