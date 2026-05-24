# Architecture — Stop Hook + Langfuse Stack

## Overview

This skill operates the **official Claude Code → Langfuse** integration only.
The integration is a single pipeline: a Python Stop hook that reads each session
transcript incrementally and emits backdated traces to the local Langfuse instance.

---

## ASCII Flow Diagram

```
┌──────────────────────────────────────┐
│        Claude Code session           │
│  (any project; any profile)          │
└─────────────────┬────────────────────┘
                  │ turn ends (Stop event)
                  ▼
┌──────────────────────────────────────┐
│       Claude Code hook runner        │
│  reads settings.json "hooks.Stop"    │
└─────────────────┬────────────────────┘
                  │ stdin: JSON payload
                  │ {sessionId, transcriptPath, ...}
                  ▼
┌──────────────────────────────────────────────────────┐
│   ~/.claude/hooks/langfuse_hook.py                   │
│                                                      │
│  1. Gate: TRACE_TO_LANGFUSE=true ?  (exits 0 if not) │
│  2. Read CC_LANGFUSE_PUBLIC_KEY / SECRET_KEY / HOST  │
│  3. Acquire file lock on ~/.claude/state/            │
│     langfuse_state.lock                              │
│  4. Load per-session offset from                     │
│     ~/.claude/state/langfuse_state.json              │
│  5. Read NEW bytes from transcript_path JSONL        │
│     (incremental from last offset — never re-reads   │
│      already-emitted lines)                          │
│  6. Parse messages → Turn structs                    │
│     (user_msg + assistant_msgs + tool_results)       │
│  7. For each Turn → emit_turn()                      │
│     • propagate_attributes(session_id, trace_name,   │
│       tags=["claude-code"])                          │
│     • _start_backdated() → Span "Claude Code - Turn N"│
│       └─ Generation spans (one per assistant msg)    │
│          └─ Tool spans  (one per tool_use + result)  │
│  8. Flush + shutdown Langfuse SDK (5 s timeout)      │
│  9. Save updated offsets back to state JSON          │
└─────────────────┬────────────────────┘
                  │ OTLP HTTP (batch)
                  ▼
┌──────────────────────────────────────┐
│  Langfuse Python SDK 4.x             │
│  (langfuse>=4.0,<5)                  │
│  Uses internal _otel_tracer +        │
│  _create_observation_from_otel_span  │
└─────────────────┬────────────────────┘
                  │ OTLP HTTP → localhost:3000
                  ▼
┌──────────────────────────────────────┐
│  langfuse-web  @ localhost:3000      │
│  (Docker container)                  │
└──────────┬────────────────┬──────────┘
           │                │
           ▼                ▼
    ┌──────────┐    ┌───────────────┐
    │ postgres │    │  clickhouse   │
    │ (metadata│    │  (events /    │
    │  / users)│    │   analytics)  │
    └──────────┘    └───────────────┘
           │
           ▼
    ┌──────────┐    ┌──────────┐
    │  redis   │    │  minio   │
    │ (queues) │    │  (blobs) │
    └──────────┘    └──────────┘
```

---

## Env Gating

The hook is **off by default**. To enable for a project, add to the project's
`.claude/settings.local.json`:

```json
{
  "env": {
    "TRACE_TO_LANGFUSE": "true",
    "CC_LANGFUSE_PUBLIC_KEY": "pk-lf-...",
    "CC_LANGFUSE_SECRET_KEY": "sk-lf-...",
    "CC_LANGFUSE_BASE_URL": "http://localhost:3000"
  }
}
```

The hook checks `TRACE_TO_LANGFUSE` first (line 625 of langfuse_hook.py) and
exits 0 immediately if it is absent or not exactly `"true"`. This means the
hook is safe to register globally in `~/.claude/settings.json` — it is a no-op
for any project that has not opted in.

---

## Trace Shape in Langfuse

Each CC **turn** (one user prompt → one or more assistant responses) becomes:

