#!/usr/bin/env bash
# Run local quality checks and write logs. Does not call paid APIs.
# Usage: scripts/rnd/run-checks.sh [--backend] [--frontend] [--all]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

RUN_BACKEND=0
RUN_FRONTEND=0
if [[ $# -eq 0 ]]; then
  RUN_BACKEND=1
  RUN_FRONTEND=1
fi
for arg in "$@"; do
  case "$arg" in
    --backend) RUN_BACKEND=1 ;;
    --frontend) RUN_FRONTEND=1 ;;
    --all) RUN_BACKEND=1; RUN_FRONTEND=1 ;;
    *) echo "unknown argument: $arg" >&2; exit 1 ;;
  esac
done

LOG_DIR="$ROOT/tmp/rnd-logs"
mkdir -p "$LOG_DIR"
STAMP="$(TZ=Asia/Shanghai date '+%Y%m%d-%H%M%S')"
SUMMARY="$LOG_DIR/summary-${STAMP}.txt"
: > "$SUMMARY"

record() {
  printf '%s\n' "$*" | tee -a "$SUMMARY"
}

FAIL=0

if [[ "$RUN_BACKEND" -eq 1 ]]; then
  API_PY=""
  if API_PY="$(rnd_api_python)"; then
    :
  else
    record "backend: SKIP apps/api/.venv is missing"
    FAIL=1
    API_PY=""
  fi
  if [[ -n "$API_PY" ]]; then
    if ! command -v docker >/dev/null 2>&1; then
      record "backend: SKIP docker is required for isolated PostgreSQL tests"
      FAIL=1
    else
      record "backend: running pytest against an isolated throwaway database"
      if "$ROOT/scripts/rnd/with-isolated-test-db.sh" -- \
        bash -lc "cd \"$ROOT/apps/api\" && \"$API_PY\" -m pytest" \
        >"$LOG_DIR/pytest-${STAMP}.txt" 2>&1; then
        record "backend: PASS pytest"
      else
        record "backend: FAIL pytest (see tmp/rnd-logs/pytest-${STAMP}.txt)"
        FAIL=1
      fi
    fi
  fi
fi

if [[ "$RUN_FRONTEND" -eq 1 ]]; then
  if [[ ! -d "$ROOT/apps/web/node_modules" ]]; then
    record "frontend: installing npm ci"
    (cd "$ROOT/apps/web" && npm ci) >"$LOG_DIR/npm-ci-${STAMP}.txt" 2>&1 || {
      record "frontend: FAIL npm ci"
      FAIL=1
    }
  fi
  if [[ -d "$ROOT/apps/web/node_modules" ]]; then
    record "frontend: running vitest"
    if (cd "$ROOT/apps/web" && npm test) >"$LOG_DIR/vitest-${STAMP}.txt" 2>&1; then
      record "frontend: PASS vitest"
    else
      record "frontend: FAIL vitest (see tmp/rnd-logs/vitest-${STAMP}.txt)"
      FAIL=1
    fi
    record "frontend: running vue-tsc and vite build"
    if (cd "$ROOT/apps/web" && npm run build) >"$LOG_DIR/web-build-${STAMP}.txt" 2>&1; then
      record "frontend: PASS build"
    else
      record "frontend: FAIL build (see tmp/rnd-logs/web-build-${STAMP}.txt)"
      FAIL=1
    fi
  fi
fi

record "summary_log: tmp/rnd-logs/summary-${STAMP}.txt"
if [[ "$FAIL" -ne 0 ]]; then
  record "result: FAIL"
  exit 1
fi
record "result: PASS"
