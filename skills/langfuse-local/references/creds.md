# Langfuse Local — Credential Policy

**Mode note**: This file is gitignored as part of the skill directory and contains no secrets.
It documents where credentials live and how to retrieve them — not the credentials themselves.
For first-time setup, see `references/install.md`.

---

## Policy: credentials live in envless only

The three Langfuse env vars are stored exclusively in **envless**. They are never:
- Hard-coded in this file
- Added to `~/.zshrc`, `~/.bashrc`, `~/.zprofile`, `~/.zshenv`, or any shell init file
- Committed to any git-tracked file
- Passed via command-line arguments (visible in `ps aux`)

To retrieve a credential, use:

```bash
envless get LANGFUSE_PUBLIC_KEY
envless get LANGFUSE_SECRET_KEY
envless get LANGFUSE_HOST
```

---

## The three env var names

| Env var | Format | Example prefix | Purpose |
|---|---|---|---|
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-` followed by alphanumeric string | `pk-lf-abc123...` | Identifies the project for ingestion API calls. Safe to log (not a secret). |
| `LANGFUSE_SECRET_KEY` | `sk-lf-` followed by alphanumeric string | `sk-lf-xyz789...` | Authenticates write access. Treat as secret — do not log or print unless explicitly asked. |
| `LANGFUSE_HOST` | HTTP URL, no trailing slash | `http://localhost:3000` | Base URL of the self-hosted Langfuse instance. For this setup, always localhost. |

All three are required for the Stop hook and for `scripts/metrics.py` to function.

---

## How scripts resolve credentials

Resolution order (prefer envless, fall back to file):

1. **envless** — `scripts/_creds.sh` calls `envless get <VAR>` for each of the three vars. If envless is installed and the key exists, this is used.
2. **Env block in `.claude/settings.local.json`** — Claude Code injects these into the hook process environment at run time. The hook reads them from the OS environment directly.

The file `references/creds.md` (this file) contains no actual credentials. There is no fall-back "read from file" path for the actual secret values.

---

## Setting credentials (initial or after rotation)

```bash
envless add LANGFUSE_PUBLIC_KEY pk-lf-<your-key>
envless add LANGFUSE_SECRET_KEY sk-lf-<your-key>
envless add LANGFUSE_HOST http://localhost:3000
```

After setting, verify:
```bash
envless get LANGFUSE_PUBLIC_KEY   # → pk-lf-...
envless get LANGFUSE_SECRET_KEY   # → sk-lf-...
envless get LANGFUSE_HOST         # → http://localhost:3000
```

---

## Rotation

1. Go to `http://localhost:3000` → **Settings → API Keys**.
2. Delete the old key pair.
3. Create a new key pair. Copy both public and secret keys.
4. Update envless:
   ```bash
   envless add LANGFUSE_PUBLIC_KEY pk-lf-<new-key>
   envless add LANGFUSE_SECRET_KEY sk-lf-<new-key>
   ```
5. Restart any open Claude Code sessions so the Stop hook picks up the new values.

---

## Audit

If you suspect credentials were exported to your shell rc, run:
```bash
grep -r LANGFUSE_ ~/.zshrc ~/.zprofile ~/.bashrc ~/.profile ~/.zshenv 2>/dev/null
env | grep LANGFUSE_
```

Both should print nothing during a normal shell session. If they print values, follow `references/troubleshooting.md` §8 to remove and rotate.

---

## Login credentials (Langfuse web UI)

The Langfuse web UI login (email + password) is separate from the API keys. The email used at setup was `admin@local.test` (or any local-only address you chose). If you forget the password:

1. The Langfuse admin API allows password reset for self-hosted instances — see the Langfuse docs on admin operations.
2. Alternatively, drop and recreate the Postgres volume (loses all data) and redo §6 of `references/install.md`.

Web UI credentials are also stored in envless if you choose to:
```bash
envless add LANGFUSE_ADMIN_EMAIL admin@local.test
envless add LANGFUSE_ADMIN_PASSWORD <your-password>
```

This is optional — `scripts/open-ui.sh` uses these if present for auto-login via Playwright; otherwise it opens the URL and prints the email to stdout for manual entry.
