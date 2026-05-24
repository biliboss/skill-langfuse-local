---
name: Feature request
about: Suggest an improvement
labels: enhancement
---

## What trigger phrase fails today?

<!-- What did you type in Claude Code that you expected the skill to handle, but didn't?
     e.g. "show me p95 latency by model" or "replay last session with tag X" -->

## What metric or workflow is missing?

<!-- Describe the observable gap: which metric, dashboard, script, or automation
     you wanted but couldn't get. Be specific about what data source would feed it
     (Langfuse traces, hook log, docker stats, etc.). -->

## Why don't the existing scripts cover it?

<!-- Briefly explain why `metrics.py`, `traces.sh`, `replay-session.sh`, etc.
     don't solve it. This helps triage without re-reading all the docs. -->

## Sketch of the API / CLI you'd want

<!-- How would you invoke this? Show a command, a trigger phrase, or a pseudo-code
     snippet of what the ideal interface looks like. Examples:

     bash skills/langfuse-local/scripts/metrics.py p95 --tag my-feature --window 7d

     Or a natural-language trigger:
     "show me token cost by model this week"
-->
