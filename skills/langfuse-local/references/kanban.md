# Kanban / Flow Metrics — Langfuse Mapping

**Why this matters**: Kanban metrics turn your session timeline into a flow board — you see not just what shipped but where time went, where work got stuck, and which tools are eating your throughput. For a solo dev this is a personal feedback loop, not a team throughput report.

Automated subcommand: `python scripts/metrics.py kanban --since 24h`

---

## Metric Grid

| Metric | Unit | Plan ref |
|---|---|---|
| WIP | count (active sessions) | §7.2 |
| Cycle time | minutes | §7.2 |
| Throughput | sessions/day | §7.2 |
| Lead time (delivery) | minutes | §7.2 |
| Flow efficiency | % | §7.2 |
| Block time | minutes of gap >5 min | §7.2 |
| Throughput by tool | calls/day per tool | §7.2 |

---

## WIP — Work in Progress

**Definition**: Number of CC sessions with at least one trace in the last 30 minutes, indicating concurrently active threads.

**Source signal**: sessions API filtered by recent activity; supplement by checking the most recent `updatedAt` per session against `now - 30min`.

**Curl example**:

```bash
FROM=$(date -u -v-30M +%Y-%m-%dT%H:%M:%SZ)
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/sessions?limit=50&fromTimestamp=${FROM}" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin).get('data', [])
print(f'Active sessions (WIP): {len(data)}')
for s in data:
    print(' ', s.get('id'), s.get('createdAt'))
"
```

**Python snippet**:

```python
from datetime import datetime, timezone, timedelta

def wip(sessions: list[dict], window_minutes: int = 30) -> int:
    """Count sessions with updatedAt within the window."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    active = 0
    for s in sessions:
        ts_str = s.get("updatedAt") or s.get("createdAt", "")
        if not ts_str:
            continue
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if ts >= cutoff:
            active += 1
    return active
```

**API note**: `/api/public/sessions` accepts `fromTimestamp`, `toTimestamp`, `limit` (max 100), `userId`. Sessions do not expose a `status=active` filter — use `fromTimestamp` set to `now - 30min` and count results.

**Calibration note (solo dev)**: WIP should almost always be 1. Two concurrent sessions mean you split focus; three or more typically signals terminal proliferation, not genuine parallelism. If WIP stays at 2+ for hours, investigate what the second session is doing.

---

## Cycle Time

**Definition**: Duration from the first user prompt in a session to the session's last activity (Stop hook fires), representing the total time a work item was "in flight."

**Source signal**: sessions API — `createdAt` is session start; `updatedAt` approximates the last update. For more precision, use the earliest and latest trace timestamps within the session.

**Curl example**:

```bash
# Fetch recent sessions and compute cycle times
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/sessions?limit=20" \
  | python3 -c "
import sys, json
from datetime import datetime
data = json.load(sys.stdin).get('data', [])
for s in data:
    start = s.get('createdAt', '')
    end   = s.get('updatedAt', '')
    if start and end:
        t0 = datetime.fromisoformat(start.replace('Z', '+00:00'))
        t1 = datetime.fromisoformat(end.replace('Z', '+00:00'))
        mins = round((t1 - t0).total_seconds() / 60, 1)
        print(f\"{s['id'][:12]}... {mins} min\")
"
```

**Python snippet**:

```python
from datetime import datetime, timezone

def cycle_times(sessions: list[dict]) -> list[dict]:
    """Return [{session_id, cycle_minutes}, ...] sorted asc."""
    result = []
    for s in sessions:
        start_str = s.get("createdAt", "")
        end_str   = s.get("updatedAt", "")
        if not (start_str and end_str):
            continue
        t0 = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
        result.append({
            "session_id": s["id"],
            "cycle_minutes": round((t1 - t0).total_seconds() / 60, 1),
        })
    return sorted(result, key=lambda x: x["cycle_minutes"])
```

**API note**: `updatedAt` on sessions reflects when the session record was last modified — it may lag behind the actual last trace by a few seconds due to async writes. For precise measurement, fetch all traces for the session and take `max(trace.createdAt)`.

**Calibration note (solo dev)**: Feature work typically lands in 30–120 min sessions. Quick bug-fix sessions under 15 min are healthy. Sessions over 3 h suggest either a genuinely complex task or an interrupted/forgotten thread — check the trace names to distinguish.

---

## Throughput

**Definition**: Number of completed CC sessions per calendar day.

