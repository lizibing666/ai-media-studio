#!/usr/bin/env bash
# Shared helpers for the AI R&D scripts. Never print secret values.
# Compatible with macOS bash 3.2.

rnd_repo_root() {
  (cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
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

# Replace provider and workflow settings that could otherwise be read from the
# local .env. Values equal the defaults in apps/api/app/core/config.py.
rnd_mask_test_env() {
  local name
  for name in AI_PROVIDER AI_API_BASE_URL AI_API_KEY AI_MODEL \
    IMAGE_PROVIDER IMAGE_API_BASE_URL IMAGE_API_KEY IMAGE_MODEL \
    TTS_PROVIDER TTS_API_BASE_URL TTS_API_KEY TTS_MODEL TTS_SPEAKER \
    DEEPSEEK_API_KEY OPENAI_API_KEY DASHSCOPE_API_KEY N8N_ENCRYPTION_KEY; do
    export "$name="
  done
  export AI_DEEPSEEK_THINKING=disabled
  export WORKFLOW_LEASE_MODE_ENABLED=false
  export WORKFLOW_REAPER_ENABLED=false
  export WORKFLOW_LEASE_TTL_SECONDS=120
  export WORKFLOW_HEARTBEAT_INTERVAL_SECONDS=30
  export WORKFLOW_REAPER_INTERVAL_SECONDS=15
  export WORKFLOW_LEASE_MARGIN_SECONDS=10
  export WORKFLOW_EXECUTION_LIMIT_SECONDS=3600
  export APP_NAME="AI Media Studio"
  export SERVICE_NAME=ai-media-studio-api
  export API_PREFIX=/api/v1
  export CORS_ORIGINS='["http://127.0.0.1:5173","http://localhost:5173","http://127.0.0.1:5174","http://localhost:5174"]'
  export PROMPT_ROOT="$(rnd_repo_root)/prompts"
  export ASSET_UPLOAD_MAX_BYTES=8388608
  export VITE_API_BASE_URL=http://127.0.0.1:8000
  for name in PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGSERVICE PGSERVICEFILE PGPASSFILE; do
    unset "$name"
  done
}

rnd_extend_path() {
  if [[ "$(uname -s)" == "Darwin" ]]; then
    export PATH="$HOME/.local/bin:$PATH"
  fi
}

# Prefer plain docker; on Cursor Cloud the agent user may need sudo for the socket.
rnd_docker() {
  if docker info >/dev/null 2>&1; then
    docker "$@"
    return $?
  fi
  if command -v sudo >/dev/null 2>&1 && sudo docker info >/dev/null 2>&1; then
    sudo docker "$@"
    return $?
  fi
  echo "docker is required but not usable (socket permission or daemon down)" >&2
  return 1
}

# Run a module from scripts/rnd/lib with Python 3.12.
rnd_lib() {
  local module="$1" py root
  shift
  py="$(rnd_python)" || return 1
  root="$(rnd_repo_root)"
  PYTHONDONTWRITEBYTECODE=1 "$py" -B "$root/scripts/rnd/lib/$module.py" "$@"
}
