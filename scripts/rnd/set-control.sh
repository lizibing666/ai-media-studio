#!/usr/bin/env bash
# Pause or resume autonomous R&D by rewriting docs/rnd/CONTROL.md mode.
# Usage: scripts/rnd/set-control.sh pause|resume [reason]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

ACTION="${1:-}"
REASON="${2:-}"
FILE="$ROOT/docs/rnd/CONTROL.md"
if [[ "$ACTION" != "pause" && "$ACTION" != "resume" ]]; then
  echo "usage: scripts/rnd/set-control.sh pause|resume [reason]" >&2
  exit 1
fi
if [[ ! -f "$FILE" ]]; then
  echo "missing $FILE" >&2
  exit 1
fi

MODE="running"
if [[ "$ACTION" == "pause" ]]; then
  MODE="paused"
fi
NOW="$(rnd_now_shanghai)"
TMP="$(mktemp)"
awk -v mode="$MODE" -v now="$NOW" -v reason="$REASON" '
  BEGIN { done_mode=0; done_updated=0; done_reason=0 }
  /^mode:/ { print "mode: " mode; done_mode=1; next }
  /^updated:/ { print "updated: " now; done_updated=1; next }
  /^last_reason:/ {
    if (reason != "") print "last_reason: " reason
    else print
    done_reason=1
    next
  }
  { print }
  END {
    if (!done_mode) print "mode: " mode
    if (!done_updated) print "updated: " now
    if (!done_reason && reason != "") print "last_reason: " reason
  }
' "$FILE" > "$TMP"
mv "$TMP" "$FILE"
echo "CONTROL mode is now $MODE"