**Source signal**: sessions API grouped by day — count sessions where `createdAt` date = target day. "Completed" is inferred (no direct `status=ended` on sessions), so count all sessions from that day.

**Curl example**:

```bash
# Sessions created today
TODAY=$(date -u +%Y-%m-%dT00:00:00Z)
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/sessions?fromTimestamp=${TODAY}&limit=100" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin).get('data', [])
print(f'Sessions today: {len(data)}')
"
```

**Python snippet**:

```python
from collections import defaultdict

def throughput_by_day(sessions: list[dict]) -> dict[str, int]:
    """Return {date_str: session_count} — count by createdAt day."""
    counts: dict[str, int] = defaultdict(int)
    for s in sessions:
        day = (s.get("createdAt") or "")[:10]
        if day:
            counts[day] += 1
    return dict(counts)
```

**API note**: Plan §7.2 mentions filtering by `status=ended` — the public sessions API does not expose a `status` field. Approximate by fetching all sessions in the window; the count is throughput.

**Calibration note (solo dev)**: 2–5 sessions per working day is a natural personal cadence. One session/day means deep-focus work. More than 8 often means many small fix sessions; check if those are reactive (errors) vs proactive (features).

---

## Lead Time (Delivery)

**Definition**: Time from session start to the point where no errors appear in the last N observations, used as a proxy for "done and stable."

**Source signal**: Python post-processing — per session, fetch all observations, sort by `startTime`, find the first time stamp after which all remaining observations are non-ERROR.

**Curl example**:

```bash
# Combine session + observation fetch for a single session
SESSION_ID="your-session-id-here"
# Step 1: get traces for session
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?sessionId=${SESSION_ID}&limit=100" \
  | python3 -m json.tool
# Step 2: for each traceId, fetch observations (use metrics.py for automation)
```

**Python snippet**:

```python
from datetime import datetime, timezone

def delivery_lead_time(
    session: dict,
    all_observations: list[dict],
    clean_tail: int = 3,
) -> float | None:
    """
    Returns seconds from session start to first point where the last
    `clean_tail` observations are all non-ERROR. None if not found.
    """
    sorted_obs = sorted(
        [o for o in all_observations if o.get("startTime")],
        key=lambda o: o["startTime"],
    )
    session_start = datetime.fromisoformat(
        session["createdAt"].replace("Z", "+00:00")
    )
    for i in range(len(sorted_obs) - clean_tail + 1):
        tail = sorted_obs[i : i + clean_tail]
        if all(o.get("level") != "ERROR" for o in tail):
            stable_ts = datetime.fromisoformat(
                sorted_obs[i]["startTime"].replace("Z", "+00:00")
            )
            return (stable_ts - session_start).total_seconds()
    return None
```

**Calibration note (solo dev)**: Delivery lead time is session-level lead time — compare it to cycle time. A large gap means the session ended but errors persisted late (possibly unresolved). Healthy sessions have delivery LT ≈ cycle time.

---

## Flow Efficiency

**Definition**: Ratio of active span time (sum of all observation durations in a session) to total session wall-clock duration, expressed as a percentage.

**Source signal**: observation-level query — each observation has `startTime` and `endTime`; sum `(endTime - startTime)` per session and divide by session cycle time.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -c "
import sys, json
from datetime import datetime
obs = json.load(sys.stdin).get('data', [])
active_s = 0.0
for o in obs:
    s = o.get('startTime',''); e = o.get('endTime','')
    if s and e:
        t0 = datetime.fromisoformat(s.replace('Z','+00:00'))
        t1 = datetime.fromisoformat(e.replace('Z','+00:00'))
        active_s += max(0, (t1 - t0).total_seconds())
print(f'Active span time: {round(active_s/60,1)} min')
"
```

**Python snippet**:

```python
from datetime import datetime, timezone

def flow_efficiency(session_cycle_seconds: float, observations: list[dict]) -> float:
    """Returns flow efficiency 0–100 %."""
    active = 0.0
    for o in observations:
        s = o.get("startTime", "")
        e = o.get("endTime", "")
        if s and e:
            t0 = datetime.fromisoformat(s.replace("Z", "+00:00"))
            t1 = datetime.fromisoformat(e.replace("Z", "+00:00"))
            active += max(0.0, (t1 - t0).total_seconds())
    if session_cycle_seconds <= 0:
        return 0.0
    return round(min(active / session_cycle_seconds * 100, 100.0), 1)
