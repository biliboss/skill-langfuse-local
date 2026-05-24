# ADR 0004 — Stop hook script pinned to python3.12 shebang

Status: Accepted
Date: 2026-05-24

## Context

`assets/langfuse_hook.py.template` is the Stop hook that runs after
every Claude Code session to emit a trace to Langfuse. The shebang
determines which interpreter runs it.

Two issues rule out the system `python3` on the canonical dev machine:

1. **pyexpat ABI break in Python 3.14.** The system python3 on macOS
   (Homebrew-managed) is currently 3.14, which carries a pyexpat C
   extension ABI change that crashes the langfuse SDK import path at
   hook invocation time.

2. **langfuse SDK 4.x + pydantic v1 compatibility code.** SDK 4.x
   ships pydantic v1 shims that are incompatible with Python 3.14's
   stricter C extension loading. The combination reliably produces an
   `ImportError` before any user code runs.

Python 3.12 is stable, widely available via Homebrew, and known to
work with langfuse SDK `>=4.0,<5`.

## Decision

Hardcode the shebang in the template:

```python
#!/opt/homebrew/bin/python3.12
```

`references/install.md` includes a verification step:

```sh
which python3.12 || brew install python@3.12
```

## Consequences

- macOS Homebrew users get a reliable, tested path with no manual
  shebang editing required.
- Linux users and CI runners do not have `/opt/homebrew/bin/python3.12`.
  The CI smoke-install job does not execute the hook; it only verifies
  the symlink exists. Linux users who want to run the hook must override
  the shebang to their local `python3.12` path — documented in
  `references/troubleshooting.md`.
- When Python 3.12 reaches end-of-life, this pin will need revisiting.
  The trigger is when langfuse SDK 5.x (or a patched 4.x) officially
  supports 3.13+, at which point the shebang can be relaxed to
  `/usr/bin/env python3`.
