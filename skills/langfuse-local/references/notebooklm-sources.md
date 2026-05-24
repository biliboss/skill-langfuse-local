# Langfuse Local — NotebookLM Sources

This file lists the six authoritative sources pre-loaded into the Langfuse Local notebook for DORA + Kanban + AI-engineering deep dives.

**Lazy creation**: The `langfuse-local` skill triggers the `notebooklm` skill to create this notebook on the first invocation of `metrics.py --explain dora` (or similar `--explain` subcommands). It is **not created proactively** — only when the user explicitly asks for an explanation grounded in canonical sources.

The notebook ID is cached at `~/.claude-pessoal/skills/langfuse-local/.notebook-id` after the first creation. Subsequent `--explain` calls load from that ID without re-creating.

---

## Sources

| Source | Why this source |
|---|---|
| **Accelerate** — Nicole Forsgren, Jez Humble, Gene Kim (DORA chapters) | Foundational DORA definitions and the research methodology behind the four key metrics; all other DORA references trace back here. |
| **State of DevOps Report 2024** (Google Cloud / DORA team) | Provides the current "elite / high / medium / low" performer benchmarks so our personal metrics have an external reference point, not just self-comparison. |
| **Kanban: Successful Evolutionary Change for Your Technology Business** — David J. Anderson | The originating text for cycle time, WIP limits, and flow efficiency as defined in Kanban practice; gives precise definitions the `metrics.py kanban` subcommand maps to. |
| **ThoughtWorks Technology Radar — "Four Key Metrics" entries** | Documents how DORA evolved from research into industry tooling, including nuances around solo-developer and AI-assisted contexts that the book predates. |
| **OpenTelemetry Trace Semantic Conventions** (official spec) | Authoritative attribute names (`session.id`, `gen_ai.*`, `tool.*`) so that spans emitted by the Stop hook and MCP instrumentation are compatible with the broader OTel ecosystem. |
| **Langfuse Documentation — Sessions, Scores, Datasets** (official docs) | Ensures the skill speaks the same vocabulary as the upstream platform: how `sessionId` grouping works, what `score` objects represent, and how datasets enable offline eval — directly relevant to `metrics.py` queries. |

---

## How the notebook is used

When the user asks for an explanation (e.g., "explain MTTR like the book does", "what does elite DORA performance look like", "how should I interpret flow efficiency"), the skill delegates to the `notebooklm` skill with the cached notebook ID and a focused query. The result is a grounded summary drawn from these canonical sources, applied to the user's actual Langfuse data.

The skill does not ingest the notebook content itself — it delegates interpretation to `notebooklm` and receives a summary back.

---

## Adding sources

To add a new source to the notebook after creation, use the `notebooklm` skill directly and reference the notebook ID from `~/.claude-pessoal/skills/langfuse-local/.notebook-id`. Update this file with a new row so future installs (and future-you) know what is in the notebook and why.
