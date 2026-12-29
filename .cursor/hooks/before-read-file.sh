#!/usr/bin/env bash
# Block reading local secret files.

set -euo pipefail

INPUT="$(cat)"
PATH_VALUE="$(printf '%s' "$INPUT" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("file_path",""))')"
BASE="$(basename "$PATH_VALUE")"

deny() {
  python3 -c 'import json,sys; print(json.dumps({"permission":"deny","user_message":sys.argv[1]}))' "$1"
  exit 0
}

case "$BASE" in
  .env|.env.local|.env.production)
    deny "禁止读取本地 .env。只允许查看 .env.example。"
    ;;
esac

case "$PATH_VALUE" in
  */.env|*/.env.local|*/.env.production)
    deny "禁止读取本地 .env。只允许查看 .env.example。"
    ;;
esac

printf '%s\n' '{"permission":"allow"}'
