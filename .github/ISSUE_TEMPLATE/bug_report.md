---
name: Bug report
about: Report a problem with the skill
labels: bug
---

## Environment

| Field | Value |
|---|---|
| OS | <!-- e.g. macOS 15.2, Ubuntu 24.04 --> |
| Docker version | <!-- `docker --version` --> |
| Langfuse stack version | <!-- from `docker compose ps` image tags or `LANGFUSE_IMAGE_TAG` --> |
| Python version | <!-- `python3 --version` --> |
| Skill version | <!-- contents of `cat ~/src/skill-langfuse-local/VERSION` or the symlinked copy --> |

## Expected behavior

<!-- What should happen? -->

## Actual behavior

<!-- What actually happens? Include any error messages verbatim. -->

## Steps to reproduce

1. 
2. 
3. 

## Smoke output

<details>
<summary><code>bash skills/langfuse-local/scripts/_test-smoke.sh</code></summary>

```
<!-- paste full output here -->
```

</details>

## Hook log snippet

<details>
<summary><code>tail -50 ~/.claude/state/langfuse_hook.log</code></summary>

```
<!-- paste last 50 lines here -->
```

</details>

## Forbidden-literal grep hits (defense in depth)

<details>
<summary><code>bash skills/langfuse-local/scripts/_check-no-personal-data.sh</code></summary>

```
<!-- paste output here; "No forbidden literals found" is the expected clean result -->
```

</details>
