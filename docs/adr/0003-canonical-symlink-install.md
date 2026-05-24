# ADR 0003 — Single canonical clone, symlinked into N agent profile dirs

Status: Accepted
Date: 2026-05-24

## Context

Claude Code supports multiple profile directories on the same machine
(e.g. `~/.claude`, `~/.claude-pessoal`, `~/.claude-mukutu`) as well
as a cross-agent skills directory (`~/.agents/skills`). Each profile
that should load the skill needs a copy of or a reference to the skill
directory.

Copying the skill directory into each profile creates drift: an edit
in one profile does not propagate to the others. This has already
caused bugs in similar skills on this machine.

## Decision

Clone the repository once:

```sh
git clone https://github.com/biliboss/skill-langfuse-local.git \
  ~/src/skill-langfuse-local
```

Run `./setup.sh` once. The script creates a symlink in each target
directory whose **parent** already exists on the filesystem:

- `~/.agents/skills/langfuse-local`
- `~/.claude/skills/langfuse-local`
- `~/.claude-mukutu/skills/langfuse-local`
- `~/.claude-pessoal/skills/langfuse-local`

Symlinks are created with `ln -sfn` (force + no-dereference), making
the operation idempotent. Profiles whose parent directory does not
exist are silently skipped — no error, no partial state.

## Consequences

- Single source of truth: editing any file under `skills/langfuse-local/`
  in the clone is immediately reflected in all active profiles without
  a re-install step.
- `update.sh` runs `git pull --ff-only && ./setup.sh` to refresh
  stale symlinks after a clone update.
- `npx skills add biliboss/skill-langfuse-local -g` (the Vercel skills
  CLI path) copies files rather than symlinking. Users who install this
  way lose live-edit propagation — documented as a known trade-off in
  `README.md`.
- Removing the skill from a profile requires only `rm` of the symlink;
  the canonical clone is unaffected.
