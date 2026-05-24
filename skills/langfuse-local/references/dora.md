# DORA Metrics — Langfuse Mapping

**Why this matters**: DORA metrics translate your Claude Code activity into engineering-effectiveness signals — frequency of shipping, speed through the pipeline, and resilience after errors. For a solo dev the numbers calibrate *your own rhythm*, not industry quartiles.

Automated subcommand: `python scripts/metrics.py dora --since 7d`

---

## Metric Grid

| Metric | Short name | Plan ref |
|---|---|---|
| Deployment Frequency | DF | §7.1 |
| Lead Time for Changes | LT | §7.1 |
| Change Failure Rate | CFR | §7.1 |
| Mean Time to Recovery | MTTR | §7.1 |

---

## DF — Deployment Frequency

**Definition**: Count of `git push` (or deploy) events per calendar day, derived from Bash tool calls inside CC sessions.

**Source signal**: traces where `name = 'hook:PostToolUse'` and the input payload contains `git push`; alternatively, trace names matching `Claude Code - Turn *` whose observation tree has a Bash tool call with `input` containing `git push`.

Since the public API does not support full-text `contains` filter on `input`, use the tags or metadata approach — or pull a window of traces and filter client-side.

**Curl example**:

```bash
# Pull last 100 traces from the past 24 h, filter locally
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?limit=100&fromTimestamp=$(date -u -v-24H +%Y-%m-%dT%H:%M:%SZ)" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin)
traces = data.get('data', [])
print(json.dumps([t for t in traces if 'git push' in json.dumps(t.get('input',''))], indent=2))
"
```

**Python snippet** (post-processing, stdlib only):

```python
import json, sys
from datetime import date, timedelta, datetime, timezone
from collections import defaultdict

def deployment_frequency(traces: list[dict]) -> dict[str, int]:
    """Return {date_str: push_count} from filtered traces."""
    counts: dict[str, int] = defaultdict(int)
    for t in traces:
        # observations may carry tool inputs; check trace-level input too
        payload = json.dumps(t)
        if "git push" in payload:
            ts = t.get("timestamp") or t.get("createdAt", "")
            day = ts[:10] if ts else "unknown"
            counts[day] += 1
    return dict(counts)
```

**API note**: `/api/public/traces` accepts `fromTimestamp` (ISO-8601), `toTimestamp`, `limit` (max 100), `name`, `tags`, `sessionId`, `userId`. For multi-page traversal use the `page` param and loop until `data` is empty.

**Calibration note (solo dev)**: A healthy personal cadence is 1–3 pushes per working day. Zero for >3 consecutive days is a signal worth investigating (blocked? exploratory phase? vacation). Do not compare to DORA's "elite performer" (multiple deploys/day) — that benchmark targets team CI/CD pipelines.

---

## LT — Lead Time for Changes

**Definition**: Wall-clock time from the first user message in a session to the first successful `git push` Bash observation in that same session.

**Source signal**: For each `sessionId`, find the earliest observation with `role=user` or trace `createdAt`, then find the earliest observation whose `input` matches `git push` and whose output does not contain `error`/`fatal`. Delta = LT.

**Curl example**:

```bash
# Fetch all traces for a known session
SESSION_ID="your-session-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?sessionId=${SESSION_ID}&limit=100" \
  | python3 -m json.tool
```

```bash
# Fetch observations (spans) for a specific trace
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -m json.tool
```

**Python snippet**:

```python
from datetime import datetime, timezone

def lead_time_seconds(traces: list[dict], observations_by_trace: dict[str, list[dict]]) -> float | None:
    """
    traces: list of trace dicts for one sessionId, sorted by createdAt asc.
    observations_by_trace: {traceId: [obs, ...]} for each trace in the session.
    Returns seconds from session start to first successful git push, or None.
    """
    if not traces:
        return None
    session_start = datetime.fromisoformat(traces[0]["createdAt"].replace("Z", "+00:00"))
    for trace in traces:
        for obs in observations_by_trace.get(trace["id"], []):
            inp = json.dumps(obs.get("input", ""))
            out = json.dumps(obs.get("output", ""))
            if "git push" in inp and "error" not in out.lower() and "fatal" not in out.lower():
                push_ts = datetime.fromisoformat(
                    (obs.get("startTime") or obs.get("createdAt", "")).replace("Z", "+00:00")
                )
                return (push_ts - session_start).total_seconds()
    return None
```

**API note**: Observations are fetched via `/api/public/observations?traceId=<id>`. Fields of interest: `startTime`, `endTime`, `input`, `output`, `level` (DEBUG/DEFAULT/WARNING/ERROR).

**Calibration note (solo dev)**: For greenfield features expect 30–120 min. For bugfixes 5–20 min. When LT consistently exceeds 3 h on feature work, check for high block time (see `kanban.md`).

---

