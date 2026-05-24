# AI-Engineering Metrics & Benchmark Patterns — Langfuse Mapping

**Why this matters**: These metrics surface the health of the AI layer itself — how fast tools respond, whether the prompt cache is working, how much a session costs, and whether today's numbers diverged from your normal baseline. For a solo dev this is your personal observability dashboard, not an SLA report.

Automated subcommands:
- `python scripts/metrics.py tool-latency --window 60min`
- `python scripts/metrics.py anomaly --window 24h --baseline 7d`
- `python scripts/metrics.py cost --since 7d --group-by day`

---

## Metric Grid

| Metric | Unit | Plan ref |
|---|---|---|
| Tool call latency (p50/p95/p99 by tool) | ms | §7.3 |
| Token velocity | tokens/min | §7.3 |
| Cache hit ratio | % | §7.3 |
| Retry rate per tool | count/session | §7.3 |
| Subagent fan-out | SubagentStop count/session | §7.3 |
| Hook failure rate | % exits ≠ 0 | §7.3 |
| Session compaction | turns/session | §7.3 |
| Cost per session | USD | §7.3 |
| A/B benchmark (with/without skill) | delta tokens + duration | §7.4 |
| Model A vs Model B | delta by userId tag | §7.4 |
| Day-over-day deviation | z-score vs 7-day mean | §7.4 |
| Cost regression | USD/day trend | §7.4 |
| Prompt cache health regression | cache_hit_ratio trend | §7.4 |

---

## Tool Call Latency (p50 / p95 / p99 by tool)

**Definition**: Distribution of span durations for tool-call observations, split by tool name, across a time window.

**Source signal**: observations where `name` contains `tool` or the observation type is `SPAN`; `endTime - startTime` per observation, grouped by `name`.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&type=SPAN&limit=100" \
  | python3 -c "
import sys, json, statistics
from datetime import datetime
obs = json.load(sys.stdin).get('data', [])
by_tool: dict = {}
for o in obs:
    name = o.get('name','')
    if 'tool' not in name.lower():
        continue
    s = o.get('startTime',''); e = o.get('endTime','')
    if not (s and e):
        continue
    t0 = datetime.fromisoformat(s.replace('Z','+00:00'))
    t1 = datetime.fromisoformat(e.replace('Z','+00:00'))
    ms = (t1 - t0).total_seconds() * 1000
    by_tool.setdefault(name, []).append(ms)
