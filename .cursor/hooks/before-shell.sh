#!/usr/bin/env bash
# Deny destructive git, secret printing, studio-database, and paid-provider commands.

set -euo pipefail

INPUT="$(cat)"
COMMAND="$(printf '%s' "$INPUT" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("command",""))')"

deny() {
  python3 -c 'import json,sys; print(json.dumps({"permission":"deny","user_message":sys.argv[1],"agent_message":sys.argv[1]}))' "$1"
  exit 0
}

allow() {
  printf '%s\n' '{"permission":"allow"}'
  exit 0
}

lower="$(printf '%s' "$COMMAND" | tr '[:upper:]' '[:lower:]')"

case "$lower" in
  *"git push --force"*|*"git push -f"*|*"git push --force-with-lease"*)
    deny "禁止 force push。"
    ;;
  *"git reset --hard"*|*"git clean "*|*"git stash"*)
    deny "禁止 reset、clean 或 stash，以免丢失已有修改。"
    ;;
  *"gh pr merge"*|*"git merge "* )
    deny "禁止自动合并。合并只能由项目所有者执行。"
    ;;
  *"docker compose down -v"*|*"docker-compose down -v"*)
    deny "禁止删除 Compose 数据卷。"
    ;;
  *"cat .env"*|*"cat ./.env"*|*"less .env"*|*"printenv"* )
    deny "禁止读取或打印 .env 与环境密钥。"
    ;;
esac

if printf '%s' "$COMMAND" | grep -Eqi 'alembic[[:space:]]+(upgrade|downgrade)'; then
  if printf '%s' "$COMMAND" | grep -Eq '127\.0\.0\.1:5432|localhost:5432|ai_media_studio'; then
    deny "禁止对工作室正式库执行迁移。"
  fi
fi

if printf '%s' "$COMMAND" | grep -Eqi 'api\.deepseek\.com|ark\.cn-beijing\.volces\.com|openspeech\.bytedance\.com'; then
  deny "禁止擅自调用真实付费模型或语音接口。"
fi

allow
