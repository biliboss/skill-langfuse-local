[![skills.sh](https://skills.sh/b/biliboss/skill-langfuse-local)](https://skills.sh/biliboss/skill-langfuse-local)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![CI](https://github.com/biliboss/skill-langfuse-local/actions/workflows/ci.yml/badge.svg)](https://github.com/biliboss/skill-langfuse-local/actions/workflows/ci.yml)

# skill-langfuse-local

Local self-hosted Langfuse skill for Claude Code — operate the stack, mine traces for DORA / Kanban / AI-eng metrics. Cross-agent via [agentskills.io](https://agentskills.io/specification).

## What it does

- **Stack lifecycle** — start, stop, and inspect the local Langfuse docker compose stack in one command.
- **Trace queries** — list, filter, and replay traces from any Claude Code session.
- **DORA metrics** — deployment frequency, lead time, change failure rate, MTTR computed from trace data.
- **Kanban metrics** — WIP, cycle time, throughput, flow efficiency, block time.
- **AI-engineering metrics** — tool p50/p95/p99 latency, token velocity, cache hit ratio, retry rate, subagent fan-out, cost per session.
- **Anomaly detection** — 2σ flag against rolling-7d baseline per tool; day-over-day cost regression.
- **A/B bench runner** — run the same prompt with/without a variant and compare trace-level results.
- **NotebookLM integration** — lazy-create a notebook and push metric summaries as sources for conversational drill-down.

## Triggers

| Signal | Examples |
|--------|---------|
| Explicit command | `/langfuse-local`, `langfuse status`, `langfuse up` |
| Stack intent | "start langfuse", "bring up the trace stack", "is langfuse running" |
| Metrics intent | "show DORA metrics", "what's my tool latency", "cache hit rate today" |
| Bench intent | "bench this prompt", "compare model A vs B", "run A/B traces" |
| Kanban intent | "show WIP", "cycle time this week", "flow efficiency" |
| Trace intent | "show recent traces", "replay last session", "tail hook log" |

## Install (dev, live-edit)

```bash
git clone https://github.com/biliboss/skill-langfuse-local.git ~/skill-langfuse-local
cd ~/skill-langfuse-local
chmod +x setup.sh skills.sh update.sh
./setup.sh
```

Creates **symlinks** in `~/.agents/skills`, `~/.claude/skills`, `~/.claude-mukutu/skills`, and `~/.claude-pessoal/skills`. Only existing profile dirs are populated — profiles that do not exist on disk are silently skipped. Edits in the repo propagate immediately without re-running setup.

> Do not mix with the CLI install: if `npx skills` overwrites symlinks with copies, re-run `./setup.sh` to restore.

## Install (Vercel skills CLI)

```bash
npx skills add biliboss/skill-langfuse-local -g
```

Creates **copies** in `~/.agents/skills/`. Best for end users who do not edit skills.

## Prerequisites

| Dependency | Purpose | Install |
|------------|---------|---------|
| OrbStack or Docker Desktop | Runs the Langfuse compose stack | [orbstack.dev](https://orbstack.dev) or [docs.docker.com](https://docs.docker.com/desktop/) |
| `python3.12` | Runs `metrics.py` and `bench.py` | `brew install python@3.12` |
| `langfuse` SDK 4.x | Stop hook telemetry | `pip install langfuse` |
| `envless` | Credential resolution (no plaintext at rest) | [envless docs](https://github.com/envless/envless) |
| `jq` | JSON parsing in shell scripts | `brew install jq` |
| `gh` | GitHub CLI (bench PR annotation, release) | `brew install gh` |
| `claude` CLI | Spawned by `bench.py` for A/B runs | [claude.ai/code](https://claude.ai/code) |

## First-run setup

See [`skills/langfuse-local/references/install.md`](skills/langfuse-local/references/install.md) for the full 10-step walkthrough covering:

1. Prerequisites check
2. Copy and configure `assets/docker-compose.langfuse.yml.template`
3. Set credentials via `envless`
4. `./up.sh` — bring the stack up
5. Install the Stop hook (`assets/langfuse_hook.py.template` → `~/.agents/skills/langfuse-local/scripts/langfuse_hook.py`)
6. Verify traces arrive with `./traces.sh`
7. Run `python3.12 metrics.py sessions-summary` to confirm end-to-end

## Usage

```bash
# Bring the local Langfuse stack up
bash ~/skill-langfuse-local/skills/langfuse-local/scripts/up.sh

# Check stack status
bash ~/skill-langfuse-local/skills/langfuse-local/scripts/status.sh

# Open the Langfuse UI in your browser
bash ~/skill-langfuse-local/skills/langfuse-local/scripts/open-ui.sh

# Show recent traces
bash ~/skill-langfuse-local/skills/langfuse-local/scripts/traces.sh --limit 20

# DORA metrics (last 7 days)
python3.12 ~/skill-langfuse-local/skills/langfuse-local/scripts/metrics.py dora --days 7

# Kanban metrics
python3.12 ~/skill-langfuse-local/skills/langfuse-local/scripts/metrics.py kanban

# Tool latency p95
python3.12 ~/skill-langfuse-local/skills/langfuse-local/scripts/metrics.py tool-latency

# Replay a session into a fresh trace
bash ~/skill-langfuse-local/skills/langfuse-local/scripts/replay-session.sh <session-id>

# Run A/B bench (two variants, same prompt)
python3.12 ~/skill-langfuse-local/skills/langfuse-local/scripts/bench.py \
  --prompt "explain recursion" \
  --variant-a "model=claude-sonnet-4-5" \
  --variant-b "model=claude-opus-4-5"
```

Within Claude Code, trigger the skill naturally — it handles the entry checklist (stack check, creds resolution) before any operation.

## Architecture

```mermaid
flowchart LR
  subgraph CC["Claude Code session (any project)"]
    PROMPT[user prompt] --> TURN[turn ends]
  end
  subgraph HOOK["Stop hook"]
    TURN --> PY["~/.claude/hooks/langfuse_hook.py"]
    PY --> SDK["langfuse SDK 4.x"]
  end
  subgraph LF["Local stack @ :3000"]
    SDK -->|OTLP HTTP| WEB[langfuse-web]
    WEB --> PG[(postgres)]
    WEB --> CH[(clickhouse)]
    WEB --> RD[(redis)]
    WEB --> MN[(minio)]
  end
  subgraph SKILL["langfuse-local skill"]
    UP[up.sh] --> WEB
    DOWN[down.sh] --> WEB
    STATUS[status.sh] --> WEB
    OPEN[open-ui.sh] --> WEB
    TRACES[traces.sh] -->|GET /api/public/traces| WEB
    METRICS[metrics.py] -->|GET /api/public| WEB
    BENCH[bench.py] -->|spawn 'claude' + read traces| CC
    REPLAY[replay-session.sh] --> PY
  end
```

The skill operates against the official Stop hook and the docker compose stack only. No dependency on any specific MCP server or external platform.

## Cross-agent compatibility

Conforms to the [agentskills.io](https://agentskills.io/specification) open standard. The `SKILL.md` frontmatter uses the standard `triggers`, `description`, and `tools` fields.

Known compatible agents:

| Agent | Status |
|-------|--------|
| Claude Code | Tested |
| Cursor | Compatible (SKILL.md triggers work) |
| Codex CLI | Compatible |

## License

Apache-2.0. See [LICENSE](LICENSE) for the full text. In short: use freely, modify freely, distribute freely — attribution and license preservation required.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for dev install, lint, PR checklist, and commit style.
