---
name: foundation
description: Audit and wire deterministic, stateless guardrails (runtime parity, hexagonal boundaries, topology budgets, derived maps, static hygiene, secrets hygiene, tamper resistance) for greenfield or brownfield repositories.
disable-model-invocation: true
---

# Foundation

Audit and wire deterministic, stateless guardrails for a repository.

With `S` set to this skill's `scripts/` directory (Python 3.9+):
- `python3 "$S/check_convictions.py" [--root DIR] [--json]`: read-only 7-conviction audit against `.agents/foundation.json` (`na`, `must_not_change`, `topology`).
- `python3 "$S/topology.py" [--root DIR] [--write]`: checks topology budgets and regenerates `.agents/maps/*.map.json` for cellular layouts.
- `python3 "$S/check_guardrails.py" [--root DIR] [--json]`: runs convictions, `mise run check`, and GitHub Actions status, failed jobs/steps, and job-log verification for pushed commits via `gh api` (needs Actions: read).
- Starter templates live in `assets/`.

When wiring approved guardrails into a repository:
- Copy `$S/{check_guardrails,check_convictions,topology}.py` into `scripts/`.
- Ensure `AGENTS.md` instructs agents to run `python3 scripts/check_guardrails.py --root .` prior to commit, after push, or at end of session (create `AGENTS.md` if missing, or append one line if it exists; use `assets/AGENTS.cellular.md` for cellular layouts).

Never modify repository files or execute unread repository scripts, hooks, or installers without explicit user approval.
