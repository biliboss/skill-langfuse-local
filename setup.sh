#!/usr/bin/env bash
# skill-langfuse-local — symlink installer (dev / live-edit mode)
# Mirrors skill-aiengineers setup.sh pattern.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$REPO_DIR/skills"

# Detect target dirs. ~/.agents/skills is the canonical cross-agent dir
# (agentskills.io spec). ~/.claude/skills and the per-profile variants
# (~/.claude-mukutu, ~/.claude-pessoal) cover Claude Code installs.
TARGETS=(
  "$HOME/.agents/skills"
  "$HOME/.claude/skills"
  "$HOME/.claude-mukutu/skills"
  "$HOME/.claude-pessoal/skills"
)

installed=0
updated=0
skipped=0

for target in "${TARGETS[@]}"; do
  # Only install into target dirs whose parent (the profile) exists.
  parent="$(dirname "$target")"
  if [ ! -d "$parent" ]; then
    continue
  fi
  mkdir -p "$target"

  for skill_dir in "$SKILLS_DIR"/*/; do
    [ -d "$skill_dir" ] || continue
    skill_name="$(basename "$skill_dir")"
    link="$target/$skill_name"

    if [ -L "$link" ]; then
      ln -sfn "$skill_dir" "$link"
      updated=$((updated + 1))
    elif [ -e "$link" ]; then
      echo "SKIP $target/$skill_name (exists as non-symlink)"
      skipped=$((skipped + 1))
    else
      ln -s "$skill_dir" "$link"
      echo "  OK $target/$skill_name"
      installed=$((installed + 1))
    fi
  done
done

echo ""
echo "Done. $installed new, $updated refreshed, $skipped skipped."

# --- Bonus: install the Langfuse Stop hook (no-clobber) ---
HOOK_TEMPLATE="$REPO_DIR/skills/langfuse-local/assets/langfuse_hook.py.template"
HOOK_DEST="$HOME/.claude/hooks/langfuse_hook.py"

if [ -f "$HOOK_TEMPLATE" ]; then
  if mkdir -p "$HOME/.claude/hooks" 2>/dev/null; then
    if cp -n "$HOOK_TEMPLATE" "$HOOK_DEST" 2>/dev/null; then
      chmod +x "$HOOK_DEST"
      echo "INFO  hook installed: $HOOK_DEST (from template)"
    else
      echo "INFO  hook already present at $HOOK_DEST — not overwritten (use cp -f to force)"
    fi
  else
    echo "WARN  could not create $HOME/.claude/hooks — skipping hook install (manual step: cp '$HOOK_TEMPLATE' '$HOOK_DEST')"
  fi
else
  echo "WARN  hook template not found at $HOOK_TEMPLATE — skipping hook install"
fi
