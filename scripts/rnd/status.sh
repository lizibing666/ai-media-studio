#!/usr/bin/env bash
# Print repository and R&D ledger status. Does not read .env.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

echo "time: $(rnd_now_shanghai)"
echo "branch: $(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
echo "head: $(git -C "$ROOT" rev-parse HEAD)"
echo
git -C "$ROOT" status --short --branch
echo
if [[ -f "$ROOT/docs/rnd/CONTROL.md" ]]; then
  echo "=== CONTROL ==="
  sed -n '1,40p' "$ROOT/docs/rnd/CONTROL.md"
  echo
fi
if [[ -f "$ROOT/docs/rnd/TASK_LEDGER.md" ]]; then
  echo "=== TASK_LEDGER (head) ==="
  sed -n '1,60p' "$ROOT/docs/rnd/TASK_LEDGER.md"
fi
echo
echo "=== CHECKS / REVIEW ==="
rnd_lib checks fingerprint | sed 's/^/fingerprint: /'
rnd_lib status
if "$ROOT/scripts/rnd/next-task.sh"; then :; else echo "next-task exit: $?"; fi
