# Contributing to skill-langfuse-local

Thank you for your interest in contributing. This document covers the mechanics: how to set up a dev environment, run the linters, and get a PR merged.

---

## 1. Dev install (live-edit)

```bash
git clone https://github.com/biliboss/skill-langfuse-local.git ~/skill-langfuse-local
cd ~/skill-langfuse-local
chmod +x setup.sh skills.sh update.sh
./setup.sh
```

`./setup.sh` creates symlinks in any skill profile dirs that already exist on disk (`~/.agents/skills/`, `~/.claude/skills/`, `~/.claude-mukutu/skills/`, `~/.claude-pessoal/skills/`). Edits in the clone propagate immediately — no re-run needed.

To refresh symlinks after a `git pull`:

```bash
./update.sh
```

---

## 2. Run the lint

All checks must pass locally before opening a PR.

```bash
# Forbidden-literals scan (must exit 0)
bash skills/langfuse-local/scripts/_check-no-personal-data.sh

# Smoke tests (must show PASS=4 WARN=0 FAIL=0)
bash skills/langfuse-local/scripts/_test-smoke.sh

# Shell lint (requires shellcheck)
shellcheck skills/langfuse-local/scripts/*.sh

# Python lint (requires ruff)
ruff check skills/langfuse-local/scripts/*.py

# JSON validation
jq -e '.' < skills/langfuse-local/evals/evals.json
jq -e '.' < skills/langfuse-local/assets/eval-prompts.json
```

The CI pipeline (`.github/workflows/ci.yml`) runs all of the above on every PR and push to `main`.

---

## 3. PR checklist

Before marking a PR ready for review, confirm:

- [ ] All lint checks above pass locally.
- [ ] `CHANGELOG.md` updated under `[Unreleased]` with a brief summary of the change.
- [ ] If the change is architectural (new script, new dependency, changed install path, changed data flow), an ADR is added under `docs/adr/` in Michael Nygard format.
- [ ] `SKILL.md` triggers or description updated if new user-facing behaviour was added.
- [ ] No new forbidden literals introduced (run `_check-no-personal-data.sh`).
- [ ] PR description explains the "why", not just the "what".

---

## 4. Commit style

This project follows [Conventional Commits](https://www.conventionalcommits.org/) with short imperative subjects:

```
<type>(<scope>): <subject>

[optional body]

[optional footer: Co-Authored-By, Fixes #N, etc.]
```

**Types**: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `ci`.

**Scope** (optional): the affected area, e.g. `metrics`, `bench`, `install`, `ci`, `adr`.

Examples:

```
feat(metrics): add anomaly subcommand with 2σ rolling baseline
fix(up.sh): force --project-name langfuse-local on compose up
docs(install): clarify python3.12 shebang requirement
chore: bump langfuse SDK to 4.x in prerequisites table
```

Keep the subject line under 72 characters. Use the body for context that does not fit in the subject.

---

## Code of Conduct

All contributors are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md).
