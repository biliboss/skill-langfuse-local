#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
metrics.py — All-in-one Langfuse metrics CLI for langfuse-local skill.

Subcommands:
  dora            §7.1 DORA engineering-effectiveness metrics
  kanban          §7.2 Kanban / flow metrics
  tool-latency    §7.3 AI-engineering tool latency by tool name
  anomaly         §7.4 Day-over-day deviation detection (2σ flag)
  cost            §7.3 Token usage × model price breakdown
  sessions-summary  Session-level summary table

Common flags:
  --json          Emit JSON instead of markdown table
  --limit N       Total result cap (default 100; paginated in chunks of 100)
  --base-url URL  Override LANGFUSE_BASE_URL
  --public-key K  Override LANGFUSE_PUBLIC_KEY
  --secret-key K  Override LANGFUSE_SECRET_KEY

Usage examples:
  python3.12 metrics.py dora --since 7d
  python3.12 metrics.py kanban --since 24h --json
  python3.12 metrics.py tool-latency --window 60min
  python3.12 metrics.py anomaly --window 24h --baseline 7d
  python3.12 metrics.py cost --since 7d --group-by day
  python3.12 metrics.py sessions-summary --since 24h

Data source: Langfuse API (HTTP Basic pk:sk).
Self-contained — no other data sources beyond Langfuse public API.
"""

# ──────────────────────────────────────────────
# 0. Imports — stdlib + urllib only (zero extra deps)
# ──────────────────────────────────────────────
import argparse
import base64
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

# ──────────────────────────────────────────────
# 1. Price table — edit when Anthropic changes pricing
# Prices in USD per 1 000 000 tokens
# ──────────────────────────────────────────────
# EDIT-ME: verify pricing against https://www.anthropic.com/pricing
MODEL_PRICES: dict[str, dict[str, float]] = {
    "claude-opus-4-5": {"input": 15.0, "output": 75.0, "cache_write": 18.75, "cache_read": 1.50},
    "claude-opus-4-1": {"input": 15.0, "output": 75.0, "cache_write": 18.75, "cache_read": 1.50},
    "claude-sonnet-4-6": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.30},
    "claude-sonnet-4-5": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.30},
    "claude-haiku-4-5": {"input": 0.80, "output": 4.00, "cache_write": 1.00, "cache_read": 0.08},
    "claude-haiku-3-5": {"input": 0.80, "output": 4.00, "cache_write": 1.00, "cache_read": 0.08},
    "_default": {"input": 3.0, "output": 15.0, "cache_write": 3.75, "cache_read": 0.30},
}


# ──────────────────────────────────────────────
# 2. Duration parser
# ──────────────────────────────────────────────
def parse_duration(s: str) -> timedelta:
    """
    Parse human-readable duration strings into timedelta.

    Supported formats:
      7d, 24h, 60min, 30s, 2w

    Examples:
      parse_duration("7d")    -> timedelta(days=7)
      parse_duration("60min") -> timedelta(minutes=60)
      parse_duration("24h")   -> timedelta(hours=24)
    """
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(d|h|min|s|w)", s.strip().lower())
    if not m:
        raise argparse.ArgumentTypeError(
            f"Invalid duration '{s}'. Use: 7d, 24h, 60min, 30s, 2w"
        )
    n, unit = float(m.group(1)), m.group(2)
    if unit == "d":
        return timedelta(days=n)
    if unit == "w":
        return timedelta(weeks=n)
    if unit == "h":
        return timedelta(hours=n)
    if unit == "min":
        return timedelta(minutes=n)
    if unit == "s":
        return timedelta(seconds=n)
    raise argparse.ArgumentTypeError(f"Unknown unit '{unit}'")


def iso_range(duration: timedelta) -> tuple[str, str]:
    """Return (from_iso, to_iso) for the window ending now."""
    now = datetime.now(timezone.utc)
    start = now - duration
    return start.strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%dT%H:%M:%SZ")


# ──────────────────────────────────────────────
# 3. Credential resolution — LAZY (call inside subcommands)
# ──────────────────────────────────────────────
def resolve_creds(
    base_url: Optional[str] = None,
    public_key: Optional[str] = None,
    secret_key: Optional[str] = None,
) -> tuple[str, str, str]:
    """
    Resolve Langfuse credentials with this priority order:
      1. Explicit CLI flags (already passed as arguments)
      2. LANGFUSE_* env vars already in process
      3. envless exec -- env  (subprocess)
      4. <skill_root>/references/creds.md

    Returns (base_url, public_key, secret_key).
    Raises SystemExit with actionable message if keys still missing.
    """
    # 1. CLI flags already provided
    bu = base_url
    pk = public_key
    sk = secret_key

    # 2. Process env vars
    bu = bu or os.environ.get("LANGFUSE_BASE_URL")
    pk = pk or os.environ.get("LANGFUSE_PUBLIC_KEY")
    sk = sk or os.environ.get("LANGFUSE_SECRET_KEY")

    # 3. envless exec -- env
    if not (pk and sk):
        try:
            result = subprocess.run(
                ["envless", "exec", "--", "env"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if line.startswith("LANGFUSE_BASE_URL=") and not bu:
                        bu = line.split("=", 1)[1]
                    elif line.startswith("LANGFUSE_PUBLIC_KEY=") and not pk:
                        pk = line.split("=", 1)[1]
                    elif line.startswith("LANGFUSE_SECRET_KEY=") and not sk:
                        sk = line.split("=", 1)[1]
        except FileNotFoundError:
            pass  # envless not installed — continue to creds.md
        except subprocess.TimeoutExpired:
            print("WARN: envless timed out, falling back to creds.md", file=sys.stderr)

    # 4. references/creds.md fallback
    if not (pk and sk):
        skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        creds_file = os.path.join(skill_root, "references", "creds.md")
        if os.path.isfile(creds_file):
            with open(creds_file) as f:
                for line in f:
                    line = line.strip()
                    if "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if k == "LANGFUSE_PUBLIC_KEY" and not pk:
                        pk = v
                    elif k == "LANGFUSE_SECRET_KEY" and not sk:
                        sk = v
                    elif k == "LANGFUSE_BASE_URL" and not bu:
                        bu = v

    bu = bu or "http://localhost:3000"

    if not pk or not sk:
        print(
            "ERROR: LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not found.\n"
            "  Sources tried (in order):\n"
            "    1. --public-key / --secret-key CLI flags\n"
            "    2. LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY env vars\n"
            "    3. envless exec -- env\n"
            "    4. <skill_root>/references/creds.md  (next to this script's parent dir)\n"
            "  Fix: run `envless set LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-...`",
            file=sys.stderr,
        )
        sys.exit(1)

    return bu, pk, sk


# ──────────────────────────────────────────────
# 4. HTTP helpers
# ──────────────────────────────────────────────
def _basic_auth_header(pk: str, sk: str) -> str:
    token = base64.b64encode(f"{pk}:{sk}".encode()).decode()
    return f"Basic {token}"


def _api_get(
    base_url: str,
    pk: str,
    sk: str,
    path: str,
    params: Optional[dict] = None,
) -> Any:
    """
    Single GET to Langfuse API. Returns parsed JSON body.
    Raises SystemExit on HTTP error (with body for debugging).
    """
    url = base_url.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": _basic_auth_header(pk, sk),
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print(f"ERROR: HTTP {e.code} on {url}\n{body[:500]}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"ERROR: Cannot reach {base_url} — {e.reason}", file=sys.stderr)
        print("  Is the Langfuse stack running? Try: bash scripts/up.sh", file=sys.stderr)
        sys.exit(1)


def fetch_paginated(
    base_url: str,
    pk: str,
    sk: str,
    path: str,
    params: dict,
    total_limit: int = 100,
) -> list[dict]:
    """
    Paginate through Langfuse API (max 100 per page per API constraint).
    Stops at total_limit items or when all pages consumed.

    §7 note: total_limit is the user-facing cap; page size is always 100.
    """
    items: list[dict] = []
    page = 1
    page_size = min(100, total_limit)

    while True:
        p = dict(params)
        p["page"] = page
        p["limit"] = page_size
        body = _api_get(base_url, pk, sk, path, p)

        data = body.get("data", [])
        items.extend(data)

        meta = body.get("meta", {})
        total_pages = meta.get("totalPages", 1)

        if page >= total_pages or len(items) >= total_limit:
            break
        page += 1

    return items[:total_limit]


# ──────────────────────────────────────────────
# 5. Output helpers
# ──────────────────────────────────────────────
def emit(rows: list[dict], headers: list[str], as_json: bool) -> None:
    """
    Shared output: either JSON array or markdown table.
    Avoids duplicating formatting across all six subcommands.
    """
    if as_json:
        print(json.dumps(rows, indent=2, default=str))
        return

    if not rows:
        print("*(no data)*")
        return

    # markdown table
    col_widths = [len(h) for h in headers]
    for row in rows:
        for i, h in enumerate(headers):
            col_widths[i] = max(col_widths[i], len(str(row.get(h, ""))))

    def _row_str(vals: list) -> str:
        cells = [str(v).ljust(col_widths[i]) for i, v in enumerate(vals)]
        return "| " + " | ".join(cells) + " |"

    print(_row_str(headers))
    print("| " + " | ".join("-" * w for w in col_widths) + " |")
    for row in rows:
        print(_row_str([row.get(h, "") for h in headers]))


def _percentile(sorted_vals: list[float], p: float) -> float:
    """
    Linear interpolation percentile.
    p in [0, 100].
    """
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    idx = (p / 100) * (n - 1)
    lo = int(idx)
    hi = min(lo + 1, n - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    # Handle Z and +00:00 suffixes
    s = s.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


# ──────────────────────────────────────────────
# 6. Subcommand: dora
# ──────────────────────────────────────────────
def cmd_dora(args: argparse.Namespace) -> None:
    """
    DORA metrics derived from Langfuse traces.
    §7.1: Deployment Frequency, Lead Time, Change Failure Rate, MTTR.

    Example:
      python3.12 metrics.py dora --since 7d
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    from_ts, to_ts = iso_range(parse_duration(args.since))

    # Fetch traces for the window
    traces = fetch_paginated(
        bu, pk, sk,
        "/api/public/traces",
        {"fromTimestamp": from_ts, "toTimestamp": to_ts},
        total_limit=args.limit,
    )

    # §7.1 Deployment Frequency:
    # traces where name='hook:PostToolUse' AND input mentions 'git push', grouped by day
    push_days: dict[str, int] = {}
    for t in traces:
        name = t.get("name", "")
        inp = json.dumps(t.get("input") or "").lower()
        if ("posttooluse" in name.lower() or "bash" in name.lower()) and "git push" in inp:
            day = (t.get("timestamp") or t.get("createdAt") or "")[:10]
            if day:
                push_days[day] = push_days.get(day, 0) + 1

    total_days = max(parse_duration(args.since).days, 1)
    deploy_freq = sum(push_days.values()) / total_days

    # §7.1 Lead Time: per session — first prompt timestamp to first git push in same session
    sessions_first_push: dict[str, Optional[datetime]] = {}
    sessions_first_prompt: dict[str, Optional[datetime]] = {}
    for t in traces:
        sid = t.get("sessionId") or "_nosession"
        ts = _parse_iso(t.get("timestamp") or t.get("createdAt"))
        if ts is None:
            continue
        inp = json.dumps(t.get("input") or "").lower()
        is_push = ("bash" in (t.get("name") or "").lower() or "posttooluse" in (t.get("name") or "").lower()) and "git push" in inp
        if is_push:
            existing_push = sessions_first_push.get(sid)
            if existing_push is None or ts < existing_push:
                sessions_first_push[sid] = ts
        else:
            existing_prompt = sessions_first_prompt.get(sid)
            if existing_prompt is None or ts < existing_prompt:
                sessions_first_prompt[sid] = ts

    lead_times_seconds: list[float] = []
    for sid, push_ts in sessions_first_push.items():
        prompt_ts = sessions_first_prompt.get(sid)
        if push_ts is None or prompt_ts is None:
            continue
        delta = (push_ts - prompt_ts).total_seconds()
        if delta >= 0:
            lead_times_seconds.append(delta)

    avg_lead_time_min = (sum(lead_times_seconds) / len(lead_times_seconds) / 60) if lead_times_seconds else 0

    # §7.1 Change Failure Rate: % of push sessions followed by 'git revert'/'git reset --hard' within 24h
    # Post-process: find sessions with push, check if a revert trace follows within 24h
    push_sessions = set(sessions_first_push.keys())
    reverts = 0
    for t in traces:
        sid = t.get("sessionId") or "_nosession"
        inp = json.dumps(t.get("input") or "").lower()
        if sid in push_sessions and ("git revert" in inp or "git reset" in inp and "--hard" in inp):
            reverts += 1
    push_total = len(push_sessions)
    cfr = (reverts / push_total * 100) if push_total else 0

    # §7.1 MTTR: time between first ERROR trace and next OK trace on same sessionId
    session_errors: dict[str, Optional[datetime]] = {}
    session_recoveries: dict[str, list[float]] = {}
    for t in sorted(traces, key=lambda x: x.get("timestamp") or ""):
        sid = t.get("sessionId") or "_nosession"
        is_error = (t.get("level") == "ERROR") or any(
            (o.get("level") == "ERROR") for o in (t.get("observations") or [])
            if isinstance(o, dict)
        )
        ts = _parse_iso(t.get("timestamp") or t.get("createdAt"))
        if ts is None:
            continue
        if is_error and sid not in session_errors:
            session_errors[sid] = ts
        elif not is_error and sid in session_errors:
            error_ts = session_errors[sid]
            if error_ts is not None:
                recovery_s = (ts - error_ts).total_seconds()
                if recovery_s >= 0:
                    session_recoveries.setdefault(sid, []).append(recovery_s)
                    del session_errors[sid]

    all_mttrs = [v for vals in session_recoveries.values() for v in vals]
    avg_mttr_min = (sum(all_mttrs) / len(all_mttrs) / 60) if all_mttrs else 0

    rows = [
        {
            "metric": "Deployment Frequency",
            "value": f"{deploy_freq:.2f} pushes/day",
            "detail": f"{sum(push_days.values())} pushes over {total_days}d",
        },
        {
            "metric": "Lead Time (p50)",
            "value": f"{avg_lead_time_min:.1f} min",
            "detail": f"n={len(lead_times_seconds)} sessions with push",
        },
        {
            "metric": "Change Failure Rate",
            "value": f"{cfr:.1f}%",
            "detail": f"{reverts} reverts / {push_total} push-sessions",
        },
        {
            "metric": "MTTR (avg)",
            "value": f"{avg_mttr_min:.1f} min",
            "detail": f"n={len(all_mttrs)} recoveries",
        },
    ]
    emit(rows, ["metric", "value", "detail"], args.json)


