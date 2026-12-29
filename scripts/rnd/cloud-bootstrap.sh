#!/usr/bin/env bash
# Idempotent Cloud Linux bootstrap: system packages, Docker socket access, project deps.
# Does not read .env. Safe to run twice. Usage: scripts/rnd/cloud-bootstrap.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

log() { printf '[cloud-bootstrap] %s\n' "$*"; }

if [[ "$(uname -s)" != "Linux" ]]; then
  log "skip: not Linux ($(uname -s)); macOS should use Homebrew/Docker Desktop locally."
  exit 0
fi

START_TS=$(date +%s)
log "start: $(rnd_now_shanghai)"

install_apt() {
  local missing=()
  for pkg in python3.12-venv ffmpeg docker.io acl; do
    dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
  done
  if ((${#missing[@]})); then
    log "apt installing: ${missing[*]}"
    sudo apt-get update -qq
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${missing[@]}"
  else
    log "apt packages already present"
  fi
}

ensure_dockerd() {
  if docker info >/dev/null 2>&1 || sudo docker info >/dev/null 2>&1; then
    log "docker daemon already reachable"
    return 0
  fi
  log "starting dockerd"
  if command -v systemctl >/dev/null 2>&1; then
    sudo systemctl start docker 2>/dev/null || true
  fi
  if ! docker info >/dev/null 2>&1 && ! sudo docker info >/dev/null 2>&1; then
    sudo dockerd >/tmp/ams-dockerd.log 2>&1 &
    sleep 2
  fi
}

ensure_docker_socket_access() {
  local sock=/var/run/docker.sock
  [[ -S "$sock" ]] || { log "error: $sock missing"; return 1; }
  local user="${USER:-$(id -un)}"
  if groups "$user" 2>/dev/null | grep -qw docker; then
    log "user already in docker group"
  else
    log "adding $user to docker group (may require new login on some hosts)"
    sudo groupadd -f docker
    sudo usermod -aG docker "$user" || true
  fi
  if command -v setfacl >/dev/null 2>&1; then
    sudo setfacl -m "user:${user}:rw" "$sock" 2>/dev/null || sudo chown root:docker "$sock" 2>/dev/null || true
  else
    sudo chown root:docker "$sock" 2>/dev/null || true
  fi
}

wait_docker_user() {
  local deadline=$((SECONDS + 90))
  while (( SECONDS < deadline )); do
    if docker info >/dev/null 2>&1; then
      log "docker ready for user $USER"
      docker version --format 'engine={{.Server.Version}}' 2>/dev/null || true
      return 0
    fi
    sleep 1
  done
  log "error: docker not usable by current user after socket setup"
  return 1
}

install_apt
ensure_dockerd
ensure_docker_socket_access
wait_docker_user

MID_TS=$(date +%s)
log "system phase: $((MID_TS - START_TS))s"

log "running setup-worktree.sh"
bash "$ROOT/scripts/rnd/setup-worktree.sh"

END_TS=$(date +%s)
log "done: total $((END_TS - START_TS))s (deps $((MID_TS - START_TS))s, worktree $((END_TS - MID_TS))s)"
log "next: scripts/rnd/bootstrap-from-git.sh"