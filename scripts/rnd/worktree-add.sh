#!/usr/bin/env bash
# Create a git worktree for isolated agent work.
# Usage: scripts/rnd/worktree-add.sh <branch-name> [start-point]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BRANCH="${1:-}"
START="${2:-origin/main}"
if [[ -z "$BRANCH" ]]; then
  echo "usage: scripts/rnd/worktree-add.sh <branch-name> [start-point]" >&2
  exit 1
fi

PARENT="$(dirname "$ROOT")"
SAFE_NAME="${BRANCH//\//-}"
DEST="$PARENT/${SAFE_NAME}-worktree"

git -C "$ROOT" fetch origin main
if git -C "$ROOT" show-ref --verify --quiet "refs/heads/$BRANCH"; then
  git -C "$ROOT" worktree add "$DEST" "$BRANCH"
else
  git -C "$ROOT" worktree add -b "$BRANCH" "$DEST" "$START"
fi

(cd "$DEST" && bash scripts/rnd/setup-worktree.sh)
echo "$DEST"