# ──────────────────────────────────────────────
# 7. Subcommand: kanban
# ──────────────────────────────────────────────
def cmd_kanban(args: argparse.Namespace) -> None:
    """
    Kanban / flow metrics from sessions + traces.
    §7.2: WIP, cycle time, throughput, flow efficiency, block time.

    Example:
      python3.12 metrics.py kanban --since 24h
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    from_ts, to_ts = iso_range(parse_duration(args.since))

    sessions = fetch_paginated(
        bu, pk, sk,
        "/api/public/sessions",
        {"fromTimestamp": from_ts, "toTimestamp": to_ts},
        total_limit=args.limit,
    )

    # §7.2 WIP: sessions with last activity within 30 min of now
    wip_cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
    wip_count = 0
    cycle_times_min: list[float] = []
    throughput_days: dict[str, int] = {}

    for s in sessions:
        created = _parse_iso(s.get("createdAt"))
        updated = _parse_iso(s.get("updatedAt"))

        # §7.2 WIP
        if updated and updated >= wip_cutoff:
            wip_count += 1

        # §7.2 Cycle time: session duration (createdAt → updatedAt)
        if created and updated and updated > created:
            delta_min = (updated - created).total_seconds() / 60
            cycle_times_min.append(delta_min)

        # §7.2 Throughput: completed sessions per day
        day = (s.get("updatedAt") or s.get("createdAt") or "")[:10]
        if day:
            throughput_days[day] = throughput_days.get(day, 0) + 1

    total_days = max(parse_duration(args.since).days, 1)
    avg_throughput = len(sessions) / total_days

    # §7.2 Cycle time p50
    sorted_ct = sorted(cycle_times_min)
    p50_cycle = _percentile(sorted_ct, 50)

    # §7.2 Flow efficiency and block time require observations — fetch traces
    traces = fetch_paginated(
        bu, pk, sk,
        "/api/public/traces",
        {"fromTimestamp": from_ts, "toTimestamp": to_ts},
        total_limit=args.limit,
    )

    # Group trace timestamps by session for flow efficiency and block-time analysis
    session_span_times: dict[str, list[datetime]] = {}
    for t in traces:
        sid = t.get("sessionId") or "_nosession"
        ts = _parse_iso(t.get("timestamp") or t.get("createdAt"))
        if ts:
            session_span_times.setdefault(sid, []).append(ts)

    # §7.2 Block time: gaps > 5 min between consecutive spans in same session
    block_time_total_min = 0.0
    span_time_total_min = 0.0
    block_gap_threshold_s = 5 * 60  # 5 minutes

    for sid, times in session_span_times.items():
        times_sorted = sorted(times)
        for i in range(1, len(times_sorted)):
            gap_s = (times_sorted[i] - times_sorted[i - 1]).total_seconds()
            if gap_s > block_gap_threshold_s:
                block_time_total_min += gap_s / 60
        if times_sorted:
            wall = (times_sorted[-1] - times_sorted[0]).total_seconds() / 60
            span_time_total_min += wall

    # §7.2 Flow efficiency: active span time / wall-clock session time
    # Approximate: total spans duration / sum of session durations
    total_session_wall_min = sum(cycle_times_min) if cycle_times_min else 0
    flow_efficiency = (
        ((total_session_wall_min - block_time_total_min) / total_session_wall_min * 100)
        if total_session_wall_min > 0
        else 0
    )

    rows = [
        {"metric": "WIP (active <30min)", "value": str(wip_count), "detail": "sessions with recent trace"},
        {"metric": "Cycle Time p50", "value": f"{p50_cycle:.1f} min", "detail": f"n={len(cycle_times_min)} sessions"},
        {"metric": "Throughput", "value": f"{avg_throughput:.2f} sessions/day", "detail": f"{len(sessions)} sessions over {total_days}d"},
        {"metric": "Flow Efficiency", "value": f"{flow_efficiency:.1f}%", "detail": f"block time {block_time_total_min:.1f} min total"},
        {"metric": "Block Time (>5min gaps)", "value": f"{block_time_total_min:.1f} min", "detail": "sum of all inter-span gaps >5min"},
    ]
    emit(rows, ["metric", "value", "detail"], args.json)


# ──────────────────────────────────────────────
# 8. Subcommand: tool-latency
# ──────────────────────────────────────────────
def cmd_tool_latency(args: argparse.Namespace) -> None:
    """
    p50/p95/p99 latency per tool name from tool-call:* observations.
    §7.3: Tool call p50/p95/p99 latency by tool.

    Fetches observations of type SPAN where name starts with 'Tool:' or 'tool-call:'.

    Example:
      python3.12 metrics.py tool-latency --window 60min
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    from_ts, to_ts = iso_range(parse_duration(args.window))

    # Fetch observations filtered by type and time
    # NOTE: verify 'type=SPAN' param name against Langfuse API; see references/api.md
    observations = fetch_paginated(
        bu, pk, sk,
        "/api/public/observations",
        {
            "fromStartTime": from_ts,
            "toStartTime": to_ts,
            "type": "SPAN",
        },
        total_limit=args.limit,
    )

    # Collect durations per tool name
    tool_durations: dict[str, list[float]] = {}
    for obs in observations:
        name = obs.get("name") or ""
        # Match 'Tool: <name>' or 'tool-call:<name>' patterns from Stop hook
        if not (name.startswith("Tool:") or name.startswith("tool-call:") or name.lower().startswith("tool")):
            continue
        # Extract clean tool name
        if name.startswith("Tool:"):
            tool_name = name[5:].strip()
        elif name.startswith("tool-call:"):
            tool_name = name[10:].strip()
        else:
            tool_name = name

        start = _parse_iso(obs.get("startTime"))
        end = _parse_iso(obs.get("endTime"))
        if start and end and end > start:
            duration_ms = (end - start).total_seconds() * 1000
            tool_durations.setdefault(tool_name, []).append(duration_ms)

    if not tool_durations:
        print(f"No tool-call observations found in window {args.window}.")
        return

    rows = []
    for tool_name, durations in sorted(tool_durations.items()):
        s = sorted(durations)
        rows.append({
            "tool": tool_name,
            "count": len(s),
            "p50_ms": f"{_percentile(s, 50):.0f}",
            "p95_ms": f"{_percentile(s, 95):.0f}",
            "p99_ms": f"{_percentile(s, 99):.0f}",
        })

    # Sort by p95 descending (most impactful first)
    rows.sort(key=lambda r: int(r["p95_ms"]), reverse=True)
    emit(rows, ["tool", "count", "p50_ms", "p95_ms", "p99_ms"], args.json)


