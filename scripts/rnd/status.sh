#!/usr/bin/env bash
# Print repository and shared R&D status. Does not read .env.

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
echo "=== CONTROL AND TASKS (shared rnd-state) ==="
if ! bash "$ROOT/scripts/rnd/rnd-state.sh" show; then
  echo "拒绝：共享状态不可读。" >&2
  exit 2
fi
echo
if [[ -f "$ROOT/docs/rnd/CONTROL.md" ]]; then
  echo "=== CONTROL.md (notes) ==="
  sed -n '1,20p' "$ROOT/docs/rnd/CONTROL.md"
  echo
fi
if [[ -f "$ROOT/docs/rnd/TASK_LEDGER.md" ]]; then
  echo "=== TASK_LEDGER.md (mirror, not authoritative) ==="
  sed -n '1,60p' "$ROOT/docs/rnd/TASK_LEDGER.md"
fi
echo
echo "=== CHECKS / REVIEW ==="
rnd_lib checks fingerprint | sed 's/^/fingerprint: /'
rnd_lib status
if "$ROOT/scripts/rnd/next-task.sh"; then :; else echo "next-task exit: $?"; fi
