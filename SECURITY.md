# Security Policy

## Supported versions

This skill is pre-1.0. Only the `main` branch receives security fixes. There are no LTS branches.

| Branch / tag | Supported |
|--------------|-----------|
| `main`       | Yes       |
| older tags   | No        |

---

## Reporting a vulnerability

**Please do not open a public GitHub issue for security vulnerabilities.**

Send a private report to **gabriel@devmagic.com.br** with:

1. A description of the vulnerability and its potential impact.
2. Steps to reproduce (or a minimal proof-of-concept).
3. The component affected (script name, file path, or config section).

You should receive an acknowledgement within 48 hours. If you do not, follow up by opening a GitHub Security Advisory at `https://github.com/biliboss/skill-langfuse-local/security/advisories/new` so the report is not lost.

For coordinated disclosure, GitHub Security Advisories are preferred — they allow a private discussion thread, a draft CVE, and a coordinated publish date before the details become public.

---

## Scope

This skill ships shell scripts and Python code that runs **locally** on your own machine. The relevant attack surfaces are:

- **Shell scripts** (`up.sh`, `down.sh`, `status.sh`, `traces.sh`, `replay-session.sh`, etc.) — run with your own user privileges. Command injection or unvalidated input here is in scope.
- **Python scripts** (`metrics.py`, `bench.py`) — make HTTP calls to the local Langfuse API and spawn the `claude` binary. Credential leakage or path traversal here is in scope.
- **Credential handling** — credentials are resolved via `envless` (no plaintext at rest). Any code path that would write credentials to disk, logs, or environment dumps is in scope.
- **`assets/` templates** — the docker-compose template and hook template are copied to user-owned locations during install. Unsafe defaults (world-readable ports bound to `0.0.0.0`, hardcoded weak passwords) are in scope.

Contributors should also run `bash skills/langfuse-local/scripts/_check-no-personal-data.sh` on their diffs before opening a PR — this guards against accidental credential leakage in code or documentation.

---

## Out of scope

- Vulnerabilities in **Langfuse itself** — report those to the [langfuse/langfuse](https://github.com/langfuse/langfuse) repo.
- Vulnerabilities in **Docker / OrbStack** — report those to the respective upstream projects.
- Vulnerabilities in the **langfuse Python SDK** — report those to [langfuse/langfuse-python](https://github.com/langfuse/langfuse-python).
- Issues that require physical access to the machine running the skill.
- Denial-of-service against the local docker compose stack (it is intentionally local and single-user).