# ──────────────────────────────────────────────
# 9. Subcommand: anomaly
# ──────────────────────────────────────────────
def cmd_anomaly(args: argparse.Namespace) -> None:
    """
    Detect tools whose p95 latency today exceeds baseline mean + 2σ.
    §7.4: Day-over-day deviation (flag if p95 > mean + 2σ).

    Requires at least 10 samples in baseline to avoid spurious flags.

    Example:
      python3.12 metrics.py anomaly --window 24h --baseline 7d
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    window_from, window_to = iso_range(parse_duration(args.window))
    baseline_from, baseline_to = iso_range(parse_duration(args.baseline))

    def _fetch_tool_durations(from_ts: str, to_ts: str) -> dict[str, list[float]]:
        obs = fetch_paginated(
            bu, pk, sk,
            "/api/public/observations",
            {"fromStartTime": from_ts, "toStartTime": to_ts, "type": "SPAN"},
            total_limit=args.limit,
        )
        result: dict[str, list[float]] = {}
        for o in obs:
            name = o.get("name") or ""
            if not (name.startswith("Tool:") or name.startswith("tool-call:") or name.lower().startswith("tool")):
                continue
            if name.startswith("Tool:"):
                tool_name = name[5:].strip()
            elif name.startswith("tool-call:"):
                tool_name = name[10:].strip()
            else:
                tool_name = name
            start = _parse_iso(o.get("startTime"))
            end = _parse_iso(o.get("endTime"))
            if start and end and end > start:
                result.setdefault(tool_name, []).append((end - start).total_seconds() * 1000)
        return result

    window_data = _fetch_tool_durations(window_from, window_to)
    baseline_data = _fetch_tool_durations(baseline_from, baseline_to)

    MIN_BASELINE_SAMPLES = 10  # §7.4: insufficient data guard

    rows = []
    all_tools = set(window_data.keys()) | set(baseline_data.keys())
    for tool in sorted(all_tools):
        w = sorted(window_data.get(tool, []))
        b = sorted(baseline_data.get(tool, []))
        p95_window = _percentile(w, 95) if w else None

        # §7.4: require minimum baseline samples
        if len(b) < MIN_BASELINE_SAMPLES:
            status = "insufficient_baseline"
            baseline_mean = None
            baseline_std = None
            threshold = None
        else:
            baseline_mean = sum(b) / len(b)
            baseline_std = math.sqrt(sum((x - baseline_mean) ** 2 for x in b) / len(b))
            threshold = baseline_mean + 2 * baseline_std
            if p95_window is None:
                status = "no_window_data"
            elif p95_window > threshold:
                status = "FLAGGED"
            else:
                status = "ok"

        rows.append({
            "tool": tool,
            "p95_window_ms": f"{p95_window:.0f}" if p95_window is not None else "n/a",
            "baseline_mean_ms": f"{baseline_mean:.0f}" if baseline_mean is not None else "n/a",
            "threshold_ms": f"{threshold:.0f}" if threshold is not None else "n/a",
            "n_window": len(w),
            "n_baseline": len(b),
            "status": status,
        })

    # Sort: FLAGGED first
    rows.sort(key=lambda r: (0 if r["status"] == "FLAGGED" else 1, r["tool"]))
    emit(rows, ["tool", "p95_window_ms", "baseline_mean_ms", "threshold_ms", "n_window", "n_baseline", "status"], args.json)


# ──────────────────────────────────────────────
# 10. Subcommand: cost
# ──────────────────────────────────────────────
def cmd_cost(args: argparse.Namespace) -> None:
    """
    Token usage × model price breakdown.
    §7.3: Cost per session (token usage × model price).

    Price table is at top of file — edit MODEL_PRICES dict to update.

    Example:
      python3.12 metrics.py cost --since 7d --group-by day
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    from_ts, to_ts = iso_range(parse_duration(args.since))

    # Fetch GENERATION observations — these have usage_details
    # NOTE: verify 'type=GENERATION' param name against Langfuse API; see references/api.md
    observations = fetch_paginated(
        bu, pk, sk,
        "/api/public/observations",
        {
            "fromStartTime": from_ts,
            "toStartTime": to_ts,
            "type": "GENERATION",
        },
        total_limit=args.limit,
    )

    def _cost_usd(model: str, usage: dict) -> float:
        prices = MODEL_PRICES.get(model) or MODEL_PRICES.get("_default") or {}
        inp = (usage.get("input") or usage.get("input_tokens") or 0) / 1_000_000
        out = (usage.get("output") or usage.get("output_tokens") or 0) / 1_000_000
        cw = (usage.get("cache_write_input_tokens") or 0) / 1_000_000
        cr = (usage.get("cache_read_input_tokens") or 0) / 1_000_000
        return (
            inp * prices.get("input", 0)
            + out * prices.get("output", 0)
            + cw * prices.get("cache_write", 0)
            + cr * prices.get("cache_read", 0)
        )

    group_key_fn: Any
    if args.group_by == "day":
        group_key_fn = lambda o: (o.get("startTime") or o.get("createdAt") or "")[:10]
    elif args.group_by == "model":
        group_key_fn = lambda o: (o.get("model") or "unknown")
    elif args.group_by == "session":
        group_key_fn = lambda o: (o.get("traceId") or "unknown")  # best proxy without trace-session join
    else:
        group_key_fn = lambda o: "all"

    buckets: dict[str, dict] = {}
    for obs in observations:
        key = group_key_fn(obs)
        if key not in buckets:
            buckets[key] = {"input_tokens": 0, "output_tokens": 0, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "n": 0}
        usage = obs.get("usage") or obs.get("usageDetails") or obs.get("usage_details") or {}
        model = obs.get("model") or "unknown"
        b = buckets[key]
        b["input_tokens"] += usage.get("input") or usage.get("input_tokens") or 0
        b["output_tokens"] += usage.get("output") or usage.get("output_tokens") or 0
        b["cache_read"] += usage.get("cache_read_input_tokens") or 0
        b["cache_write"] += usage.get("cache_write_input_tokens") or 0
        b["cost_usd"] += _cost_usd(model, usage)
        b["n"] += 1

    rows = [
        {
            args.group_by: k,
            "input_tokens": v["input_tokens"],
            "output_tokens": v["output_tokens"],
            "cache_read": v["cache_read"],
            "cache_write": v["cache_write"],
            "cost_usd": f"${v['cost_usd']:.4f}",
            "generations": v["n"],
        }
        for k, v in sorted(buckets.items())
    ]
    emit(rows, [args.group_by, "input_tokens", "output_tokens", "cache_read", "cache_write", "cost_usd", "generations"], args.json)


