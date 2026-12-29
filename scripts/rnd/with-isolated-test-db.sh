#!/usr/bin/env bash
# Start a throwaway PostgreSQL for tests, export DATABASE_URL, run a command, then clean up.
# Never binds 5432 and never reads the studio .env.
# Usage: scripts/rnd/with-isolated-test-db.sh -- command [args...]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

if [[ "${1:-}" == "--" ]]; then
  shift
fi
if [[ $# -eq 0 ]]; then
  echo "usage: scripts/rnd/with-isolated-test-db.sh -- command [args...]" >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required for the isolated test database" >&2
  exit 1
fi

PORT="$(python3 - <<'PY'
import socket
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
if port == 5432 or port < 1024:
    raise SystemExit("refusing privileged or studio port")
print(port)
PY
)"
NAME="ams-rnd-test-${PORT}"
DB="ams_rnd_test"
USER="ams_rnd"
PASS="ams-rnd-test-only"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run --rm -d \
  --name "$NAME" \
  -e POSTGRES_USER="$USER" \
  -e POSTGRES_PASSWORD="$PASS" \
  -e POSTGRES_DB="$DB" \
  -p "127.0.0.1:${PORT}:5432" \
  postgres:16.16-alpine3.25 >/dev/null

for _ in $(seq 1 40); do
  if docker exec "$NAME" pg_isready -U "$USER" -d "$DB" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done
docker exec "$NAME" pg_isready -U "$USER" -d "$DB" >/dev/null

export DATABASE_URL="postgresql+psycopg://${USER}:${PASS}@127.0.0.1:${PORT}/${DB}"

API_PY="$ROOT/apps/api/.venv/bin/python"
if [[ ! -x "$API_PY" ]]; then
  echo "apps/api/.venv is missing" >&2
  exit 1
fi

(
  cd "$ROOT/apps/api"
  "$API_PY" -m alembic upgrade head
  "$API_PY" -m app.cli.init_workspace
)

"$@"
