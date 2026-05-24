# ADR 0005 — Backdated trace ingestion via langfuse SDK 4.x internals

Status: Accepted (with known follow-up)
Date: 2026-05-24

## Context

The Stop hook runs after a Claude Code session ends. The trace it
emits must cover a time window that already passed — from session start
to stop. Spans must carry accurate, backdated timestamps to produce
meaningful DORA / Kanban / AI-eng metrics.

The Langfuse Python SDK 4.x public surface (`start_observation`,
`start_as_current_observation`) does not accept an explicit
`start_time` keyword argument. Passing one is silently ignored; the
SDK substitutes `datetime.utcnow()` at call time, which is the session
end time — not the session start.

## Decision

Drop down to the underlying OTel tracer directly and use two private
SDK helpers:

- `langfuse._otel_tracer` — the internal OpenTelemetry `Tracer`
  instance, used to create spans with explicit timestamps.
- `langfuse._create_observation_from_otel_span` — a private method
  that converts a raw OTel span into a Langfuse observation object
  suitable for the ingestion API.

The SDK version is pinned in install docs at `langfuse>=4.0,<5` to
avoid a silent break if 5.x renames or removes these internals.

## Consequences

- Backdated timestamps work correctly today against SDK 4.x.
- If langfuse 5.x ships with a redesigned internal structure, the hook
  will break at import or call time (not silently produce wrong data).
  The `<5` pin ensures users are not auto-upgraded into a broken state.
- **Open follow-up:** file an issue in `langfuse/langfuse-python`
  requesting a public `start_time` parameter on `start_observation`.
  When that API lands, replace the private-internals path and drop the
  `<5` upper bound.
- This is the only place in the skill that uses non-public SDK
  surfaces. All other SDK calls use documented public methods.
