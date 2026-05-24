# Langfuse Local — Troubleshooting

Eight failure modes observed in practice, with root cause and fix.

---

## 1. OrbStack broken install (dangling symlink in /Applications/OrbStack.app)

**Symptom**: `docker ps` hangs or exits with "Cannot connect to the Docker daemon". `ls -la /Applications/OrbStack.app` shows a broken symlink or the app opens then immediately quits.

**Root cause**: OrbStack was partially installed or updated, leaving a dangling symlink in `/Applications/`. The Docker socket `/var/run/docker.sock` or `~/.orbstack/run/docker.sock` is absent.

**Fix**:
```bash
brew uninstall --cask orbstack --force
brew install --cask orbstack
open -a OrbStack
# Wait for OrbStack to fully initialise (~30s), then verify:
docker info | grep "Server Version"
```

After `open -a OrbStack`, watch the menu-bar icon — the VM is ready when it stops spinning. Do not run `docker ps` until that icon settles.

---

## 2. Python 3.14 pyexpat ABI break

**Symptom**: Running the Stop hook (`langfuse_hook.py`) prints:
```
ModuleNotFoundError: No module named 'pyexpat'
# or
ImportError: dlopen ... (mach-o file, but is an incompatible architecture)
```

**Root cause**: Homebrew's `python@3.14` (or any pre-release) has not rebuilt the pyexpat extension for the new minor-version ABI. The `langfuse` SDK (and its dependencies) use expat indirectly.

**Fix**: Pin the Stop hook to the stable python3.12 interpreter:
```bash
/opt/homebrew/bin/python3.12 -m pip install --user --break-system-packages "langfuse>=4.0,<5"
```

In `.claude/settings.local.json`, make sure the Stop hook command explicitly uses the pinned path:
```json
{
  "hooks": {
    "Stop": ["/opt/homebrew/bin/python3.12 /Users/<you>/.claude/hooks/langfuse_hook.py"]
  }
}
```

Do not use `python3` or `python` — those follow shell `PATH` and may resolve to 3.14 after a Homebrew upgrade.

---

## 3. langfuse-web health check failing after `up.sh`

**Symptom**: `curl http://localhost:3000/api/public/health` returns 502, connection refused, or `{"status":"error","database":"not_ready"}` even though `docker ps` shows `langfuse-web` as running.

**Root cause**: On first start (or after a volume wipe), `langfuse-web` runs database migrations synchronously before accepting traffic. With default Postgres + ClickHouse cold start, this can take 60–120 seconds.

**Fix**: Wait longer. Check actual progress:
```bash
docker logs langfuse-local-web-1 --follow
# Look for: "✓ Migrations complete" or "Server listening on port 3000"
```

If the container is crash-looping (restarts in `docker ps`), look for migration errors — usually a Postgres auth failure or a ClickHouse URL misconfiguration. Check that the `DATABASE_URL` and `CLICKHOUSE_URL` env vars in your `docker-compose.yml` match the internal network aliases (`langfuse-postgres`, `langfuse-clickhouse`).

---

## 4. Port 3000 collision

**Symptom**: `docker compose up` succeeds but `http://localhost:3000` shows a different service (e.g., a Node dev server). Or `curl localhost:3000/api/public/health` returns HTML that is clearly not Langfuse.

**Root cause**: Another process is bound to TCP 3000 before the container starts. Docker maps port but the host listener wins.

**Fix**: Override to a free port without editing the canonical compose file:
```bash
# Option A — env var (preferred, no file edit)
export LF_BASE_URL=http://localhost:3100
# Edit your local docker-compose override to map 3100:3000

# Option B — docker-compose.override.yml
# cat ~/.langfuse-local/docker-compose.override.yml
services:
  langfuse-web:
    ports:
      - "3100:3000"
```

Then pass `LF_BASE_URL=http://localhost:3100` wherever the skill scripts or `.claude/settings.local.json` reference the base URL.

Find the conflicting process:
```bash
lsof -iTCP:3000 -sTCP:LISTEN
```

---

## 5. Stop hook log is empty after a session

**Symptom**: After a Claude Code session ends, `~/.claude/state/langfuse_hook.log` is empty or missing, and no traces appear in Langfuse.

**Root causes** (check in order):

1. **`TRACE_TO_LANGFUSE=true` is absent** — the hook reads this env var from `.claude/settings.local.json` in the *project* directory, not global settings. Verify:
   ```bash
   cat <your-project>/.claude/settings.local.json | python3 -m json.tool | grep TRACE
   ```

2. **API keys missing or wrong** — the hook also requires `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_HOST` in the same env block. Run `envless get LANGFUSE_PUBLIC_KEY` to confirm they resolve.

