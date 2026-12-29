#!/usr/bin/env bash
# Start a throwaway PostgreSQL for tests, export DATABASE_URL, run a command, then clean up.
# Never binds 5432 and never reads the studio .env.
# Usage: scripts/rnd/with-isolated-test-db.sh [--cwd <repo-relative-dir>] -- command [args...]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

WORKDIR="$PWD"
if [[ "${1:-}" == "--cwd" ]]; then
  [[ -n "${2:-}" ]] || { echo "--cwd needs a directory" >&2; exit 1; }
  WORKDIR="$(cd "$ROOT/$2" && pwd)"
  case "$WORKDIR/" in
    "$ROOT"/*) ;;
    *) echo "--cwd must stay inside the repository" >&2; exit 1 ;;
  esac
  shift 2
fi
if [[ "${1:-}" == "--" ]]; then
  shift
fi
if [[ $# -eq 0 ]]; then
  echo "usage: scripts/rnd/with-isolated-test-db.sh [--cwd dir] -- command [args...]" >&2
  exit 1
fi

PY="$(rnd_python)"
if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required for the isolated test database" >&2
  exit 1
fi
API_PY="$ROOT/apps/api/.venv/bin/python"
if [[ ! -x "$API_PY" ]]; then
  echo "apps/api/.venv is missing" >&2
  exit 1
fi
"$API_PY" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' || {
  echo "apps/api/.venv must use Python 3.12" >&2
  exit 1
}

PORT="$("$PY" - <<'PYCODE'
import socket
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
if port == 5432 or port < 1024:
    raise SystemExit("refusing privileged or studio port")
print(port)
PYCODE
)"
NAME="ams-rnd-test-${PORT}"
DB="ams_rnd_test"
DBUSER="ams_rnd"
DBPASS="ams-rnd-test-only"

cleanup() {
  rnd_docker rm -f "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

rnd_docker run --rm -d \
  --name "$NAME" \
  -e POSTGRES_USER="$DBUSER" \
  -e POSTGRES_PASSWORD="$DBPASS" \
  -e POSTGRES_DB="$DB" \
  -p "127.0.0.1:${PORT}:5432" \
  postgres:16.16-alpine3.25 >/dev/null

rnd_extend_path
rnd_mask_test_env
export DATABASE_URL="postgresql+psycopg://${DBUSER}:${DBPASS}@127.0.0.1:${PORT}/${DB}"

# The image's init phase only listens on a Unix socket. Wait for TCP and a real query.
"$API_PY" - <<'PYCODE'
import os, sys, time
import psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
deadline = time.monotonic() + 60
last = None
while time.monotonic() < deadline:
    try:
        with psycopg.connect(url, connect_timeout=2) as conn:
            conn.execute("select 1").fetchone()
        sys.exit(0)
    except psycopg.Error as exc:
        last = type(exc).__name__
        time.sleep(0.5)
sys.exit(f"isolated test database did not become ready over TCP: {last}")
PYCODE

(
  cd "$ROOT/apps/api"
  "$API_PY" -m alembic upgrade head
  "$API_PY" -m app.cli.init_workspace
)

cd "$WORKDIR"
"$@"
