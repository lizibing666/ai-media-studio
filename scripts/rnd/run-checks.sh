#!/usr/bin/env bash
# Run local quality checks and write logs. Does not call paid APIs.
# Usage: scripts/rnd/run-checks.sh [--backend] [--frontend] [--rnd] [--all]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
rnd_extend_path

RUN_BACKEND=0
RUN_FRONTEND=0
RUN_RND=0
if [[ $# -eq 0 ]]; then
  RUN_BACKEND=1; RUN_FRONTEND=1; RUN_RND=1
fi
for arg in "$@"; do
  case "$arg" in
    --backend) RUN_BACKEND=1 ;;
    --frontend) RUN_FRONTEND=1 ;;
    --rnd) RUN_RND=1 ;;
    --all) RUN_BACKEND=1; RUN_FRONTEND=1; RUN_RND=1 ;;
    *) echo "unknown argument: $arg" >&2; exit 1 ;;
  esac
done

SCOPE=""
[[ "$RUN_BACKEND$RUN_FRONTEND$RUN_RND" == "111" ]] && SCOPE=all || true
if [[ -z "$SCOPE" ]]; then
  [[ $RUN_BACKEND -eq 1 ]] && SCOPE="${SCOPE}backend," || true
  [[ $RUN_FRONTEND -eq 1 ]] && SCOPE="${SCOPE}frontend," || true
  [[ $RUN_RND -eq 1 ]] && SCOPE="${SCOPE}rnd," || true
  SCOPE="${SCOPE%,}"
fi

rnd_mask_test_env
export NO_COLOR=1

if [[ -n "${RND_CHECKS_INJECT:-}" ]]; then
  mkdir -p "$ROOT/tmp/rnd-logs"
  "$PY" -B - "$ROOT" "$RND_CHECKS_INJECT" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
src = Path(sys.argv[2])
data = json.loads(src.read_text(encoding="utf-8"))
sys.path.insert(0, str(root / "scripts/rnd/lib"))
import rndlib as r
data["fingerprint"] = r.fingerprint(root)
data["head"] = r.head_sha(root)
data["scope"] = data.get("scope") or "all"
data["result"] = data.get("result") or "PASS"
(root / "tmp/rnd-logs").mkdir(parents=True, exist_ok=True)
(root / "tmp/rnd-logs/latest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("injected:", data["result"], data["scope"])
raise SystemExit(0 if data["result"] == "PASS" else 1)
PY
  exit $?
fi

FINGERPRINT="$("$PY" -B "$ROOT/scripts/rnd/lib/checks.py" fingerprint)"
RUN_ID="$(TZ=Asia/Shanghai date '+%Y%m%d-%H%M%S')-$$"
RUN_DIR="$ROOT/tmp/rnd-logs/$RUN_ID"
mkdir -p "$RUN_DIR"
: > "$RUN_DIR/checks.tsv"

record() {
  printf '%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" "${5:-}" >> "$RUN_DIR/checks.tsv"
  echo "$1: $2 ${5:-}"
}

# step <name> <dir> <command...>
step() {
  local name="$1" dir="$2" code=0
  shift 2
  echo "$name: running"
  (cd "$dir" && "$@") > "$RUN_DIR/$name.txt" 2>&1 || code=$?
  if [[ $code -eq 0 ]]; then
    record "$name" PASS 0 "$name.txt"
  else
    record "$name" FAIL "$code" "$name.txt" "see tmp/rnd-logs/$RUN_ID/$name.txt"
  fi
  return 0
}

if [[ $RUN_RND -eq 1 ]]; then
  step rnd "$ROOT" "$PY" -B -m unittest discover -s scripts/rnd/tests -v
fi

if [[ $RUN_BACKEND -eq 1 ]]; then
  MISSING=""
  for tool in ffmpeg ffprobe; do
    command -v "$tool" >/dev/null 2>&1 || MISSING="$MISSING $tool"
  done
  if [[ -n "$MISSING" ]]; then
    record backend-prereq FAIL 1 "" "missing:$MISSING"
  elif ! API_PY="$(rnd_api_python)"; then
    record backend FAIL 1 "" "apps/api/.venv is missing"
  elif ! command -v docker >/dev/null 2>&1; then
    record backend FAIL 1 "" "docker is required for isolated PostgreSQL tests"
  else
    record backend-prereq PASS 0 "" "ffmpeg and ffprobe found"
    step backend "$ROOT" "$ROOT/scripts/rnd/with-isolated-test-db.sh" --cwd apps/api -- "$API_PY" -m pytest -rfE
  fi
fi

if [[ $RUN_FRONTEND -eq 1 ]]; then
  WEB="$ROOT/apps/web"
  if [[ ! -d "$WEB/node_modules" ]]; then
    step npm-ci "$WEB" npm ci
  fi
  if [[ -d "$WEB/node_modules" ]]; then
    step vitest "$WEB" npm test
    step typecheck "$WEB" "$WEB/node_modules/.bin/vue-tsc" -b
    step build "$WEB" "$WEB/node_modules/.bin/vite" build
  else
    record frontend FAIL 1 "" "apps/web/node_modules is missing"
  fi
fi

echo "log_dir: tmp/rnd-logs/$RUN_ID"
echo "latest: tmp/rnd-logs/latest.json"
if "$PY" -B "$ROOT/scripts/rnd/lib/checks.py" finalize "$RUN_ID" "$SCOPE" "$FINGERPRINT"; then
  echo "result: PASS"
else
  echo "result: FAIL"
  cat "$RUN_DIR/failures.txt"
  exit 1
fi