## CFR — Change Failure Rate

**Definition**: Percentage of pushes that are followed by a `git revert` or `git reset --hard` within 24 hours in the same or any session, indicating the change needed rollback.

**Source signal**: rolling-window query — for every "push" event, look forward 24 h across all sessions for a revert/reset Bash call.

**Curl example**:

```bash
# Pull 24-h window; client-side pair pushes vs reverts
FROM=$(date -u -v-24H +%Y-%m-%dT%H:%M:%SZ)
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?limit=100&fromTimestamp=${FROM}" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin)['data']
pushes  = [t for t in data if 'git push'  in json.dumps(t)]
reverts = [t for t in data if ('git revert' in json.dumps(t) or 'git reset --hard' in json.dumps(t))]
total = len(pushes)
cfr = round(len(reverts) / total * 100, 1) if total else 0
print(f'Pushes: {total}, Reverts/resets: {len(reverts)}, CFR: {cfr}%')
"
```

**Python snippet**:

```python
from datetime import datetime, timezone, timedelta

def change_failure_rate(all_traces: list[dict]) -> float:
    """
    Returns CFR as a float 0–100.
    Matches reverts to any push within the prior 24 h.
    """
    def contains(t: dict, needle: str) -> bool:
        return needle in json.dumps(t)

    pushes  = [t for t in all_traces if contains(t, "git push")]
    reverts = [t for t in all_traces if contains(t, "git revert") or contains(t, "git reset --hard")]

    if not pushes:
        return 0.0

    matched = 0
    for rev in reverts:
        rev_ts = datetime.fromisoformat(rev["createdAt"].replace("Z", "+00:00"))
        for push in pushes:
            push_ts = datetime.fromisoformat(push["createdAt"].replace("Z", "+00:00"))
            if timedelta(0) < (rev_ts - push_ts) < timedelta(hours=24):
                matched += 1
                break  # count the revert once

    return round(matched / len(pushes) * 100, 1)
```

**API note**: Plan §7.1 sketches `substring(input,'git push')` — the public REST API has no server-side substring filter on `input`. Pull a time window and filter client-side as shown. For large history, paginate with `page=1,2,...` until `data=[]`.

**Calibration note (solo dev)**: Solo CFR below 15 % is healthy. Spikes above 30 % in a week often correlate with skipping test runs or shipping under pressure. Track the trend, not the single data point.

---

## MTTR — Mean Time to Recovery

**Definition**: Time between the first `ERROR`-level observation in a session and the next `OK` (non-error) observation on the same `sessionId`, averaged across all error episodes in the window.

**Source signal**: observation-level query using the `level` field. Langfuse observations carry a `level` attribute (`DEBUG`, `DEFAULT`, `WARNING`, `ERROR`). Pair consecutive observations within the same trace/session.

**Curl example**:

```bash
# Fetch observations with ERROR level for a trace
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -c "
import sys, json
obs = json.load(sys.stdin).get('data', [])
errors = [o for o in obs if o.get('level') == 'ERROR']
print(f'{len(errors)} ERROR observations')
for e in errors:
    print(e.get('startTime'), e.get('name'), str(e.get('output',''))[:120])
"
```

**Python snippet**:

```python
from datetime import datetime, timezone

def mttr_seconds(observations: list[dict]) -> float | None:
    """
    observations: all obs for one session, sorted by startTime asc.
    Returns mean seconds between first ERROR and next non-ERROR ob, or None.
    """
    sorted_obs = sorted(
        [o for o in observations if o.get("startTime")],
        key=lambda o: o["startTime"],
    )
    episodes: list[float] = []
    i = 0
    while i < len(sorted_obs):
        if sorted_obs[i].get("level") == "ERROR":
            error_ts = datetime.fromisoformat(sorted_obs[i]["startTime"].replace("Z", "+00:00"))
            # find next non-error
            for j in range(i + 1, len(sorted_obs)):
                if sorted_obs[j].get("level") != "ERROR":
                    ok_ts = datetime.fromisoformat(sorted_obs[j]["startTime"].replace("Z", "+00:00"))
                    episodes.append((ok_ts - error_ts).total_seconds())
                    i = j
                    break
            else:
                break  # no recovery found in window
        i += 1
    return sum(episodes) / len(episodes) if episodes else None
```

**API note**: `/api/public/observations` accepts `traceId`, `name`, `type`, `fromStartTime`, `toStartTime`, `limit` (max 100). There is no direct `level=ERROR` filter in the public API — pull all observations for the relevant traces and filter client-side. To get all observations across a session, iterate traces for the session then fetch observations per trace.

**Calibration note (solo dev)**: MTTR under 5 min means you catch and fix errors within the same CC turn. 5–20 min is normal (need to read the error, adjust prompt or code). Over 30 min consistently hints at recurring error patterns worth adding to a troubleshooting runbook.
