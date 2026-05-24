# ADR 0001 — Self-contained scope (no MCP coupling)

Status: Accepted (v0.1.0)
Date: 2026-05-24

## Context

An earlier in-house version of this skill depended on a private
`/hook` fan-out endpoint and a custom MCP middleware layer to receive
Stop-hook events. That design made the skill non-portable: it would
only work inside the specific developer environment where those
surfaces existed.

Any new machine install required standing up multiple non-official
services before the skill would even receive trace data.

## Decision

Remove all dependency on non-official surfaces. The skill depends
only on two things:

1. `~/.claude/hooks/langfuse_hook.py` — the official Claude Code
   Stop hook, installed from the vendored template in
   `assets/langfuse_hook.py.template`.
2. The Langfuse public API (HTTP + the official `langfuse` Python SDK)
   accessed through the running local Docker stack.

No MCP server coupling. No private middleware. No fan-out endpoints.

## Consequences

- Smaller install surface: a fresh machine needs Docker, python3.12,
  and `envless` — nothing else proprietary.
- Portability: any user who follows `references/install.md` gets a
  working skill without access to the original project environment.
- Vendor lock-in is bounded to Langfuse SDK itself (Apache-2.0,
  publicly maintained).
- If the official Langfuse SDK introduces a breaking change it
  affects everyone equally — there is no internal shim to insulate
  against it.
