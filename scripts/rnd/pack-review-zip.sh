#!/usr/bin/env bash
# Build an independent-review ZIP. Never includes .env, keys, or real media.
# Usage:
#   scripts/rnd/pack-review-zip.sh [output-dir]
# Environment:
#   RND_REVIEW_NAME   archive basename without .zip (default: rnd-review-<shortsha>)
#   RND_REVIEW_NOTE   optional one-line note written into MANIFEST.md

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/rnd/common.sh
source "$ROOT/scripts/rnd/common.sh"

OUT_DIR="${1:-$ROOT/tmp/review-packages}"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

HEAD_SHA="$(git -C "$ROOT" rev-parse HEAD)"
SHORT_SHA="$(git -C "$ROOT" rev-parse --short HEAD)"
BRANCH="$(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
BASE_SHA="$(git -C "$ROOT" merge-base HEAD origin/main 2>/dev/null || git -C "$ROOT" rev-parse HEAD)"
STAMP="$(TZ=Asia/Shanghai date '+%Y%m%d-%H%M%S')"
NAME="${RND_REVIEW_NAME:-rnd-review-${SHORT_SHA}-${STAMP}}"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/rnd-review.XXXXXX")"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

mkdir -p "$STAGE/repo" "$STAGE/meta" "$STAGE/diffs" "$STAGE/logs"

{
  echo "# Independent review package"
  echo
  echo "- generated_at: $(rnd_now_shanghai)"
  echo "- branch: ${BRANCH}"
  echo "- head: ${HEAD_SHA}"
  echo "- merge_base_with_origin_main: ${BASE_SHA}"
  echo "- note: ${RND_REVIEW_NOTE:-none}"
  echo "- secrets_policy: .env, keys, tokens, and real media are excluded"
  echo
  echo "## git status"
  echo
  git -C "$ROOT" status --short --branch
  echo
  echo "## changed files versus merge-base"
  echo
  git -C "$ROOT" diff --name-status "$BASE_SHA"...HEAD || true
  git -C "$ROOT" diff --name-status || true
  echo
  echo "## untracked files"
  echo
  git -C "$ROOT" ls-files --others --exclude-standard
} > "$STAGE/meta/MANIFEST.md"

git -C "$ROOT" rev-parse HEAD > "$STAGE/meta/HEAD.txt"
git -C "$ROOT" status --short --branch > "$STAGE/meta/STATUS.txt"
git -C "$ROOT" log --oneline "$BASE_SHA"..HEAD > "$STAGE/meta/COMMITS.txt" || true
git -C "$ROOT" diff "$BASE_SHA"...HEAD > "$STAGE/diffs/committed.diff" || true
git -C "$ROOT" diff > "$STAGE/diffs/unstaged.diff" || true
git -C "$ROOT" diff --cached > "$STAGE/diffs/staged.diff" || true

copy_file() {
  local rel="$1"
  local src="$ROOT/$rel"
  [[ -e "$src" ]] || return 0
  if rnd_is_secret_path "$rel"; then
    echo "skip secret path: $rel" >> "$STAGE/meta/EXCLUDED.txt"
    return 0
  fi
  mkdir -p "$STAGE/repo/$(dirname "$rel")"
  cp "$src" "$STAGE/repo/$rel"
}

while IFS= read -r rel; do
  [[ -n "$rel" ]] || continue
  copy_file "$rel"
done < <(git -C "$ROOT" diff --name-only "$BASE_SHA"...HEAD; git -C "$ROOT" diff --name-only; git -C "$ROOT" diff --cached --name-only; git -C "$ROOT" ls-files --others --exclude-standard)

# Always include the R&D control documents so a reviewer can see process state.
for rel in \
  AGENTS.md \
  docs/rnd/STATUS.md \
  docs/rnd/TASK_LEDGER.md \
  docs/rnd/ISSUE_LEDGER.md \
  docs/rnd/DECISIONS.md \
  docs/rnd/CONTROL.md \
  docs/architecture/AI_RND_SYSTEM.md \
  docs/TECHNICAL_ARCHITECTURE.md \
  .cursor/rules/rnd-process.mdc \
  .cursor/rules/rnd-safety.mdc
do
  copy_file "$rel"
done

if [[ -d "$ROOT/tmp/rnd-logs" ]]; then
  mkdir -p "$STAGE/logs"
  find "$ROOT/tmp/rnd-logs" -type f -name '*.txt' -print0 | while IFS= read -r -d '' log; do
    cp "$log" "$STAGE/logs/$(basename "$log")"
  done
fi

# Final secret scan of the staging tree. Fail closed.
SCAN_FAIL=0
while IFS= read -r -d '' file; do
  rel="${file#"$STAGE"/}"
  if rnd_is_secret_path "$rel"; then
    echo "secret path leaked into package: $rel" >&2
    SCAN_FAIL=1
  fi
  if grep -E -q 'BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY' "$file" 2>/dev/null; then
    echo "private key material in $rel" >&2
    SCAN_FAIL=1
  fi
  if grep -E -q '^(AI_API_KEY|IMAGE_API_KEY|TTS_API_KEY|POSTGRES_PASSWORD)=' "$file" 2>/dev/null; then
    if grep -E -q 'replace-with-local-secret|change-me|ams-rnd-test-only' "$file"; then
      :
    else
      echo "possible secret assignment in $rel" >&2
      SCAN_FAIL=1
    fi
  fi
done < <(find "$STAGE" -type f -print0)

if [[ "$SCAN_FAIL" -ne 0 ]]; then
  echo "Review package aborted because a secret scan failed." >&2
  exit 2
fi

(
  cd "$STAGE"
  find . -type f | sort | while IFS= read -r f; do
    if command -v shasum >/dev/null 2>&1; then
      shasum -a 256 "$f"
    else
      sha256sum "$f"
    fi
  done
) > "$STAGE/meta/SHA256.txt"

ZIP_PATH="$OUT_DIR/${NAME}.zip"
rm -f "$ZIP_PATH"
(
  cd "$STAGE"
  zip -qr "$ZIP_PATH" .
)

echo "$ZIP_PATH"
