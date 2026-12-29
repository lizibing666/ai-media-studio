#!/usr/bin/env bash
# Pull shared rnd-state branch into local PROGRESS / REVIEW_SNAPSHOT mirrors.
# Usage: scripts/rnd/rnd-state.sh pull

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
rnd_python "$ROOT/scripts/rnd/lib/rnd_state.py" "$@"