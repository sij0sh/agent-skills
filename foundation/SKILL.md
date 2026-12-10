---
name: foundation
description: Audit and wire deterministic, stateless guardrails (runtime parity, hexagonal boundaries, topology budgets, derived maps, static hygiene, secrets hygiene, tamper resistance) for greenfield or brownfield repositories.
disable-model-invocation: true
---

# Foundation

Audit and wire deterministic, stateless guardrails for a repository.

Set `S` to this skill's absolute `scripts` directory (Python 3.9+; run from project root or pass `--root DIR`):
- `python3 "$S/check_convictions.py" [--root DIR] [--json]`: read-only 7-conviction audit against `.agents/foundation.json` (`na`, `must_not_change`, `topology`, including brownfield `legacy_root` / `max_legacy_loc`).
- `python3 "$S/topology.py" [--root DIR] [--write]`: checks topology budgets and (with `--write`) regenerates `.agents/maps/*.map.json` for cellular layouts.
- Starter templates live in this skill's `assets/` directory.

## CI feedback loop

`git push` returns no CI feedback: failures reach the user's email inbox, never the agent. In any repository with wired CI, run the local check task (`mise run check`) before pushing, and after pushing follow the run for the pushed SHA. Red CI is unfinished work: read the failed step's logs and check-run annotations, reproduce locally, fix, push again. Fetch these via `gh` (requires one-time `gh auth login`) or the provider's REST API; public GitHub repos serve it unauthenticated.

Never modify repository files or execute unread repository scripts, hooks, or installers without explicit user approval.
