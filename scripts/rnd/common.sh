#!/usr/bin/env bash
# Shared helpers for the AI R&D scripts. Never print secret values.

set -euo pipefail

rnd_repo_root() {
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  printf '%s\n' "$here"
}

rnd_python() {
  if [[ -x /opt/homebrew/bin/python3.12 ]]; then
    printf '%s\n' /opt/homebrew/bin/python3.12
    return 0
  fi
  if command -v python3.12 >/dev/null 2>&1; then
    command -v python3.12
    return 0
  fi
  echo "Python 3.12 was not found. On macOS use /opt/homebrew/bin/python3.12." >&2
  return 1
}

rnd_api_python() {
  local root
  root="$(rnd_repo_root)"
  if [[ -x "$root/apps/api/.venv/bin/python" ]]; then
    printf '%s\n' "$root/apps/api/.venv/bin/python"
    return 0
  fi
  return 1
}

rnd_now_shanghai() {
  TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S Asia/Shanghai'
}

rnd_is_secret_path() {
  local path="$1"
  local base
  base="$(basename "$path")"
  case "$base" in
    .env|.env.*|*.pem|*.p12|*.key|id_rsa|id_ed25519)
      [[ "$base" == ".env.example" ]] && return 1
      return 0
      ;;
  esac
  case "$path" in
    */.env|*/.env.*|*/storage/assets/*|*/storage/audio/*|*/storage/videos/*|*/storage/covers/*|*/storage/projects/*)
      [[ "$base" == ".env.example" || "$base" == ".gitkeep" ]] && return 1
      return 0
      ;;
  esac
  return 1
}
