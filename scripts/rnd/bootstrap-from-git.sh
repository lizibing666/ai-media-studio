#!/usr/bin/env bash
# After a Cloud Agent restart: recover task and control state from Git-backed ledgers.
# Does not read .env. tmp/rnd-state and tmp/rnd-logs are ephemeral on a fresh VM.
# Usage: scripts/rnd/bootstrap-from-git.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

echo "time: $(rnd_now_shanghai)"
echo "branch: $(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
echo "head: $(git -C "$ROOT" rev-parse HEAD)"
echo
echo "=== Git-backed state (authoritative after restart) ==="
for f in CONTROL.md TASK_LEDGER.md STATUS.md ISSUE_LEDGER.md DECISIONS.md; do
  if [[ -f "$ROOT/docs/rnd/$f" ]]; then
    echo "-- docs/rnd/$f (committed)"
  else
    echo "missing: docs/rnd/$f" >&2
  fi
done
echo
echo "=== Ephemeral (may be empty on new Cloud Agent) ==="
echo "- tmp/rnd-state/review.json — re-import with scripts/rnd/record-review.sh import"
echo "- tmp/rnd-logs/latest.json — re-run scripts/rnd/run-checks.sh --all"
echo "- tmp/review-packages/ — rebuild with pack-review-zip.sh"
echo
echo "=== Shared rnd-state ==="
bash "$ROOT/scripts/rnd/rnd-state.sh" pull
echo
echo "=== Progress boot ==="
bash "$ROOT/scripts/rnd/progress.sh" boot
echo
echo "=== Next steps ==="
echo "1. Linux Cloud: scripts/rnd/cloud-bootstrap.sh"
echo "2. scripts/rnd/status.sh"
echo "3. scripts/rnd/dispatch.sh once  # 总控调度"
echo "4. 审查恢复: scripts/rnd/progress.sh recover-review"