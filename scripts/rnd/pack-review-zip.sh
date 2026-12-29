#!/usr/bin/env bash
# Build a filtered review ZIP. Usage: pack-review-zip.sh [--prepare] [--task ID] [--name NAME] [output-dir]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/pack.py" "$@"