# ──────────────────────────────────────────────
# 11. Subcommand: sessions-summary
# ──────────────────────────────────────────────
def cmd_sessions_summary(args: argparse.Namespace) -> None:
    """
    Per-session summary: start, duration, tool count, error count, total tokens.
    §7.3: Session compaction + cost per session.

    Example:
      python3.12 metrics.py sessions-summary --since 24h
    """
    bu, pk, sk = resolve_creds(args.base_url, args.public_key, args.secret_key)
    from_ts, to_ts = iso_range(parse_duration(args.since))

    sessions = fetch_paginated(
        bu, pk, sk,
        "/api/public/sessions",
        {"fromTimestamp": from_ts, "toTimestamp": to_ts},
        total_limit=args.limit,
    )

    # Also fetch traces to count tools and errors per session
    traces = fetch_paginated(
        bu, pk, sk,
        "/api/public/traces",
        {"fromTimestamp": from_ts, "toTimestamp": to_ts},
        total_limit=args.limit,
    )

    # Aggregate trace-level stats per session
    session_stats: dict[str, dict] = {}
    for t in traces:
        sid = t.get("sessionId") or "_nosession"
        if sid not in session_stats:
            session_stats[sid] = {"tool_count": 0, "error_count": 0, "total_tokens": 0}
        s = session_stats[sid]
        name = t.get("name") or ""
        if "Tool:" in name or "tool-call:" in name.lower():
            s["tool_count"] += 1
        if t.get("level") == "ERROR":
            s["error_count"] += 1
        # Token counts if available on trace (some versions include them)
        usage = t.get("usage") or {}
        s["total_tokens"] += (usage.get("totalTokens") or usage.get("total") or 0)

    rows = []
    for s in sessions:
        sid = s.get("id") or ""
        created = _parse_iso(s.get("createdAt"))
        updated = _parse_iso(s.get("updatedAt"))
        duration_min = (
            (updated - created).total_seconds() / 60
            if created and updated and updated > created
            else 0
        )
        stats = session_stats.get(sid, {"tool_count": 0, "error_count": 0, "total_tokens": 0})
        rows.append({
            "session_id": sid[:16] + "…" if len(sid) > 16 else sid,
            "start": (s.get("createdAt") or "")[:16],
            "duration_min": f"{duration_min:.1f}",
            "tool_calls": stats["tool_count"],
            "errors": stats["error_count"],
            "tokens": stats["total_tokens"],
        })

    # Sort by start descending (most recent first)
    rows.sort(key=lambda r: r["start"], reverse=True)
    emit(rows, ["session_id", "start", "duration_min", "tool_calls", "errors", "tokens"], args.json)


