#!/usr/bin/env python3
# bench.py — A/B benchmark runner for Claude Code prompts via Langfuse
#
# Usage:
#   bench.py run <eval-set.json> [--name <bench-name>]
#   bench.py compare <bench-name>
#
# NOTE: Tag injection into the official Langfuse hook is NOT supported.
#   The hook at ~/.claude/hooks/langfuse_hook.py hardcodes tags=["claude-code"]
#   inside propagate_attributes(). There is no env-based override path.
#   Bench identity is tracked via a local sidecar file:
#     ~/.claude/state/langfuse_bench/<bench-name>.json
#   Each run stores its pre-generated session_id, variant, prompt_idx,
#   timing, and exit code. 'compare' queries Langfuse by sessionId to
#   retrieve token usage and observation durations — no tag queries needed.
#   If you want UI-side filtering by bench name, tag traces manually in
#   Langfuse UI after the run completes.
#
# NOTE: Claude binary path.
#   Discovers `claude` via shutil.which("claude"). Set the CLAUDE_BIN env var
#   to override if your binary is not on PATH. If neither is found, the script
#   exits with an actionable error message.
#
# Python 3.12. No third-party deps. stdlib + urllib only.

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

# ---------------------------------------------------------------------------
# Paths and constants
# ---------------------------------------------------------------------------

def _resolve_claude_bin() -> str:
    """Discover the claude CLI binary.

    Resolution order:
      1. CLAUDE_BIN env var (explicit override)
      2. shutil.which("claude") — standard PATH lookup

    Raises SystemExit with an actionable message if neither is found.
    """
    explicit = os.environ.get("CLAUDE_BIN", "").strip()
    if explicit:
        return explicit
    found = shutil.which("claude")
    if found:
        return found
    print(
        "ERROR: claude binary not on PATH. Set CLAUDE_BIN or install Claude Code CLI.",
        file=sys.stderr,
    )
    sys.exit(1)


CLAUDE_BIN = _resolve_claude_bin()
SIDECAR_DIR = Path.home() / ".claude" / "state" / "langfuse_bench"

SKILL_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Credential resolution — mirrors _creds.sh logic in Python
# ---------------------------------------------------------------------------

