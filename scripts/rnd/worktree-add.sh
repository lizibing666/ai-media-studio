#!/usr/bin/env bash
# Create a new-branch worktree. Usage: worktree-add.sh <branch> --owner NAME --paths a,b [--start REF]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/worktree.py" add "$@"
