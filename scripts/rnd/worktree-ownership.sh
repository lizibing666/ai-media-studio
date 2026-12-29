#!/usr/bin/env bash
# List or check worktree file ownership. Usage: worktree-ownership.sh [--check]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/worktree.py" check "$@"
