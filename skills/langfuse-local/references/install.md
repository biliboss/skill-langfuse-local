# Langfuse Local — Install from Scratch

Step-by-step guide for a clean machine. Expected time: under 10 minutes if prerequisites are already installed.

Scope: single-user, single-Mac. Cross-machine portability is out of scope.

---

## 1. Prerequisites

Install and verify each tool before proceeding. The skill will not function without them.

### Docker runtime — OrbStack (recommended)

```bash
brew install --cask orbstack
open -a OrbStack
# Wait for the menu-bar icon to settle (~30s), then:
docker info | grep "Server Version"
```

OrbStack is preferred over Docker Desktop because it is faster to start and uses less RAM. If you already have Docker Desktop and it works, that is also fine.

If OrbStack is broken (dangling symlink, crash on open), see `references/troubleshooting.md` §1.

### python3.12

The Stop hook must use this exact minor version. Do **not** use `python3` (may resolve to 3.14+).

```bash
brew install python@3.12
/opt/homebrew/bin/python3.12 --version
# → Python 3.12.x
```

### envless

Credentials are stored in envless, never in shell rc or plain files.

```bash
# If not installed:
brew install envless   # or follow https://github.com/envless/envless
envless --version
```

### jq

Used by several scripts for JSON parsing.

```bash
brew install jq
jq --version
```

### gh (GitHub CLI)

Used by `metrics.py dora` to correlate git push events.

```bash
brew install gh
gh auth login
gh auth status
```

---

## 2. Create the skill directory

The canonical location is under the `pessoal` profile. If you are on a fresh machine that never had this profile, create the parent first:

```bash
mkdir -p ~/.claude-pessoal/skills/langfuse-local/{scripts,references,assets,evals}
```

If you are cloning from a backup or tar, extract there instead:

```bash
tar -xzf langfuse-local-skill.tar.gz -C ~/.claude-pessoal/skills/
```

---

## 3. Symlink for the secondary profile

Both CC profiles need the skill. Edit once, both profiles see the change:

```bash
mkdir -p ~/.claude-mukutu/skills
ln -s ~/.claude-pessoal/skills/langfuse-local ~/.claude-mukutu/skills/langfuse-local
```

Verify:
```bash
ls -la ~/.claude-mukutu/skills/langfuse-local
# → ... -> /Users/<you>/.claude-pessoal/skills/langfuse-local
```

If the symlink breaks after a profile wipe, re-run this command. The canonical in `pessoal` is unaffected.

---

## 4. Copy the docker-compose template

The skill ships a vendored template in `assets/docker-compose.langfuse.yml.template`. Copy it to your persistent Langfuse data directory:

```bash
mkdir -p ~/.langfuse-local
cp ~/.claude-pessoal/skills/langfuse-local/assets/docker-compose.langfuse.yml.template \
   ~/.langfuse-local/docker-compose.yml
```

Review the file and confirm:
- Postgres, ClickHouse, Redis, MinIO, langfuse-web, langfuse-worker service definitions are present.
- Port mapping for langfuse-web is `3000:3000` (or override if 3000 is taken — see `references/troubleshooting.md` §4).
- Named volumes are declared so data persists across `down/up` cycles.

---

## 5. Bring up the stack

```bash
bash ~/.claude-pessoal/skills/langfuse-local/scripts/up.sh
```

`up.sh` runs `docker compose -f ~/.langfuse-local/docker-compose.yml up -d` and then polls `/api/public/health` until it returns 200. First-time startup includes database migrations; expect 60–120 seconds.

If health check times out, tail the logs:
```bash
docker logs langfuse-local-web-1 --follow
```

See `references/troubleshooting.md` §3 for migration failures.

---

## 6. Sign up and create a project

Open the UI:
```bash
open http://localhost:3000
```