# ──────────────────────────────────────────────
# 12. Argument parser
# ──────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metrics.py",
        description=(
            "Langfuse metrics CLI — DORA, Kanban, tool latency, anomaly detection, "
            "cost breakdown, and session summaries from your self-hosted Langfuse instance."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3.12 metrics.py dora --since 7d\n"
            "  python3.12 metrics.py kanban --since 24h --json\n"
            "  python3.12 metrics.py tool-latency --window 60min\n"
            "  python3.12 metrics.py anomaly --window 24h --baseline 7d\n"
            "  python3.12 metrics.py cost --since 7d --group-by day\n"
            "  python3.12 metrics.py sessions-summary --since 24h\n"
        ),
    )

    # Common flags on parent
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Emit JSON instead of markdown table")
    common.add_argument("--limit", type=int, default=100, metavar="N",
                        help="Total result cap (default: 100; paginated in chunks of 100)")
    common.add_argument("--base-url", dest="base_url", default=None, metavar="URL",
                        help="Override LANGFUSE_BASE_URL (default: http://localhost:3000)")
    common.add_argument("--public-key", dest="public_key", default=None, metavar="KEY",
                        help="Override LANGFUSE_PUBLIC_KEY")
    common.add_argument("--secret-key", dest="secret_key", default=None, metavar="KEY",
                        help="Override LANGFUSE_SECRET_KEY")

    sub = parser.add_subparsers(dest="subcommand", required=True, metavar="SUBCOMMAND")

    # dora
    p_dora = sub.add_parser("dora", parents=[common],
                             help="§7.1 DORA metrics: Deployment Frequency, Lead Time, CFR, MTTR",
                             description=cmd_dora.__doc__)
    p_dora.add_argument("--since", default="7d", metavar="DURATION",
                        help="Look-back window (default: 7d). Examples: 7d, 24h, 2w")

    # kanban
    p_kanban = sub.add_parser("kanban", parents=[common],
                               help="§7.2 Kanban/flow: WIP, cycle time, throughput, flow efficiency, block time",
                               description=cmd_kanban.__doc__)
    p_kanban.add_argument("--since", default="24h", metavar="DURATION",
                          help="Look-back window (default: 24h)")

    # tool-latency
    p_tl = sub.add_parser("tool-latency", parents=[common],
                           help="§7.3 p50/p95/p99 latency per tool from tool-call:* spans",
                           description=cmd_tool_latency.__doc__)
    p_tl.add_argument("--window", default="60min", metavar="DURATION",
                      help="Time window (default: 60min)")

    # anomaly
    p_anom = sub.add_parser("anomaly", parents=[common],
                             help="§7.4 Flag tools whose p95 today > baseline mean + 2σ",
                             description=cmd_anomaly.__doc__)
    p_anom.add_argument("--window", default="24h", metavar="DURATION",
                        help="Current window (default: 24h)")
    p_anom.add_argument("--baseline", default="7d", metavar="DURATION",
                        help="Baseline window for mean + σ (default: 7d)")

    # cost
    p_cost = sub.add_parser("cost", parents=[common],
                             help="§7.3 Token usage × model price breakdown",
                             description=cmd_cost.__doc__)
    p_cost.add_argument("--since", default="7d", metavar="DURATION",
                        help="Look-back window (default: 7d)")
    p_cost.add_argument("--group-by", dest="group_by", default="day",
                        choices=["day", "model", "session", "all"],
                        help="Group results by: day, model, session, all (default: day)")

    # sessions-summary
    p_ss = sub.add_parser("sessions-summary", parents=[common],
                           help="§7.3 Session list: start, duration, tool count, error count, tokens",
                           description=cmd_sessions_summary.__doc__)
    p_ss.add_argument("--since", default="24h", metavar="DURATION",
                      help="Look-back window (default: 24h)")

    return parser


# ──────────────────────────────────────────────
# 13. Entry point
# ──────────────────────────────────────────────
SUBCOMMAND_MAP = {
    "dora": cmd_dora,
    "kanban": cmd_kanban,
    "tool-latency": cmd_tool_latency,
    "anomaly": cmd_anomaly,
    "cost": cmd_cost,
    "sessions-summary": cmd_sessions_summary,
}


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    handler = SUBCOMMAND_MAP.get(args.subcommand)
    if handler is None:
        parser.print_help()
        sys.exit(1)
    handler(args)


if __name__ == "__main__":
    main()
