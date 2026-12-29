#!/usr/bin/env bash
# Prepare an isolated worktree. Never copies .env and never migrates the studio database.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
if [[ -f "$ROOT/scripts/rnd/common.sh" ]]; then
  source "$ROOT/scripts/rnd/common.sh"
else
  echo "setup-worktree must run from the worktree root" >&2
  exit 1
fi

PY="$(rnd_python)"
if [[ ! -x "$ROOT/apps/api/.venv/bin/python" ]]; then
  "$PY" -m venv "$ROOT/apps/api/.venv"
fi
(cd "$ROOT/apps/api" && .venv/bin/python -m pip install -e ".[dev]")

if [[ -f "$ROOT/apps/web/package-lock.json" ]]; then
  (cd "$ROOT/apps/web" && npm ci)
fi

echo "Worktree setup complete. .env was not copied. Studio database was not migrated."