```
Trace: "Claude Code - Turn N"
  tags: ["claude-code"]
  session_id: <CC session UUID>
  input:  { role: "user",      content: "..." }
  output: { role: "assistant", content: "..." }
  │
  ├── Span: Generation 1
  │     model: claude-sonnet-4-5 (or whatever model was used)
  │     input: user prompt / tool results
  │     output: assistant text + tool_calls list
  │     usage_details:
  │       input: N
  │       output: N
  │       cache_read_input_tokens: N
  │       cache_creation_input_tokens: N
  │     │
  │     └── Span: Tool: <tool_name>   (one per tool_use)
  │           input: tool input (truncated at 20 000 chars)
  │           output: tool result
  │
  └── Span: Generation 2  (if model called more tools)
        ...
```

All timestamps are **backdated** from the JSONL transcript — the spans reflect
when the CC session actually ran, not when the hook fired.

---

## OTel Span Attribute Names

Source: `langfuse-js/packages/core/src/constants.ts` (`LangfuseOtelSpanAttributes`).

| Attribute key               | Meaning                          |
|-----------------------------|----------------------------------|
| `langfuse.trace.name`       | Trace name ("Claude Code - Turn N") |
| `session.id`                | CC session UUID                  |
| `user.id`                   | Langfuse user id (optional)      |
| `langfuse.trace.tags`       | e.g. `["claude-code"]`           |
| `langfuse.observation.type` | `"span"` / `"generation"` / `"tool"` |
| `langfuse.observation.model.name` | Model string from CC transcript |
| `langfuse.observation.usage_details` | Token counts              |
| `langfuse.observation.cost_details`  | Cost breakdown (if set)   |
| `langfuse.observation.input`         | Observation input payload |
| `langfuse.observation.output`        | Observation output payload |
| `langfuse.environment`      | Environment tag                  |

Compat aliases also accepted by the platform:

| Alias                  | Canonical                |
|------------------------|--------------------------|
| `langfuse.user.id`     | `user.id`                |
| `langfuse.session.id`  | `session.id`             |

---

## State Files

| Path                                        | Purpose                                        |
|---------------------------------------------|------------------------------------------------|
| `~/.claude/state/langfuse_state.json`       | Per-session JSONL byte offsets + turn counts   |
| `~/.claude/state/langfuse_state.lock`       | `flock`-based mutex (prevents double-ingest)   |
| `~/.claude/state/langfuse_hook.log`         | Rotating log (5 MB × 3 backup files)           |

State entries auto-expire after 30 days. The state JSON key is
`sha256(session_id + "::" + transcript_path)`.

---

## SDK Version Constraint

The hook uses two private SDK internals:

- `langfuse._otel_tracer` — the OTLP tracer instance
- `langfuse._create_observation_from_otel_span()` — converts an OTel span to a
  Langfuse observation with backdated timestamps

These exist in **Langfuse SDK 4.x**. If you upgrade beyond 4.x and the hook
starts exiting with a RuntimeError, re-pin: `pip install "langfuse>=4.0,<5"`.
The assets directory contains a `requirements.txt` snapshot for reference.

---

## Docker Stack

Managed via `docker-compose.langfuse.yml` (canonical path set via `LF_COMPOSE`
env var, defaults to `${SKILL_ROOT}/assets/docker-compose.langfuse.yml.template`).

| Container       | Role                                   | Default port |
|-----------------|----------------------------------------|--------------|
| langfuse-web    | HTTP API + UI                          | 3000         |
| langfuse-worker | Async processing (scores, evals, etc.) | internal     |
| postgres        | Metadata / users / config              | 5432         |
| clickhouse      | Event analytics (traces, observations) | 8123         |
| redis           | Queue / pub-sub                        | 6379         |
| minio           | Blob storage (large payloads)          | 9000         |

Known load characteristic: ClickHouse sits at ~36% CPU while idle (columnar
storage background compaction). Total stack RAM ~2.6 GiB. See
`references/troubleshooting.md` for mitigation options.

---

## Related Documents

- `ADR 0018` — decision to use OTLP + JSONL incremental ingest for CC hooks
- `docs/plans/langfuse-integration.md` — original integration plan