def _resolve_creds() -> dict[str, str]:
    """Return {public_key, secret_key, base_url} from envless or creds.md."""
    pk = os.environ.get("LANGFUSE_PUBLIC_KEY") or os.environ.get("CC_LANGFUSE_PUBLIC_KEY", "")
    sk = os.environ.get("LANGFUSE_SECRET_KEY") or os.environ.get("CC_LANGFUSE_SECRET_KEY", "")
    base = os.environ.get("LANGFUSE_BASE_URL") or os.environ.get("CC_LANGFUSE_BASE_URL", "")

    if not pk or not sk:
        # Try envless subprocess
        try:
            result = subprocess.run(
                ["envless", "get", "LANGFUSE_PUBLIC_KEY"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                pk = result.stdout.strip()
            result = subprocess.run(
                ["envless", "get", "LANGFUSE_SECRET_KEY"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                sk = result.stdout.strip()
            result = subprocess.run(
                ["envless", "get", "LANGFUSE_BASE_URL"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip():
                base = result.stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    if not pk or not sk:
        # Fall back to references/creds.md
        creds_file = SKILL_ROOT / "references" / "creds.md"
        if creds_file.exists():
            content = creds_file.read_text()
            for line in content.splitlines():
                m = re.match(r"^(LANGFUSE_PUBLIC_KEY|LANGFUSE_SECRET_KEY|LANGFUSE_BASE_URL)\s*=\s*(.+)", line.strip())
                if m:
                    val = m.group(2).strip()
                    if m.group(1) == "LANGFUSE_PUBLIC_KEY":
                        pk = val
                    elif m.group(1) == "LANGFUSE_SECRET_KEY":
                        sk = val
                    elif m.group(1) == "LANGFUSE_BASE_URL":
                        base = val

    if not pk or not sk:
        print("ERROR: LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not found.", file=sys.stderr)
        print("       Set them via envless or add to references/creds.md", file=sys.stderr)
        sys.exit(1)

    return {
        "public_key": pk,
        "secret_key": sk,
        "base_url": (base or "http://localhost:3000").rstrip("/"),
    }


# ---------------------------------------------------------------------------
# Langfuse API helpers (stdlib urllib, no SDK)
# ---------------------------------------------------------------------------

def _auth_header(pk: str, sk: str) -> str:
    token = base64.b64encode(f"{pk}:{sk}".encode()).decode()
    return f"Basic {token}"


def _api_get(creds: dict[str, str], path: str, params: dict[str, Any] | None = None) -> Any:
    """GET /api/public/<path> with basic auth. Returns parsed JSON."""
    url = f"{creds['base_url']}/api/public/{path}"
    if params:
        qs = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items() if v is not None)
        if qs:
            url = f"{url}?{qs}"
    req = urllib.request.Request(url, headers={
        "Authorization": _auth_header(creds["public_key"], creds["secret_key"]),
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print(f"HTTP {e.code} from {url}: {body[:300]}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Request failed ({url}): {e}", file=sys.stderr)
        return None


# urllib.parse is used above but needs explicit import
import urllib.parse


def _fetch_traces_for_session(creds: dict[str, str], session_id: str) -> list[dict]:
    """Fetch all traces for a given sessionId (paginate up to 100)."""
    data = _api_get(creds, "traces", {"sessionId": session_id, "limit": 100})
    if data and isinstance(data, dict):
        return data.get("data", [])
    return []


def _fetch_observations_for_trace(creds: dict[str, str], trace_id: str) -> list[dict]:
    """Fetch observations (spans/generations) for a trace."""
    data = _api_get(creds, "observations", {"traceId": trace_id, "limit": 100})
    if data and isinstance(data, dict):
        return data.get("data", [])
    return []


# ---------------------------------------------------------------------------
# Sidecar state helpers
# ---------------------------------------------------------------------------

def _sidecar_path(bench_name: str) -> Path:
    SIDECAR_DIR.mkdir(parents=True, exist_ok=True)
    # Sanitize name for filename
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", bench_name)
    return SIDECAR_DIR / f"{safe}.json"


def _load_sidecar(bench_name: str) -> list[dict]:
    p = _sidecar_path(bench_name)
    if p.exists():
        try:
            data = json.loads(p.read_text())
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []
    return []


def _save_sidecar(bench_name: str, runs: list[dict]) -> None:
    p = _sidecar_path(bench_name)
    p.write_text(json.dumps(runs, indent=2))


# ---------------------------------------------------------------------------
# Run a single prompt+variant and return sidecar row
# ---------------------------------------------------------------------------

def _run_one(
    prompt: str,
    prompt_idx: int,
    variant: dict,
    bench_name: str,
    creds: dict[str, str],
) -> dict:
    """Execute setup cmds, run claude -p, teardown, return row dict."""
    variant_id = variant["id"]
    session_id = str(uuid.uuid4())

    print(f"  [variant={variant_id} prompt={prompt_idx}] session_id={session_id}")

    # --- Setup commands ---
    for cmd in variant.get("setup", []):
        print(f"    setup: {cmd}")
        subprocess.run(cmd, shell=True, timeout=30)

    # --- Build env for claude subprocess ---
    env = os.environ.copy()
    env["TRACE_TO_LANGFUSE"] = "true"
    env["LANGFUSE_PUBLIC_KEY"] = creds["public_key"]
    env["LANGFUSE_SECRET_KEY"] = creds["secret_key"]
    env["LANGFUSE_BASE_URL"] = creds["base_url"]
    # NOTE: We cannot inject bench tags into the hook (see file header).
    # Bench identity is tracked via session_id in the sidecar file only.

    cmd = [
        CLAUDE_BIN,
        "--print",
        "--output-format", "json",
        "--no-session-persistence",
        "--session-id", session_id,
        prompt,
    ]

    t_start = time.time()
    start_iso = datetime.now(timezone.utc).isoformat()
    exit_code = -1
    output_tokens = 0
    input_tokens = 0
    output_text = ""

    try:
        result = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,  # 5-minute cap per prompt
        )
        exit_code = result.returncode
        # Try to parse JSON output for token counts
        if result.stdout.strip():
            try:
                parsed = json.loads(result.stdout.strip())
                # CC --output-format json returns {"result": "...", "session_id": "...",
                # "total_cost_usd": ..., "usage": {...}}
                usage = parsed.get("usage") or {}
                input_tokens = usage.get("input_tokens", 0)
                output_tokens = usage.get("output_tokens", 0)
                output_text = parsed.get("result", "")[:500]
            except json.JSONDecodeError:
                output_text = result.stdout[:500]
        if result.returncode != 0 and result.stderr:
            print(f"    stderr: {result.stderr[:200]}", file=sys.stderr)
    except subprocess.TimeoutExpired:
        print(f"    TIMEOUT after 300s", file=sys.stderr)
        exit_code = -2
    except Exception as e:
        print(f"    ERROR: {e}", file=sys.stderr)
        exit_code = -3

    t_end = time.time()
    end_iso = datetime.now(timezone.utc).isoformat()
    wall_duration_s = round(t_end - t_start, 3)

    # --- Teardown commands ---
    for cmd in variant.get("teardown", []):
        print(f"    teardown: {cmd}")
        subprocess.run(cmd, shell=True, timeout=30)

    row = {
        "bench_name": bench_name,
        "variant_id": variant_id,
        "prompt_idx": prompt_idx,
        "prompt_preview": prompt[:120],
        "session_id": session_id,
        "start_iso": start_iso,
        "end_iso": end_iso,
        "wall_duration_s": wall_duration_s,
        "exit_code": exit_code,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "output_preview": output_text,
        "success": exit_code == 0,
    }
    print(f"    done: exit={exit_code} wall={wall_duration_s:.1f}s tokens={row['total_tokens']}")
    return row


# ---------------------------------------------------------------------------
# Enrich a sidecar row with Langfuse-side data (observations)
# ---------------------------------------------------------------------------

def _enrich_from_langfuse(row: dict, creds: dict[str, str]) -> dict:
    """Query Langfuse traces/observations for this session, add to row."""
    session_id = row.get("session_id", "")
    if not session_id:
        return row

    traces = _fetch_traces_for_session(creds, session_id)
    if not traces:
        # Traces may not be ingested yet; return row as-is
        return row

    lf_input_tokens = 0
    lf_output_tokens = 0
    lf_total_duration_ms = 0
    obs_count = 0

    for trace in traces:
        trace_id = trace.get("id", "")
        # Use trace-level usage if available
        usage = trace.get("usage") or {}
        lf_input_tokens += usage.get("input", 0)
        lf_output_tokens += usage.get("output", 0)

        # Also sum observation durations for p95-capable raw data
        observations = _fetch_observations_for_trace(creds, trace_id)
        obs_count += len(observations)
        for obs in observations:
            start_t = obs.get("startTime")
            end_t = obs.get("endTime")
            if start_t and end_t:
                try:
                    s = datetime.fromisoformat(start_t.replace("Z", "+00:00"))
                    e = datetime.fromisoformat(end_t.replace("Z", "+00:00"))
                    lf_total_duration_ms += (e - s).total_seconds() * 1000
                except Exception:
                    pass

    row["lf_input_tokens"] = lf_input_tokens
    row["lf_output_tokens"] = lf_output_tokens
    row["lf_total_tokens"] = lf_input_tokens + lf_output_tokens
    row["lf_total_obs_duration_ms"] = round(lf_total_duration_ms, 1)
    row["lf_trace_count"] = len(traces)
    row["lf_obs_count"] = obs_count
    return row


# ---------------------------------------------------------------------------
# Subcommand: run
# ---------------------------------------------------------------------------

def cmd_run(args: argparse.Namespace) -> int:
    eval_path = Path(args.eval_set)
    if not eval_path.exists():
        print(f"ERROR: eval-set file not found: {eval_path}", file=sys.stderr)
        return 1

    try:
        eval_set: dict = json.loads(eval_path.read_text())
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON in {eval_path}: {e}", file=sys.stderr)
        return 1

    bench_name = args.name or eval_set.get("name") or eval_path.stem
    variants: list[dict] = eval_set.get("variants", [])
    prompts: list[str] = eval_set.get("prompts", [])

    if not variants:
        print("ERROR: eval-set has no 'variants'", file=sys.stderr)
        return 1
    if not prompts:
        print("ERROR: eval-set has no 'prompts'", file=sys.stderr)
        return 1

    creds = _resolve_creds()

    print(f"\n=== bench.py run: {bench_name} ===")
    print(f"Variants: {[v['id'] for v in variants]}")
    print(f"Prompts:  {len(prompts)}")
    print(f"Total runs: {len(variants) * len(prompts)}")
    print(f"Sidecar: {_sidecar_path(bench_name)}\n")

    existing_runs = _load_sidecar(bench_name)
    new_runs: list[dict] = []

    for prompt_idx, prompt in enumerate(prompts):
        for variant in variants:
            print(f"\n--- prompt {prompt_idx} × variant '{variant['id']}' ---")
            row = _run_one(prompt, prompt_idx, variant, bench_name, creds)
            new_runs.append(row)
            # Save after each run so partial results persist
            all_runs = existing_runs + new_runs
            _save_sidecar(bench_name, all_runs)

    print(f"\n✓ {len(new_runs)} runs completed. Sidecar updated.")
    print(f"  Traces propagate to Langfuse asynchronously (hook runs on Stop).")
    print(f"  Wait ~30s then run: bench.py compare {bench_name}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: compare
# ---------------------------------------------------------------------------

def cmd_compare(args: argparse.Namespace) -> int:
    bench_name = args.bench_name
    runs = _load_sidecar(bench_name)

    if not runs:
        print(f"No runs found for bench '{bench_name}'.", file=sys.stderr)
        print(f"Expected sidecar at: {_sidecar_path(bench_name)}", file=sys.stderr)
        return 1

    creds = _resolve_creds()

    print(f"\n=== bench.py compare: {bench_name} ===")
    print(f"Loaded {len(runs)} runs from sidecar. Enriching from Langfuse...\n")

    # Enrich each run with Langfuse data (idempotent)
    enriched: list[dict] = []
    for row in runs:
        enriched_row = _enrich_from_langfuse(row, creds)
        enriched.append(enriched_row)

    # Persist enriched data back to sidecar
    _save_sidecar(bench_name, enriched)

    # Group by variant_id
    by_variant: dict[str, list[dict]] = {}
    for row in enriched:
        vid = row.get("variant_id", "unknown")
        by_variant.setdefault(vid, []).append(row)

    if len(by_variant) < 2:
        print("NOTE: Only one variant found — delta table requires at least 2 variants.\n")

    # Per-variant stats
    variant_stats: dict[str, dict] = {}
    for vid, rows in by_variant.items():
        durations = [r["wall_duration_s"] for r in rows if r.get("wall_duration_s") is not None]
        tokens = [r["total_tokens"] for r in rows if r.get("total_tokens") is not None]
        lf_tokens = [r["lf_total_tokens"] for r in rows if r.get("lf_total_tokens")]
        successes = [r["success"] for r in rows]

        def p95(lst: list[float]) -> float:
            if not lst:
                return 0.0
            s = sorted(lst)
            idx = max(0, int(len(s) * 0.95) - 1)
            return s[idx]

        variant_stats[vid] = {
            "n": len(rows),
            "success_rate": round(sum(1 for s in successes if s) / max(len(successes), 1) * 100, 1),
            "mean_duration_s": round(mean(durations), 2) if durations else 0,
            "p95_duration_s": round(p95(durations), 2) if durations else 0,
            "mean_tokens": round(mean(tokens), 0) if tokens else 0,
            "p95_tokens": round(p95(tokens), 0) if tokens else 0,
            # Langfuse-enriched (may be 0 if traces not yet ingested)
            "lf_mean_tokens": round(mean(lf_tokens), 0) if lf_tokens else None,
        }

    # Print per-variant table
    variant_ids = sorted(variant_stats.keys())
    col_w = max(len(v) for v in variant_ids) + 2

    print("### Per-variant stats\n")
    header = f"{'metric':<28}" + "".join(f"{v:>{col_w}}" for v in variant_ids)
    print(header)
    print("-" * len(header))

    metrics = [
        ("n (runs)", "n", "{}"),
        ("success_rate (%)", "success_rate", "{:.1f}"),
        ("mean_duration_s", "mean_duration_s", "{:.2f}"),
        ("p95_duration_s", "p95_duration_s", "{:.2f}"),
        ("mean_tokens (stdout)", "mean_tokens", "{:.0f}"),
        ("p95_tokens (stdout)", "p95_tokens", "{:.0f}"),
        ("lf_mean_tokens", "lf_mean_tokens", "{:.0f}"),
    ]

    for label, key, fmt in metrics:
        row_str = f"{label:<28}"
        for vid in variant_ids:
            val = variant_stats[vid].get(key)
            if val is None:
                cell = "N/A"
            else:
                try:
                    cell = fmt.format(val)
                except (TypeError, ValueError):
                    cell = str(val)
            row_str += f"{cell:>{col_w}}"
        print(row_str)

    # Delta table (only when exactly 2 variants)
    if len(variant_ids) == 2:
        a_id, b_id = variant_ids[0], variant_ids[1]
        a, b = variant_stats[a_id], variant_stats[b_id]

        print(f"\n### Delta: {b_id} vs {a_id} (positive = {b_id} is larger)\n")

        def delta_pct(new_val: float, old_val: float) -> str:
            if old_val == 0:
                return "N/A"
            pct = (new_val - old_val) / old_val * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.1f}%"

        delta_rows = [
            ("mean_duration_s", "mean_duration_s"),
            ("p95_duration_s", "p95_duration_s"),
            ("mean_tokens (stdout)", "mean_tokens"),
            ("p95_tokens (stdout)", "p95_tokens"),
        ]

        print(f"| metric | {a_id} | {b_id} | delta |")
        print("|---|---|---|---|")
        for label, key in delta_rows:
            av = a.get(key, 0) or 0
            bv = b.get(key, 0) or 0
            print(f"| {label} | {av} | {bv} | {delta_pct(bv, av)} |")

        # Overall verdict
        token_delta = (b["mean_tokens"] or 0) - (a["mean_tokens"] or 0)
        dur_delta = b["mean_duration_s"] - a["mean_duration_s"]
        success_delta = b["success_rate"] - a["success_rate"]
        print(f"\n**Summary**: variant `{b_id}` vs `{a_id}`:")
        print(f"  tokens  Δ={token_delta:+.0f}  |  duration Δ={dur_delta:+.2f}s  |  success Δ={success_delta:+.1f}%")

    print(f"\nNOTE: 'lf_mean_tokens' comes from Langfuse observations (may be 0 if hook")
    print(f"      hasn't ingested yet or TRACE_TO_LANGFUSE was not active during runs).")
    print(f"Sidecar: {_sidecar_path(bench_name)}")
    return 0


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="A/B benchmark runner: run Claude Code prompts across variants, compare via Langfuse.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # run
    run_parser = subparsers.add_parser(
        "run",
        help="Execute prompts × variants and record to local sidecar + Langfuse",
    )
    run_parser.add_argument("eval_set", metavar="eval-set.json", help="Path to eval set JSON file")
    run_parser.add_argument("--name", default=None, help="Override bench name (default: eval-set 'name' field or filename stem)")

    # compare
    cmp_parser = subparsers.add_parser(
        "compare",
        help="Query Langfuse + sidecar for a bench name and print delta table",
    )
    cmp_parser.add_argument("bench_name", metavar="bench-name", help="Bench name used during 'run'")

    parsed = parser.parse_args()

    if parsed.subcommand == "run":
        return cmd_run(parsed)
    elif parsed.subcommand == "compare":
        return cmd_compare(parsed)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
