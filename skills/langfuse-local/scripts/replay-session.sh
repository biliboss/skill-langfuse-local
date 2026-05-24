#!/usr/bin/env bash
# replay-session.sh — Reset state for a session and re-run the Langfuse Stop hook
# Usage: replay-session.sh <session-id> <transcript-path>
#
# What it does:
#   1. Removes the SHA256(session_id::transcript_path) key from langfuse_state.json
#      so the hook will re-process from turn 0 instead of skipping already-seen turns.
#   2. Re-invokes ~/.claude/hooks/langfuse_hook.py with a synthetic Stop payload
#      piped via stdin, with TRACE_TO_LANGFUSE=true and full LANGFUSE_* env set.
#   3. Reports turns processed (parsed from hook stdout / hook log tail).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Load credentials
# shellcheck source=_creds.sh
source "$SCRIPT_DIR/_creds.sh"

if [[ $# -lt 2 ]]; then
  echo "Usage: $(basename "$0") <session-id> <transcript-path>" >&2
  exit 1
fi

SESSION_ID="$1"
TRANSCRIPT_PATH="$(realpath "$2" 2>/dev/null || echo "$2")"

HOOK_SCRIPT="${HOME}/.claude/hooks/langfuse_hook.py"
STATE_FILE="${HOME}/.claude/state/langfuse_state.json"

# python3.12 — avoids the 3.14 pyexpat ABI break (see docs/adr/0004-python312-pin.md)
# Resolution order:
#   1. /opt/homebrew/bin/python3.12 (macOS Homebrew canonical path)
#   2. python3.12 on PATH (Linux dev / non-Homebrew installs)
PYTHON=/opt/homebrew/bin/python3.12
if [[ ! -x "$PYTHON" ]]; then
  if command -v python3.12 &>/dev/null; then
    PYTHON=python3.12
  else
    echo "WARNING: python3.12 not found. Install it (e.g. brew install python@3.12) for full ABI compatibility." >&2
    PYTHON=python3
  fi
fi

if [[ ! -f "$HOOK_SCRIPT" ]]; then
  echo "ERROR: hook not found at $HOOK_SCRIPT" >&2
  exit 1
fi

# --- Step 1: Reset state entry ---
echo "==> Resetting state for session: $SESSION_ID" >&2
echo "    transcript: $TRANSCRIPT_PATH" >&2

"$PYTHON" - <<PYEOF
import json, hashlib, pathlib, os, sys

state_file = pathlib.Path("${STATE_FILE}")
session_id = "${SESSION_ID}"
transcript_path = "${TRANSCRIPT_PATH}"

raw = f"{session_id}::{transcript_path}"
key = hashlib.sha256(raw.encode("utf-8")).hexdigest()

if not state_file.exists():
    print(f"  state file not found ({state_file}), nothing to reset")
    sys.exit(0)

state = json.loads(state_file.read_text(encoding="utf-8"))
if key in state:
    del state[key]
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, state_file)
    print(f"  removed key {key[:16]}... from state — hook will reprocess from turn 0")
else:
    print(f"  key {key[:16]}... not in state (fresh run or already cleared)")
PYEOF

# --- Step 2: Build synthetic Stop payload ---
PAYLOAD="$(printf '{"event":"Stop","sessionId":"%s","transcriptPath":"%s"}' \
  "$SESSION_ID" "$TRANSCRIPT_PATH")"

echo "" >&2
echo "==> Re-invoking hook: $HOOK_SCRIPT" >&2

# Capture output so we can parse turns processed
LOG_BEFORE_LINES=0
LOG_FILE="${HOME}/.claude/state/langfuse_hook.log"
if [[ -f "$LOG_FILE" ]]; then
  LOG_BEFORE_LINES="$(wc -l < "$LOG_FILE")"
fi

HOOK_OUTPUT="$(
  export TRACE_TO_LANGFUSE=true
  export LANGFUSE_PUBLIC_KEY="$LANGFUSE_PUBLIC_KEY"
  export LANGFUSE_SECRET_KEY="$LANGFUSE_SECRET_KEY"
  export LANGFUSE_BASE_URL="$LANGFUSE_BASE_URL"
  # Surface debug output so we can count turns
  export CC_LANGFUSE_DEBUG=true
  printf '%s' "$PAYLOAD" | "$PYTHON" "$HOOK_SCRIPT" 2>&1 || true
)"

if [[ -n "$HOOK_OUTPUT" ]]; then
  echo "$HOOK_OUTPUT"
fi

# --- Step 3: Report turns processed ---
# The hook logs "Emitting N traces" or similar; try to parse it
TURNS=""
if echo "$HOOK_OUTPUT" | grep -qiE 'turn|trace'; then
  TURNS="$(echo "$HOOK_OUTPUT" | grep -iE 'turn|trace' | tail -5 || true)"
fi

# Also check new log lines
if [[ -f "$LOG_FILE" ]]; then
  LOG_AFTER_LINES="$(wc -l < "$LOG_FILE")"
  NEW_LINES=$(( LOG_AFTER_LINES - LOG_BEFORE_LINES ))
  if [[ $NEW_LINES -gt 0 ]]; then
    echo "" >&2
    echo "==> New hook log lines ($NEW_LINES):" >&2
    tail -n "$NEW_LINES" "$LOG_FILE" >&2
    # Extract turn count from log
    TURNS_FROM_LOG="$(tail -n "$NEW_LINES" "$LOG_FILE" | grep -iE 'turn|trace' | tail -5 || true)"
    if [[ -n "$TURNS_FROM_LOG" ]]; then
      TURNS="$TURNS_FROM_LOG"
    fi
  fi
fi

echo "" >&2
if [[ -n "$TURNS" ]]; then
  echo "==> Turns/traces processed:" >&2
  echo "$TURNS" >&2
else
  echo "==> Hook completed (check $LOG_FILE for details)" >&2
fi