```

**API note**: Some observations may lack `endTime` if the span was never closed (e.g., abrupt session termination). Skip those or treat `endTime = startTime` to avoid skewing the metric upward.

**Calibration note (solo dev)**: Flow efficiency of 40–70 % is realistic — the rest is thinking time, reading output, or waiting for tool calls. Values above 85 % are suspicious (likely missing `endTime` on long spans). Values under 20 % in long sessions indicate a lot of idle / blocked time.

---

## Block Time

**Definition**: Total minutes in a session where consecutive span end-to-start gaps exceed 5 minutes — representing idle or waiting periods not captured by any span.

**Source signal**: window function over observations sorted by `startTime` — compute `next.startTime - current.endTime` for each consecutive pair; sum gaps > 5 min.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -c "
import sys, json
from datetime import datetime
obs = json.load(sys.stdin).get('data', [])
obs = [o for o in obs if o.get('startTime') and o.get('endTime')]
obs.sort(key=lambda o: o['startTime'])
total_block = 0.0
for i in range(len(obs)-1):
    gap_start = datetime.fromisoformat(obs[i]['endTime'].replace('Z','+00:00'))
    gap_end   = datetime.fromisoformat(obs[i+1]['startTime'].replace('Z','+00:00'))
    gap_s = (gap_end - gap_start).total_seconds()
    if gap_s > 300:
        total_block += gap_s
print(f'Block time: {round(total_block/60,1)} min')
"
```

**Python snippet**:

```python
from datetime import datetime, timezone, timedelta

def block_time_minutes(observations: list[dict], threshold_seconds: int = 300) -> float:
    """Return total block time in minutes (gaps > threshold between spans)."""
    valid = [
        o for o in observations
        if o.get("startTime") and o.get("endTime")
    ]
    valid.sort(key=lambda o: o["startTime"])
    total = 0.0
    for i in range(len(valid) - 1):
        end_cur   = datetime.fromisoformat(valid[i]["endTime"].replace("Z", "+00:00"))
        start_nxt = datetime.fromisoformat(valid[i + 1]["startTime"].replace("Z", "+00:00"))
        gap = (start_nxt - end_cur).total_seconds()
        if gap > threshold_seconds:
            total += gap
    return round(total / 60, 1)
```

**Calibration note (solo dev)**: Some block time is natural (reading docs, thinking through design, context switching to Slack). Under 20 % of session duration is healthy. Consistent high block time in afternoon sessions may indicate fatigue or interruptions rather than a code problem.

---

## Throughput by Tool

**Definition**: Number of tool-call observations per tool name, grouped by calendar day, revealing which tools dominate your workflow.

**Source signal**: observations where `type = 'SPAN'` and `name` starts with `tool-call:` or matches MCP tool naming conventions. The Stop hook emits tool observations under names like `tool-call:<ToolName>` or with a `metadata.tool_name` attribute.

**Curl example**:

```bash
FROM=$(date -u -v-7d +%Y-%m-%dT%H:%M:%SZ)
# Note: observations endpoint requires a traceId; aggregate across sessions via metrics.py
# For a single trace:
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&type=SPAN&limit=100" \
  | python3 -c "
import sys, json
from collections import Counter
obs = json.load(sys.stdin).get('data', [])
tool_obs = [o for o in obs if 'tool' in (o.get('name') or '').lower()]
counts = Counter(o.get('name','unknown') for o in tool_obs)
for name, n in counts.most_common():
    print(f'{n:4d}  {name}')
"
```

**Python snippet**:

```python
from collections import defaultdict, Counter

def throughput_by_tool(
    observations: list[dict],
    name_prefix: str = "tool",
) -> dict[str, dict[str, int]]:
    """
    Returns {date: {tool_name: count}} for tool-call observations.
    Filter by name_prefix (default: any obs whose name contains 'tool').
    """
    result: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for o in observations:
        name = o.get("name", "")
        if name_prefix.lower() not in name.lower():
            continue
        day = (o.get("startTime") or "")[:10]
        if day:
            result[day][name] += 1
    return {day: dict(counts) for day, counts in result.items()}
```

**API note**: `/api/public/observations` requires `traceId` — there is no cross-trace observation query in the public API. The `metrics.py kanban` subcommand iterates sessions → traces → observations automatically. For ad-hoc use, pass a specific `traceId`.

**Calibration note (solo dev)**: Bash and Read dominate in typical CC sessions; that is expected. A spike in a specific MCP tool (e.g., `mcp__<your-mcp>__*`) on a given day correlates with UI-heavy work. Steady high `Edit` counts signal refactoring sessions.
