## Summary

<!-- What does this PR change and why?
     Focus on the "why" — what tension or gap does it address? -->

## How tested

<!-- List the commands you ran locally to verify the change works.
     Paste key output snippets if they add clarity. -->

## Linked issues

<!-- Use "Closes #NNN" or "Refs #NNN" to link related issues. -->

---

## Checklist

- [ ] Local lint passes: `bash skills/langfuse-local/scripts/_check-no-personal-data.sh`
- [ ] Local smoke passes: `bash skills/langfuse-local/scripts/_test-smoke.sh` shows 4/4 PASS
- [ ] `CHANGELOG.md` updated under `[Unreleased]`
- [ ] If architectural change: ADR added in `docs/adr/NNNN-<slug>.md`
- [ ] If script changed: `SKILL.md` workflow table updated to match
- [ ] No new forbidden literals introduced (CI will catch but please double-check)
