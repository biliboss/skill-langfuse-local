# Langfuse Public API Reference

Local instance: `http://localhost:3000`
Langfuse version: 3.175.0 (as of 2026-05-24)

---

## Authentication

All endpoints (except `/api/public/health`) require **HTTP Basic Auth**:

```
username: pk-lf-<your-public-key>
password: sk-lf-<your-secret-key>
```

Keys are stored in `references/creds.md` (mode 600) and in envless as
`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`. Resolve order: prefer envless,
fall back to the creds file via `scripts/_creds.sh`.

Example using shell variable sourcing:

```bash
eval "$(scripts/creds.sh)"
# sets: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL
AUTH="$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY"
BASE="$LANGFUSE_BASE_URL"   # http://localhost:3000
```

---

## Pagination

All list endpoints use **page-based pagination**:

| Param  | Default | Max | Notes                        |
|--------|---------|-----|------------------------------|
| `page` | 1       | —   | 1-indexed                    |
| `limit`| 50      | 100 | Hard cap enforced server-side |

Response envelope:

```json
{
  "data": [...],
  "meta": {
    "totalItems": 402,
    "totalPages": 9,
    "page": 1,
    "limit": 50
  }
}
```

---

## Endpoints

### GET /api/public/health

Check that the Langfuse server is up. No auth required.

```bash
curl -s http://localhost:3000/api/public/health
```

**Response:**

```json
{
  "status": "OK",
  "version": "3.175.0"
}
```

Notes: returns `503` if the worker or database is unhealthy. Use this in
`scripts/up.sh` to wait for readiness after `docker compose up -d`.

---

### GET /api/public/traces

List traces. Main entry point for querying Claude Code turns.

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/traces?sessionId=1e79bb3e-f7fb-42d1-a626-6383bdac4da1&limit=10"
```

**Query parameters:**

| Param           | Type     | Notes                                           |
|-----------------|----------|-------------------------------------------------|
| `sessionId`     | string   | Filter by CC session UUID                       |
| `name`          | string   | Exact match, e.g. `"Claude Code - Turn 1"`      |
| `tags`          | string[] | Comma-separated or repeated param, e.g. `tags=claude-code` |
| `fromTimestamp` | ISO 8601 | Inclusive lower bound on `timestamp`            |
| `toTimestamp`   | ISO 8601 | Exclusive upper bound on `timestamp`            |
| `userId`        | string   | Filter by `userId` set on the trace             |
| `limit`         | int      | 1–100 (default 50)                              |
| `page`          | int      | 1-indexed (default 1)                           |

**Example response (truncated to key fields):**

```json
{
  "data": [
    {
      "id": "d86d1491c17bc72dfa4ae31967871fcc",
      "name": "Claude Code - Turn 1",
      "timestamp": "2026-05-23T14:36:43.869Z",
      "sessionId": "1e79bb3e-f7fb-42d1-a626-6383bdac4da1",
      "tags": ["claude-code"],
      "userId": null,
      "input":  { "role": "user",      "content": "..." },
      "output": { "role": "assistant", "content": "..." },
      "metadata": {
        "source": "claude-code",
        "turn_number": 1,
        "assistant_message_count": 3,
        "transcript_path": "~/.claude-pessoal/projects/.../session.jsonl"
      },
      "observations": ["436a23c112f3885e", "..."],
      "createdAt": "2026-05-24T04:57:05.811Z",
      "updatedAt": "2026-05-24T04:57:05.811Z"
    }
  ],
  "meta": { "totalItems": 268, "totalPages": 6, "page": 1, "limit": 50 }
}
```

---

### GET /api/public/traces/{traceId}

Get a single trace by ID (includes all nested observation IDs).

```bash
curl -s -u "$AUTH" "$BASE/api/public/traces/d86d1491c17bc72dfa4ae31967871fcc"
```

**Response:** same shape as a single item from the list, plus full `observations`
array of IDs.

---

### GET /api/public/sessions

List sessions. Each CC session UUID appears here once, with its creation time.

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/sessions?fromTimestamp=2026-05-24T00:00:00Z&limit=10"
```

