#!/usr/bin/env bash
# Coordinator handoff: register Cloud Agent lifecycle, collect results, suggest next step.
# Never creates Cloud Agents. Never calls the Cursor platform agent-creation API. Never resumes.
# paused: plan/next exit 3; write subcommands refuse and do not write rnd-state.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/rnd/common.sh"
PY="$(rnd_python)"
exec "$PY" -B "$ROOT/scripts/rnd/lib/agent_handoff.py" "$@"