for name, vals in sorted(by_tool.items()):
    vals.sort()
    n = len(vals)
    p50 = vals[n//2]
    p95 = vals[int(n*0.95)]
    p99 = vals[min(int(n*0.99), n-1)]
    print(f'{name[:40]:40s}  p50={p50:.0f}ms  p95={p95:.0f}ms  p99={p99:.0f}ms  n={n}')
"
```

**Python snippet**:

```python
from datetime import datetime
from collections import defaultdict

def tool_latency_percentiles(observations: list[dict]) -> dict[str, dict[str, float]]:
    """
    Returns {tool_name: {p50, p95, p99, n}} in milliseconds.
    """
    by_tool: dict[str, list[float]] = defaultdict(list)
    for o in observations:
        name = o.get("name", "")
        if "tool" not in name.lower():
            continue
        s = o.get("startTime", ""); e = o.get("endTime", "")
        if not (s and e):
            continue
        t0 = datetime.fromisoformat(s.replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(e.replace("Z", "+00:00"))
        ms = max(0.0, (t1 - t0).total_seconds() * 1000)
        by_tool[name].append(ms)

    result = {}
    for name, vals in by_tool.items():
        vals.sort()
        n = len(vals)
        result[name] = {
            "p50": vals[n // 2],
            "p95": vals[int(n * 0.95)],
            "p99": vals[min(int(n * 0.99), n - 1)],
            "n":   n,
        }
    return result
```

**Calibration note (solo dev)**: Bash tool p50 under 500 ms is healthy (most commands finish fast). MCP tool p50 under 2 s is fine. p95 above 10 s for any tool warrants investigation — check if it's a network call or a slow subprocess.

---

## Token Velocity

**Definition**: Total input + output tokens consumed in a session divided by session wall-clock duration in minutes.

**Source signal**: Generation observations carry `usage` (or `usage_details`) with `input_tokens`, `output_tokens`, `total_tokens`. The Stop hook populates these from the Anthropic SDK response.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&type=GENERATION&limit=100" \
  | python3 -c "
import sys, json
obs = json.load(sys.stdin).get('data', [])
total_in = sum(o.get('usage',{}).get('input',0) or 0 for o in obs)
total_out = sum(o.get('usage',{}).get('output',0) or 0 for o in obs)
print(f'input_tokens={total_in}  output_tokens={total_out}  total={total_in+total_out}')
"
```

**Python snippet**:

```python
from datetime import datetime

def token_velocity(session: dict, generations: list[dict]) -> float:
    """Returns tokens per minute for the session."""
    total_tokens = 0
    for g in generations:
        usage = g.get("usage") or {}
        total_tokens += (usage.get("input") or 0) + (usage.get("output") or 0)
    start_str = session.get("createdAt", "")
    end_str   = session.get("updatedAt", "")
    if not (start_str and end_str):
        return 0.0
    t0 = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
    t1 = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
    minutes = max((t1 - t0).total_seconds() / 60, 0.01)
    return round(total_tokens / minutes, 1)
```

**API note**: Fetch Generation observations via `/api/public/observations?traceId=<id>&type=GENERATION`. The `usage` field structure mirrors the Langfuse SDK schema: `{input: int, output: int, total: int, unit: "TOKENS"}`.

**Calibration note (solo dev)**: 500–2000 tokens/min is typical for active coding sessions (heavy back-and-forth). Under 200 tokens/min suggests a thinking-heavy or blocked session. Over 5000 tokens/min may indicate a runaway loop or very large context.

---

## Cache Hit Ratio

**Definition**: Fraction of input tokens served from the prompt cache (`cache_read_input_tokens / input_tokens`), indicating prompt cache effectiveness.

**Source signal**: Generation observations — `usage_details` (or `usageDetails`) field carries `cache_read_input_tokens` and `cache_creation_input_tokens` alongside `input_tokens` when the Anthropic SDK populates them.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&type=GENERATION&limit=100" \
  | python3 -c "
import sys, json
obs = json.load(sys.stdin).get('data', [])
read, total_in = 0, 0
for o in obs:
    ud = o.get('usageDetails') or o.get('usage_details') or {}
    read     += ud.get('cache_read_input_tokens', 0) or 0
    total_in += (o.get('usage') or {}).get('input', 0) or 0
ratio = round(read / total_in * 100, 1) if total_in else 0
print(f'Cache hit ratio: {ratio}%  (cache_read={read} / input={total_in})')
"
```

**Python snippet**:

```python
def cache_hit_ratio(generations: list[dict]) -> float:
    """Returns cache hit ratio 0–100 %."""
    cache_read = 0
    input_tokens = 0
    for g in generations:
        ud = g.get("usageDetails") or g.get("usage_details") or {}
        cache_read   += ud.get("cache_read_input_tokens", 0) or 0
        usage = g.get("usage") or {}
        input_tokens += usage.get("input", 0) or 0
    if input_tokens == 0:
        return 0.0
    return round(cache_read / input_tokens * 100, 1)
```

**Calibration note (solo dev)**: Cache hit ratios above 50 % in long sessions are excellent — the system prompt and static context are being reused. A ratio that drops suddenly over several days usually means the system prompt changed (skill updated, CLAUDE.md edited), invalidating the cache. Track this trend as a proxy for prompt stability.

---

## Retry Rate per Tool

**Definition**: Number of times the same tool is called more than twice within 60 seconds on the same session, indicating model confusion or repeated failures.

**Source signal**: window query over tool-call observations within a session — group by `(tool_name, window_60s)` and count groups with more than 2 members.

**Curl example**:

```bash
# Fetch tool spans for a trace and find rapid repeats
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -c "
import sys, json
from datetime import datetime
obs = json.load(sys.stdin).get('data', [])
obs.sort(key=lambda o: o.get('startTime',''))
retries = 0
prev = {}
for o in obs:
    name = o.get('name','')
    ts_str = o.get('startTime','')
    if not ts_str or 'tool' not in name.lower():
        continue
    ts = datetime.fromisoformat(ts_str.replace('Z','+00:00'))
    if name in prev:
        gap = (ts - prev[name]).total_seconds()
        if gap < 60:
            retries += 1
    prev[name] = ts
print(f'Rapid retries (<60s same tool): {retries}')
"
```

**Python snippet**:

```python
from datetime import datetime, timedelta
from collections import defaultdict

def retry_rate(observations: list[dict], window_seconds: int = 60) -> dict[str, int]:
    """
    Returns {tool_name: retry_count} — count of calls within `window_seconds`
    of the previous call of the same tool.
    """
    tool_obs: dict[str, list[datetime]] = defaultdict(list)
    for o in observations:
        name = o.get("name", "")
        if "tool" not in name.lower():
            continue
        ts_str = o.get("startTime", "")
        if ts_str:
            tool_obs[name].append(datetime.fromisoformat(ts_str.replace("Z", "+00:00")))

    retries: dict[str, int] = {}
    for name, timestamps in tool_obs.items():
        timestamps.sort()
        count = 0
        for i in range(1, len(timestamps)):
            if (timestamps[i] - timestamps[i - 1]).total_seconds() < window_seconds:
                count += 1
        retries[name] = count
    return retries
```

**Calibration note (solo dev)**: Zero retries per session is ideal. One or two rapid Bash retries is fine (e.g., re-running after a fix). Five or more rapid retries on a single tool in one session suggests the model is stuck in a loop — worth reading that session's trace in the UI.

---

## Subagent Fan-Out

**Definition**: Number of `SubagentStop` hook events per session, indicating how many parallel subagent threads were spawned.

**Source signal**: traces or observations whose `name` matches `hook:SubagentStop` within a session.

**Curl example**:

```bash
SESSION_ID="your-session-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?sessionId=${SESSION_ID}&name=hook%3ASubagentStop&limit=100" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin).get('data', [])
print(f'SubagentStop events: {len(data)}')
"
```

**Python snippet**:

```python
def subagent_fanout(traces: list[dict]) -> int:
    """Count SubagentStop traces in a session."""
    return sum(1 for t in traces if "SubagentStop" in (t.get("name") or ""))
```

**API note**: `/api/public/traces` accepts `name` as an exact-match filter. Use `name=hook:SubagentStop` (URL-encode the colon as `%3A`).

**Calibration note (solo dev)**: Most sessions have 0 subagent fan-out (single-agent mode). Sessions with 3–10 indicate orchestrated parallel work. More than 20 in a single session may inflate token costs significantly — check cost for that session.

---

## Hook Failure Rate

**Definition**: Percentage of Bash tool observations whose output indicates a non-zero exit code, representing shell command failures.

**Source signal**: observations of type SPAN where `name` contains `Bash` or `tool-call:Bash`; check `output` for `exit_code != 0` patterns or `level = ERROR`.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&limit=100" \
  | python3 -c "
import sys, json
obs = json.load(sys.stdin).get('data', [])
bash_obs = [o for o in obs if 'bash' in (o.get('name') or '').lower() or 'Bash' in (o.get('name') or '')]
errors = [o for o in bash_obs if o.get('level') == 'ERROR' or 'exit_code' in json.dumps(o.get('output',''))]
total = len(bash_obs)
rate = round(len(errors) / total * 100, 1) if total else 0
print(f'Bash calls: {total}, failures: {len(errors)}, failure rate: {rate}%')
"
```

**Python snippet**:

```python
def hook_failure_rate(observations: list[dict]) -> float:
    """Returns % of Bash observations that are ERROR level."""
    bash = [
        o for o in observations
        if "bash" in (o.get("name") or "").lower()
    ]
    if not bash:
        return 0.0
    errors = [o for o in bash if o.get("level") == "ERROR"]
    return round(len(errors) / len(bash) * 100, 1)
```

**Calibration note (solo dev)**: 5–15 % failure rate is normal (typos, exploratory commands that intentionally fail). Above 30 % consistently means either the model is guessing commands or the environment has systemic issues (missing tools, permission problems).

---

## Session Compaction (Turns per Session)

**Definition**: Distribution of trace count per session — a proxy for session length in turns, since each CC turn produces one trace.

**Source signal**: sessions API + traces API — count `trace.count` per session.

**Curl example**:

```bash
SESSION_ID="your-session-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?sessionId=${SESSION_ID}&limit=100" \
  | python3 -c "
import sys, json
data = json.load(sys.stdin).get('data', [])
print(f'Turns (traces) in session: {len(data)}')
"
```

**Python snippet**:

```python
from collections import defaultdict

def turns_per_session(traces: list[dict]) -> dict[str, int]:
    """Returns {session_id: trace_count}."""
    counts: dict[str, int] = defaultdict(int)
    for t in traces:
        sid = t.get("sessionId", "unknown")
        counts[sid] += 1
    return dict(counts)
```

**Calibration note (solo dev)**: 5–30 turns per session is typical for feature work. Over 60 turns means either a very long session or context-compaction events mid-session (Claude Code auto-compacts at ~95 % context). Very short sessions (1–3 turns) are quick questions or retried sessions.

---

## Cost per Session

**Definition**: USD cost of a session, computed from token usage multiplied by model-specific prices.

**Source signal**: Generation observations `usage.input + usage.output` tokens, joined with a price table keyed on `model` field of the generation.

**Curl example**:

```bash
TRACE_ID="your-trace-id-here"
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/observations?traceId=${TRACE_ID}&type=GENERATION&limit=100" \
  | python3 -c "
import sys, json

# Prices per million tokens (USD) — update as Anthropic publishes changes
PRICES = {
    'claude-sonnet-4-6': {'input': 3.0,  'output': 15.0},
    'claude-opus-4':     {'input': 15.0, 'output': 75.0},
    'claude-haiku-3-5':  {'input': 0.8,  'output': 4.0},
}
DEFAULT_PRICE = {'input': 3.0, 'output': 15.0}

obs = json.load(sys.stdin).get('data', [])
cost = 0.0
for o in obs:
    model = o.get('model') or ''
    p = next((v for k, v in PRICES.items() if k in model), DEFAULT_PRICE)
    usage = o.get('usage') or {}
    inp = usage.get('input', 0) or 0
    out = usage.get('output', 0) or 0
    cost += (inp * p['input'] + out * p['output']) / 1_000_000
print(f'Estimated cost: \${cost:.4f}')
"
```

**Python snippet**:

```python
PRICES: dict[str, dict[str, float]] = {
    "claude-sonnet-4-6": {"input": 3.0,  "output": 15.0},
    "claude-opus-4":     {"input": 15.0, "output": 75.0},
    "claude-haiku-3-5":  {"input": 0.8,  "output": 4.0},
}
DEFAULT_PRICE = {"input": 3.0, "output": 15.0}

def cost_usd(generations: list[dict]) -> float:
    """Returns estimated USD cost for a list of generation observations."""
    total = 0.0
    for g in generations:
        model = g.get("model") or ""
        p = next(
            (v for k, v in PRICES.items() if k in model),
            DEFAULT_PRICE,
        )
        usage = g.get("usage") or {}
        inp = usage.get("input", 0) or 0
        out = usage.get("output", 0) or 0
        total += (inp * p["input"] + out * p["output"]) / 1_000_000
    return round(total, 6)
```

**Calibration note (solo dev)**: A typical 30-turn session on Sonnet costs $0.05–$0.30. Long orchestrated sessions with subagents can reach $1–$3. Track the weekly trend — sudden spikes often indicate a runaway loop or an unexpectedly large context. Update `PRICES` in the snippet when Anthropic publishes pricing changes.

---

## A/B Benchmark — With vs Without Skill

**Definition**: Compare token usage, latency, and output quality for the same prompt distribution run with and without a skill loaded, tagged in Langfuse for grouping.

**Pattern** (`bench.py`):
1. Tag each run with `skill=<name>:v<ver>` and `mode=with|without`.
2. Run both variants; Langfuse traces land under the same `userId` with differing tags.
3. Query traces by tag, compare token totals and durations.

**Curl example**:

```bash
# Fetch traces tagged with a specific skill benchmark
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?tags=mode%3Awith&limit=50" \
  | python3 -m json.tool

curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?tags=mode%3Awithout&limit=50" \
  | python3 -m json.tool
```

**Python snippet**:

```python
def ab_delta(with_traces: list[dict], without_traces: list[dict]) -> dict:
    """Compute delta between with-skill and without-skill runs."""
    def total_tokens(traces: list[dict]) -> int:
        return sum(
            (t.get("usage") or {}).get("totalCost", 0) or 0
            for t in traces
        )

    def avg_duration_s(traces: list[dict]) -> float:
        durs = []
        for t in traces:
            s = t.get("createdAt", ""); e = t.get("updatedAt", "")
            if s and e:
                from datetime import datetime
                t0 = datetime.fromisoformat(s.replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(e.replace("Z", "+00:00"))
                durs.append((t1 - t0).total_seconds())
        return sum(durs) / len(durs) if durs else 0.0

    return {
        "n_with":           len(with_traces),
        "n_without":        len(without_traces),
        "avg_duration_with_s":    round(avg_duration_s(with_traces), 1),
        "avg_duration_without_s": round(avg_duration_s(without_traces), 1),
    }
```

**API note**: `/api/public/traces` accepts `tags` as a comma-separated list. Tags are set via the SDK at trace creation time (the Stop hook can inject them via `metadata`).

---

## Model A vs Model B

**Definition**: Compare metrics across two model variants by tagging traces with `userId=sonnet` vs `userId=opus` (or equivalent), then querying grouped by `userId`.

**Curl example**:

```bash
curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?userId=sonnet&limit=50" \
  | python3 -m json.tool

curl -s -u "$PK:$SK" \
  "http://localhost:3000/api/public/traces?userId=opus&limit=50" \
  | python3 -m json.tool
```

**Calibration note (solo dev)**: Use this when evaluating whether upgrading to Opus for a task class is worth the cost delta. Set `LANGFUSE_USER_ID` env var before the session to tag it.

---

## Day-over-Day Deviation

**Definition**: Compare today's key metrics (tool latency p95, token velocity, cost) against the rolling 7-day mean; flag metrics that deviate by more than 2 standard deviations.

**Pattern** (`metrics.py anomaly --window 24h --baseline 7d`):

```python
import statistics

def detect_anomalies(
    today_vals: dict[str, float],
    baseline_series: dict[str, list[float]],
    z_threshold: float = 2.0,
) -> list[dict]:
    """
    today_vals: {metric_name: today_value}
    baseline_series: {metric_name: [value_day-7, ..., value_day-1]}
    Returns list of {metric, today, mean, stdev, z_score} for anomalies.
    """
    anomalies = []
    for metric, today in today_vals.items():
        series = baseline_series.get(metric, [])
        if len(series) < 3:
            continue  # not enough baseline data
        mean = statistics.mean(series)
        stdev = statistics.stdev(series)
        if stdev == 0:
            continue
        z = (today - mean) / stdev
        if abs(z) >= z_threshold:
            anomalies.append({
                "metric": metric,
                "today":  round(today, 3),
                "mean":   round(mean, 3),
                "stdev":  round(stdev, 3),
                "z_score": round(z, 2),
            })
    return anomalies
```

**Calibration note (solo dev)**: A z-score above 2 warrants a look; above 3 is a genuine anomaly. Common triggers: a new MCP server added (tool latency up), a CLAUDE.md change (cache hit ratio down), or an unusually long debugging session (cost spike).

---

## Cost Regression

**Definition**: Trend of USD cost per day over a window, manually flagged if cost is rising week-over-week without a corresponding increase in throughput.

**Pattern** (`metrics.py cost --since 7d --group-by day`): compute `cost_usd` per session, aggregate by day, print a markdown table. Review weekly — the human judgment call is whether cost growth is buying proportional output.

**Calibration note (solo dev)**: No automated threshold — this is a narrative review. If cost/day doubles but session throughput stays flat, investigate what's consuming tokens (large contexts, runaway subagents, or heavy read-file calls on large codebases).

---

## Prompt Cache Health Regression

**Definition**: Downward trend in `cache_hit_ratio` over days, indicating that the prompt cache is being invalidated repeatedly.

**Pattern**: run `cache_hit_ratio` per day over the past week using daily session data. Plot or tabulate. A drop of >20 percentage points over 3 consecutive days is a regression signal.

**Common causes**: system prompt edited (CLAUDE.md or skill description changed), new session-level context injected that displaces cached content, model upgrade invalidating existing cache entries.

**Calibration note (solo dev)**: If cache hit drops after you edited a skill, that is expected and will recover within 1–2 sessions as the new prompt warms up. Sustained low cache hit (under 20 %) after a week of stable prompts suggests the context window is too dynamic — consider pinning more static content at the top of system prompts.
