# ADR 0002 — Credentials live in envless, never in a file under the skill dir

Status: Accepted
Date: 2026-05-24

## Context

The skill requires three runtime credentials:
- `LANGFUSE_PUBLIC_KEY`
- `LANGFUSE_SECRET_KEY`
- `LANGFUSE_BASE_URL`

Storing these in a plaintext file inside the skill directory creates
several risks: files drift between machines, they leak via shell
history (e.g. `cat creds.sh`), and contributors occasionally commit
them by accident despite `.gitignore` entries.

`references/creds.md` exists to document the credential policy, not
to store values.

## Decision

All credential resolution goes through `envless` exclusively.
`scripts/_creds.sh` sources credentials via:

```sh
envless exec -- env | grep '^LANGFUSE_'
```

No plaintext cache files. No inline exports in skill scripts.
`references/creds.md` is documentation only — it describes what
the variables mean and how to set them, but holds no values.

## Consequences

- `envless` is a hard prerequisite. `references/install.md` documents
  it as such with a verification step.
- Credential rotation is a single operation: `envless add
  LANGFUSE_SECRET_KEY <new-value>` — no file hunts required.
- Shell history does not capture secret values (envless resolves
  them at subprocess spawn time, not via shell expansion in the
  calling terminal).
- Users who prefer a different secret manager (1Password CLI,
  Doppler, etc.) must adapt `_creds.sh` themselves; this is noted
  in `references/creds.md` as a supported customization point.