**Query parameters:**

| Param           | Type     | Notes                                          |
|-----------------|----------|------------------------------------------------|
| `fromTimestamp` | ISO 8601 | Lower bound on `createdAt`                     |
| `toTimestamp`   | ISO 8601 | Upper bound on `createdAt`                     |
| `environment`   | string   | Filter by environment (default `"default"`)    |
| `limit`         | int      | 1–100 (default 50)                             |
| `page`          | int      | 1-indexed (default 1)                          |

**Example response:**

```json
{
  "data": [
    {
      "id": "1e79bb3e-f7fb-42d1-a626-6383bdac4da1",
      "createdAt": "2026-05-23T14:36:43.869Z",
      "projectId": "cmpja7nu50006pn07hj3fl7eq",
      "environment": "default"
    }
  ],
  "meta": { "totalItems": 15, "totalPages": 1, "page": 1, "limit": 50 }
}
```

Note: Sessions have no `updatedAt` at the list level. Use the traces API
filtered by `sessionId` to get the latest activity timestamp for a session.

---

### GET /api/public/sessions/{sessionId}

Get a single session by ID.

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/sessions/1e79bb3e-f7fb-42d1-a626-6383bdac4da1"
```

**Response:** single session object. May include `traces` array depending on
version.

---

### GET /api/public/observations

List observations (spans / generations / tool calls) across traces.

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/observations?traceId=d86d1491c17bc72dfa4ae31967871fcc&type=GENERATION&limit=10"
```

**Query parameters:**

| Param                 | Type     | Notes                                               |
|-----------------------|----------|-----------------------------------------------------|
| `traceId`             | string   | Filter by parent trace                              |
| `type`                | string   | `SPAN` \| `GENERATION` \| `EVENT` \| `TOOL`        |
| `name`                | string   | Observation name filter, e.g. `"Tool: Bash"`        |
| `userId`              | string   | Filter by user ID (propagated from trace)           |
| `level`               | string   | `DEFAULT` \| `DEBUG` \| `WARNING` \| `ERROR`        |
| `parentObservationId` | string   | Filter to children of a specific span               |
| `fromStartTime`       | ISO 8601 | Lower bound on `startTime`                         |
| `toStartTime`         | ISO 8601 | Upper bound on `startTime`                         |
| `environment`         | string   | Environment filter                                  |
| `version`             | string   | Version filter                                      |
| `limit`               | int      | 1–100 (default 50)                                  |
| `page`                | int      | 1-indexed (default 1)                               |

**Example response (truncated):**

```json
{
  "data": [
    {
      "id": "68fa618aeb634ed5",
      "traceId": "d86d1491c17bc72dfa4ae31967871fcc",
      "parentObservationId": "abc123...",
      "type": "SPAN",
      "name": "Tool: Bash",
      "level": "DEFAULT",
      "startTime": "2026-05-24T05:21:57.890Z",
      "endTime":   "2026-05-24T05:21:58.340Z",
      "input":  "find . -name '*.ts'",
      "output": "src/index.ts\nsrc/mcp.ts\n...",
      "model": null,
      "metadata": {
        "attributes": {
          "tool_name": "Bash",
          "session.id": "1e79bb3e-f7fb-42d1-a626-6383bdac4da1"
        }
      },
      "createdAt": "2026-05-24T05:22:01.378Z",
      "updatedAt": "2026-05-24T05:22:01.410Z"
    }
  ],
  "meta": { "totalItems": 142, "totalPages": 3, "page": 1, "limit": 50 }
}
```

For generations the response additionally contains:
`model`, `modelParameters`, `completionStartTime`,
`usage` (`{ input, output, unit }`),
`usageDetails` (`{ input, output, cache_read_input_tokens, cache_creation_input_tokens }`).

---

### GET /api/public/observations/{observationId}

Get a single observation by ID.

```bash
curl -s -u "$AUTH" "$BASE/api/public/observations/68fa618aeb634ed5"
```

**Response:** full observation object (same shape as list item, no truncation).

---

### POST /api/public/ingestion