1. Click **Sign up**.
2. Email: `admin@local.test` (or any address — this is local-only, no email is sent).
3. Password: choose a strong password; you will store it in `references/creds.md` (see §7 note below).
4. Create an **organisation**: e.g., `personal`.
5. Create a **project**: e.g., `claude-code-sessions`.
6. Go to **Settings → API Keys** → Create new API key.
7. Copy the **Public key** (`pk-lf-...`) and **Secret key** (`sk-lf-...`).

---

## 7. Store credentials in envless

```bash
envless add LANGFUSE_PUBLIC_KEY pk-lf-<your-key>
envless add LANGFUSE_SECRET_KEY sk-lf-<your-key>
envless add LANGFUSE_HOST http://localhost:3000
```

Verify:
```bash
envless get LANGFUSE_PUBLIC_KEY
envless get LANGFUSE_SECRET_KEY
envless get LANGFUSE_HOST
```

See `references/creds.md` for the credential policy (what the 3 env var names mean, format, rotation guidance). Do **not** add these to your shell rc or any git-tracked file.

---

## 8. Install the Stop hook

Copy the template from the skill's assets directory and make it executable:

```bash
mkdir -p ~/.claude/hooks
cp ~/.claude-pessoal/skills/langfuse-local/assets/langfuse_hook.py.template \
   ~/.claude/hooks/langfuse_hook.py
chmod +x ~/.claude/hooks/langfuse_hook.py
```

Install the Langfuse Python SDK pinned to 4.x:

```bash
/opt/homebrew/bin/python3.12 -m pip install --user --break-system-packages "langfuse>=4.0,<5"
# Verify:
/opt/homebrew/bin/python3.12 -c "import langfuse; print(langfuse.__version__)"
# → 4.x.y
```

If you see a pyexpat error, see `references/troubleshooting.md` §2.

---

## 9. Configure the target project

In the root of any project where you want to capture Claude Code traces, create or update `.claude/settings.local.json`. This file is **project-scoped** and should be gitignored.

```json
{
  "env": {
    "TRACE_TO_LANGFUSE": "true",
    "LANGFUSE_PUBLIC_KEY": "$(envless get LANGFUSE_PUBLIC_KEY)",
    "LANGFUSE_SECRET_KEY": "$(envless get LANGFUSE_SECRET_KEY)",
    "LANGFUSE_HOST": "$(envless get LANGFUSE_HOST)"
  },
  "hooks": {
    "Stop": [
      "/opt/homebrew/bin/python3.12 /Users/<your-username>/.claude/hooks/langfuse_hook.py"
    ]
  }
}
```

Replace `<your-username>` with your actual macOS username. The `env` block with `envless get` shell expressions requires a Claude Code version that evaluates env values — if not supported, pre-expand the values (but treat that file as sensitive and add it to `.gitignore`).

After editing, reload the Claude Code session (close and reopen) so the new env block takes effect. See `references/troubleshooting.md` §5 if the hook log remains empty.

---

## 10. Smoke test

Run a short Claude Code session (a few turns), then exit. Confirm the trace appeared:

```bash
bash ~/.claude-pessoal/skills/langfuse-local/scripts/status.sh
```

`status.sh` prints a container health table, the most-recent trace timestamp, and the hook log modification time. If the most-recent trace is from your test session, the integration is working.

You can also open the UI and check the **Traces** tab:
```bash
open http://localhost:3000
```

Traces are grouped by `sessionId`. Each Claude Code session appears as a row with nested turns.

---

## Notes

- **Cross-machine portability**: not supported by this skill. Steps above are macOS + Homebrew + OrbStack only.
- **Upgrading Claude Code**: if traces stop after a CC upgrade, check for the "Missing session_id or transcript_path" error (`references/troubleshooting.md` §6).
- **Data persistence**: `docker compose down` without `--volumes` keeps all Postgres and ClickHouse data in named Docker volumes. Data survives machine reboots and OrbStack restarts.
- **Credential rotation**: if you rotate the Langfuse API keys, update all three envless entries and restart the CC session. The old keys are immediately invalid.
