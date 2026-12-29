#!/usr/bin/env bash
# PR create/update, CI monitor, and post-gate merge steps. Does not bypass prepare-pr.sh.
# Usage:
#   pr-pipeline.sh prepare --task ID
#   pr-pipeline.sh create-or-update [--title T] [--body-file F]
#   pr-pipeline.sh monitor-ci [--branch B] [--pr N]
#   pr-pipeline.sh merge-if-ready [--pr N] [--dry-run]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/pr_pipeline.py" "$@"