Batch-ingest spans/traces/scores. Used internally by the Langfuse Python SDK
(the Stop hook never calls this directly — the SDK does it via OTLP HTTP).
Listed here for completeness and for `bench.py` / custom emitters.

```bash
curl -s -u "$AUTH" \
  -H "Content-Type: application/json" \
  -d '{
    "batch": [
      {
        "id": "evt-001",
        "type": "trace-create",
        "timestamp": "2026-05-24T10:00:00Z",
        "body": {
          "id": "trace-abc",
          "name": "my-custom-trace",
          "sessionId": "session-xyz",
          "tags": ["custom"]
        }
      }
    ]
  }' \
  "$BASE/api/public/ingestion"
```

**Response:**

```json
{
  "successes": [{ "id": "evt-001", "status": 201 }],
  "errors": []
}
```

Notes:
- Each batch item has `id` (idempotency key), `type`, `timestamp`, `body`.
- Supported types: `trace-create`, `trace-update`, `span-create`, `span-update`,
  `generation-create`, `generation-update`, `score-create`, `event-create`.
- Max batch size: 100 items per request (no documented hard limit but follow
  the SDK default of batching at 15 items).
- Idempotent by `id` — safe to retry.

---

### GET /api/public/scores

List scores attached to traces (manual or LLM-as-judge evaluations).

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/scores?limit=10"
```

**Query parameters:** `traceId`, `name`, `userId`, `fromTimestamp`,
`toTimestamp`, `limit`, `page`.

**Example response:**

```json
{
  "data": [],
  "meta": { "page": 1, "limit": 10, "totalItems": 0, "totalPages": 0 }
}
```

Note: scores are empty until you explicitly call `score-create` via ingestion
or the Langfuse UI annotation feature. `metrics.py` may use this endpoint in
a future iteration for A/B eval tagging.

---

### GET /api/public/metrics/daily  *(bonus — not in original plan)*

Daily usage rollup: trace count, observation count, token usage per model.
Highly useful for cost trend queries without having to aggregate traces manually.

```bash
curl -s -u "$AUTH" \
  "$BASE/api/public/metrics/daily?fromTimestamp=2026-05-01T00:00:00Z&limit=30"
```

**Example response:**

```json
{
  "data": [
    {
      "date": "2026-05-24",
      "countTraces": 402,
      "countObservations": 1088,
      "totalCost": 0,
      "usage": [
        {
          "model": "claude-opus-4-7",
          "inputUsage": 116685493,
          "outputUsage": 244785,
          "totalUsage": 116930278,
          "totalCost": 0,
          "countObservations": 362,
          "countTraces": 48
        }
      ]
    }
  ]
}
```

Notes:
- `totalCost` is `0` until you configure model pricing in the Langfuse UI
  (`Settings → Models`).
- `inputUsage` / `outputUsage` are raw token counts from `usageDetails`.
- This endpoint is the fastest path for `metrics.py cost --since 7d`.

---

## Common curl Patterns

```bash
# All CC traces in a session
curl -s -u "$AUTH" \
  "$BASE/api/public/traces?sessionId=$SID&name=Claude+Code+-+Turn+1&limit=100"

# All generation observations for a trace (for token usage)
curl -s -u "$AUTH" \
  "$BASE/api/public/observations?traceId=$TID&type=GENERATION"

# All tool spans for a trace (for latency analysis)
curl -s -u "$AUTH" \
  "$BASE/api/public/observations?traceId=$TID&type=SPAN"

# Sessions in the last 24 hours
TS=$(date -u -v-1d '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u -d '1 day ago' '+%Y-%m-%dT%H:%M:%SZ')
curl -s -u "$AUTH" \
  "$BASE/api/public/sessions?fromTimestamp=$TS&limit=100"

# Daily token usage for cost trend
curl -s -u "$AUTH" \
  "$BASE/api/public/metrics/daily?fromTimestamp=2026-05-01T00:00:00Z"
```

---

## Rate Limits

No documented rate limits for self-hosted instances. The Langfuse cloud enforces
limits; localhost has no external constraints. In practice ClickHouse becomes
the bottleneck at sustained high ingest volume — see `references/troubleshooting.md`.
