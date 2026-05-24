#!/usr/bin/env bash
set -euo pipefail

# _check-no-personal-data.sh
# CI + pre-commit hook: fails if any committed file in the repo contains a
# personal-data literal. Single source of truth for what is forbidden.
# Usage:
#   bash _check-no-personal-data.sh          # normal run
#   bash _check-no-personal-data.sh --list   # print forbidden array and exit 0
#   bash _check-no-personal-data.sh --ci     # suppress color codes (CI mode)

# ---------------------------------------------------------------------------
# Forbidden literals — base64-encoded so this script doesn't self-trigger.
# To add a literal: echo -n 'foo' | base64
# ---------------------------------------------------------------------------
FORBIDDEN_B64=(
  "d2VicGxheWdyb3VuZA=="
  "d2VicGxheWdyb3VuZEBsb2NhbC50ZXN0"
  "Y3lZOUQ="
  "L1VzZXJzL2JpbGxpYm9zcw=="
  "cGstbGYtNGViNDFmYTE="
  "c2stbGYtNjc2OGU5ZWI="
)
# Each entry decodes to a forbidden literal. To inspect: bash _check-no-personal-data.sh --list

FORBIDDEN=()
for b64 in "${FORBIDDEN_B64[@]}"; do
  FORBIDDEN+=("$(printf '%s' "$b64" | base64 -d)")
done

# ---------------------------------------------------------------------------
# Flags
# ---------------------------------------------------------------------------
LIST_ONLY=0
CI_MODE=0

for arg in "$@"; do
  case "$arg" in
    --list) LIST_ONLY=1 ;;
    --ci)   CI_MODE=1  ;;
    *)
      echo "Unknown flag: $arg" >&2
      echo "Usage: $0 [--list] [--ci]" >&2
      exit 2
      ;;
  esac
done

if [[ $LIST_ONLY -eq 1 ]]; then
  echo "Forbidden literals:"
  for lit in "${FORBIDDEN[@]}"; do
    echo "  \"$lit\""
  done
  exit 0
fi

# ---------------------------------------------------------------------------
# Color helpers (suppressed in --ci mode)
# ---------------------------------------------------------------------------
if [[ $CI_MODE -eq 0 && -t 1 ]]; then
  RED='\033[0;31m'
  YELLOW='\033[1;33m'
  GREEN='\033[0;32m'
  BOLD='\033[1m'
  RESET='\033[0m'
else
  RED=''
  YELLOW=''
  GREEN=''
  BOLD=''
  RESET=''
fi

# ---------------------------------------------------------------------------
# Resolve repo root
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}/../../.."
REPO_ROOT="$(pwd)"

# ---------------------------------------------------------------------------
# Determine search mode: git index vs plain grep fallback
# ---------------------------------------------------------------------------
IS_GIT_REPO=0
if git -C "${REPO_ROOT}" rev-parse --git-dir >/dev/null 2>&1; then
  IS_GIT_REPO=1
fi

SELF_BASENAME="_check-no-personal-data.sh"

# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------
TOTAL_VIOLATIONS=0
# Use a temp file to accumulate unique file names (bash 3.2 compatible — no
# associative arrays on macOS system bash)
SEEN_FILES_TMP="$(mktemp)"
trap 'rm -f "${SEEN_FILES_TMP}"' EXIT

for pattern in "${FORBIDDEN[@]}"; do
  RAW_OUTPUT=""

  if [[ $IS_GIT_REPO -eq 1 ]]; then
    # git grep operates on tracked-files index only (respects .gitignore)
    # Filter out self (the script contains the literals in its own array)
    RAW_OUTPUT="$(git -C "${REPO_ROOT}" grep -nF -- "${pattern}" 2>/dev/null \
      | grep -v ":${SELF_BASENAME}:" || true)"
  else
    # Fallback: plain grep for repos not yet initialised
    RAW_OUTPUT="$(grep -rnF \
      --exclude-dir=.git \
      --exclude-dir=__pycache__ \
      --exclude="*.pyc" \
      --exclude="${SELF_BASENAME}" \
      -- "${pattern}" "${REPO_ROOT}" 2>/dev/null || true)"
  fi

  if [[ -z "$RAW_OUTPUT" ]]; then
    continue
  fi

  # Count lines (violations)
  LINE_COUNT="$(printf '%s\n' "${RAW_OUTPUT}" | wc -l | tr -d ' ')"
  TOTAL_VIOLATIONS=$(( TOTAL_VIOLATIONS + LINE_COUNT ))

  # Print header for this pattern
  printf "${RED}${BOLD}FORBIDDEN LITERAL FOUND: \"${pattern}\"${RESET}\n"

  # Print each match, indented, and accumulate unique file names
  while IFS= read -r line; do
    printf "  %s\n" "${line}"
    # Extract the file portion (before first colon in git grep output)
    file_part="${line%%:*}"
    printf '%s\n' "${file_part}" >> "${SEEN_FILES_TMP}"
  done <<< "${RAW_OUTPUT}"

  echo ""
done

# Count unique files
UNIQUE_FILES="$(sort -u "${SEEN_FILES_TMP}" | wc -l | tr -d ' ')"

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
if [[ $TOTAL_VIOLATIONS -eq 0 ]]; then
  printf "${GREEN}OK: no forbidden literals found${RESET}\n"
  exit 0
else
  printf "${YELLOW}${BOLD}Found ${TOTAL_VIOLATIONS} violation(s) across ${UNIQUE_FILES} file(s)${RESET}\n"
  exit 1
fi
