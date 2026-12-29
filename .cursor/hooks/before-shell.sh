#!/usr/bin/env bash
# Dispatch the shell hook to the Python 3.12 policy. Fails closed.
if [[ -x /opt/homebrew/bin/python3.12 ]]; then
  PY=/opt/homebrew/bin/python3.12
elif command -v python3.12 >/dev/null 2>&1; then
  PY="$(command -v python3.12)"
else
  printf '%s\n' '{"permission":"deny","user_message":"Python 3.12 is required by repository hooks."}'
  exit 0
fi
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
exec "$PY" -I -B "$DIR/scripts/rnd/lib/hook_policy.py" shell
