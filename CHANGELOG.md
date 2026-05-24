# Changelog

All notable changes to this skill will be documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] — 2026-05-24

### Added

- Initial public release.
- `SKILL.md` with bilingual (PT/EN) trigger description for Langfuse + DORA + Kanban + AI-eng metrics intents.
- 12 scripts covering lifecycle (up/down/status/open-ui), queries (traces/replay/tail-log), and analytics (metrics.py with 6 subcommands, bench.py A/B runner).
- 9 reference docs: architecture, API surface, DORA, Kanban, AI-eng metrics, troubleshooting (9 cases), install, creds policy, NotebookLM sources.
- Vendored templates for docker-compose stack and the official Langfuse Stop hook (SDK 4.x pin).
- Symlink installer targeting `~/.agents/skills`, `~/.claude/skills`, `~/.claude-mukutu/skills`, `~/.claude-pessoal/skills`.
- ADRs documenting self-contained scope, envless-only creds, python3.12 pin, no MCP coupling.

### Known limitations

- Single canonical `claude` binary discovery via `which claude` — no override flag yet.
- Bench tag injection uses session-id sidecar workaround because upstream hook hardcodes `tags=['claude-code']` (issue worth filing upstream).
- Metrics queries assume Langfuse 3.175+ API shape; older versions untested.
- SDK 4.x lock-in: the Stop hook relies on `langfuse-python` SDK 4.x internals for backdated trace ingestion; upgrading to SDK 5.x will require revisiting this integration.

[Unreleased]: https://github.com/biliboss/skill-langfuse-local/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/biliboss/skill-langfuse-local/releases/tag/v0.1.0
