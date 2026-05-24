#!/usr/bin/env bash
set -euo pipefail

# _check-symlink.sh — Lint: assert that the mukutu skill symlink is correct.
# Exits non-zero with a clear error message if the symlink is missing or wrong.

CANONICAL_TARGET="$HOME/.claude-pessoal/skills/langfuse-local"
SYMLINK_PATH="$HOME/.claude-mukutu/skills/langfuse-local"

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

# 1. Symlink must exist
if [[ ! -L "$SYMLINK_PATH" ]]; then
  fail "Symlink missing: '$SYMLINK_PATH' is not a symbolic link. Run:
  mkdir -p ~/.claude-mukutu/skills && ln -s '$CANONICAL_TARGET' '$SYMLINK_PATH'"
fi

# 2. Symlink must point to the canonical location
ACTUAL_TARGET="$(readlink "$SYMLINK_PATH")"
if [[ "$ACTUAL_TARGET" != "$CANONICAL_TARGET" ]]; then
  fail "Symlink target mismatch.
  Expected: $CANONICAL_TARGET
  Actual:   $ACTUAL_TARGET
  Fix with: ln -sf '$CANONICAL_TARGET' '$SYMLINK_PATH'"
fi

# 3. Canonical target must exist and be a directory
if [[ ! -d "$CANONICAL_TARGET" ]]; then
  fail "Canonical target is not a directory: '$CANONICAL_TARGET'"
fi

echo "OK: symlink '$SYMLINK_PATH' -> '$CANONICAL_TARGET'"
