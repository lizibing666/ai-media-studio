#!/usr/bin/env bash
# After a Cloud Agent restart: recover control and review from origin/rnd-state.
# Does not read .env. Does not write shared state.
# Usage: scripts/rnd/bootstrap-from-git.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

echo "time: $(rnd_now_shanghai)"
echo "branch: $(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
echo "head: $(git -C "$ROOT" rev-parse HEAD)"
echo
echo "=== Shared rnd-state (authoritative tasks and control) ==="
if ! bash "$ROOT/scripts/rnd/rnd-state.sh" show; then
  echo "拒绝：共享状态不可读。" >&2
  exit 2
fi
echo
echo "=== TASK_LEDGER.md (mirror, not authoritative) ==="
echo "任务状态和授权以 origin/rnd-state 为准。"
echo
echo "=== Progress boot ==="
set +e
bash "$ROOT/scripts/rnd/progress.sh" boot
boot_ec=$?
set -e
echo "boot_exit: $boot_ec"
echo
echo "=== Next steps ==="
echo "流程唯一来源: docs/rnd/LOOP.md"
echo "1. Linux Cloud: scripts/rnd/cloud-bootstrap.sh"
echo "2. scripts/rnd/status.sh"
echo "3. scripts/rnd/dispatch-plan.sh"
echo "4. scripts/rnd/dispatch.sh once"
echo "5. 审查恢复: scripts/rnd/progress.sh recover-review"