3. **Stale plugin cache** — after editing `.claude/settings.local.json`, Claude Code must be restarted (or plugins reloaded) for the env block to take effect. Close the session and reopen.

4. **Hook not registered** — confirm the Stop hook is in `settings.local.json`:
   ```json
   "hooks": {
     "Stop": ["/opt/homebrew/bin/python3.12 /Users/<you>/.claude/hooks/langfuse_hook.py"]
   }
   ```

---

## 6. Hook returns "Missing session_id or transcript_path"

**Symptom**: The hook log contains:
```
ERROR Missing session_id or transcript_path in Stop payload
```
No traces are ingested.

**Root cause**: The Claude Code version installed is too old to include `session_id` and `transcript_path` in the Stop hook payload. These fields were added in a later release.

**Fix**: Upgrade Claude Code:
```bash
npm install -g @anthropic-ai/claude-code@latest
# or, if installed via another method:
claude --version  # check current version
```

After upgrading, reload the session. The Stop hook payload will include both fields, and the hook will proceed normally.

---

## 7. ClickHouse CPU sustained above 70%

**Symptom**: `docker stats --no-stream` shows the `langfuse-clickhouse` container at >70% CPU for extended periods (minutes, not just during query bursts).

**Root cause**: High-frequency event ingestion (e.g., every hook event from every CC turn in a long session, plus MCP tool spans) creates continuous ClickHouse write load. Compaction jobs add CPU on top.

**Mitigations**:

1. **Allowlist high-value events only** — if you ever enable global fan-out (all hook events, not just Stop), add:
   ```bash
   export LANGFUSE_HOOK_ALLOWLIST=Stop,UserPromptSubmit,SubagentStop
   ```
   This drops `PreToolUse`/`PostToolUse` fan-out events that are lower-value for metrics.

2. **Run heavy queries off-hours** — `metrics.py` with long date windows triggers ClickHouse full-table scans. Schedule those to non-working hours if CPU pressure is chronic.

3. **ClickHouse memory/thread limits** — add to docker-compose:
   ```yaml
   environment:
     - CLICKHOUSE_MAX_THREADS=2
   ```

4. **Check for runaway background materialized views** — Langfuse uses materialized views for aggregations. If these get stuck in a rebuild loop after a data migration, CPU stays elevated. `docker logs langfuse-local-clickhouse-1 --tail=50` will show repeated merge operations.

---

## 8. Secrets leaked via shell rc

**Symptom**: `env | grep LANGFUSE_` prints real API keys in the terminal. Or `cat ~/.zshrc` (or `~/.bashrc`, `~/.zprofile`) shows `export LANGFUSE_SECRET_KEY=sk-lf-...`.

**Root cause**: At some point the keys were added to a shell init file — either manually, or by a tool that appended `export` lines to the rc.

**Fix**:
```bash
# 1. Audit all shell init files
grep -r LANGFUSE_ ~/.zshrc ~/.zprofile ~/.bashrc ~/.profile ~/.zshenv 2>/dev/null

# 2. Remove any export lines found (edit the file, delete those lines)

# 3. Re-add properly via envless
envless add LANGFUSE_PUBLIC_KEY pk-lf-...
envless add LANGFUSE_SECRET_KEY sk-lf-...
envless add LANGFUSE_HOST http://localhost:3000

# 4. Verify rc is clean after a new shell
env | grep LANGFUSE_
# → should print nothing (envless is loaded on demand, not via shell rc)

# 5. Rotate keys as precaution
# Go to http://localhost:3000 → Settings → API Keys → Delete old → Create new
# Update envless entries:
envless add LANGFUSE_PUBLIC_KEY <new-pk>
envless add LANGFUSE_SECRET_KEY <new-sk>
```

**Why this matters**: Even though these are credentials to a localhost-only service, leaking them via shell rc means they appear in process listings (`ps aux`), subshell environments, and any tool that dumps env (bug reporters, analytics SDKs, etc.). Use envless exclusively — see `references/creds.md`.

---

## Additional edge case: Langfuse SDK version drift

**Symptom**: The Stop hook silently ingests zero traces despite returning exit 0. Log shows no errors.

**Root cause**: The `langfuse` Python SDK ≥5.x changed internal API signatures (`_otel_tracer`, `_create_observation_from_otel_span`). The hook was written against 4.x.

**Fix**: Pin to 4.x:
```bash
/opt/homebrew/bin/python3.12 -m pip install --user --break-system-packages "langfuse>=4.0,<5"
/opt/homebrew/bin/python3.12 -m pip show langfuse | grep Version
# → Version: 4.x.y
```

The `assets/requirements.txt` in the skill dir pins this range. Re-run the install step to reset the environment.
