---
name: foundation
description: Audit and wire deterministic, stateless guardrails (runtime parity, hexagonal boundaries, topology budgets, derived maps, static hygiene, secrets hygiene, tamper resistance) for greenfield or brownfield repositories. Invoke explicitly; writes only after user approval.
disable-model-invocation: true
---

# Foundation

Establish deterministic, stateless guardrails that let coding agents scale a codebase cleanly under hexagonal/cellular boundaries.

Set `S` to this skill's absolute `scripts` directory. Run from the project root, or add `--root DIR`. Use Python 3.9+ (`python` or `py -3` on Windows). Both `check_convictions.py` and `topology.py` are read-only by default and never execute target project code.

## When to use (and when to skip)

- Use to audit a repo's guardrails, or to wire them into a greenfield or brownfield repo.
- Skip for tiny scripts, generated code, or repos that do not want an architectural opinion.

## Workflow

1. **Audit:** Run `python3 "$S/check_convictions.py" --root . --json`. Read `.agents/foundation.json` if present (`must_not_change`, `na`, `topology`).
2. **Propose & Agree:** Present failing convictions grouped by impact, proposing the smallest change using the repo's existing ecosystem tools. Ask the user which fixes to apply and which convictions (if any) to record as `na`. Do not write files before approval.
3. **Wire:** Apply only approved items, adapting templates from this skill's `assets/`. Update `.agents/foundation.json` with approved `na` items, `must_not_change` boundaries, and any custom `topology` thresholds. For cellular repos, run `python3 "$S/topology.py" --root . --write`.
4. **Verify:** Re-run `python3 "$S/check_convictions.py" --root .` and any user-approved repo commands (such as `mise run check`). Report what passed and what remains; never claim green if any check failed or was skipped.

## The 7 Convictions

1. **runtime-parity**: Pinned runtimes (`mise.toml` + `mise.lock`, no `latest`), real `setup`/`lint`/`test`/`check` tasks, and CI invoking the same `mise run check` chain.
2. **hexagonal-boundaries**: Strict one-way DAG (`shell -> flows -> cells -> kernel/contracts`), zero cross-cell imports, barrel-only public APIs, enforced by an ecosystem tool (`dependency-cruiser`, `tach`, `import-linter`, or import tests) wired into `arch`/`check`.
3. **topology-budgets**: Non-test files `<= 400` LoC; cellular layouts enforce public barrels, filename grammar, `<= 15` direct children, and `<= 10k` LoC / `65k` tokens per cell (`scripts/topology.py`).
4. **derived-maps**: Machine-generated `repo.map/1` indexes (`.agents/maps/root.map.json` + `cell.map.json`) kept fresh in CI via `topology.py` and updated via `maps:write`.
5. **static-hygiene**: One fast formatter/linter per stack (`biome` for JS/TS, `ruff` for Python), strict typecheck + `knip` for TS, wired into `check`.
6. **secrets-hygiene**: `.env*` gitignored, zero tracked `.env` or `.agents/artifacts/` files, and a content-level scanner (`gitleaks`) wired into tasks or CI.
7. **tamper-resistance**: `ci-guard` diff gate wired in CI or `CODEOWNERS` protecting boundary, linter, and workflow configs; no tracked gate artifacts.

## Rules

- **Binary evidence, not presence.** A placeholder command (`echo`, `<your-*>`) or a tool never invoked by `check`/CI fails.
- **Stateless over hand-maintained.** Prefer compiler-derived maps, static boundary rules, and content scanners over manual YAML inventories or expiring waiver ledgers.
- **Brownfield ratchet.** Quarantine legacy code under one `legacy_root` with a single `max_legacy_loc` ceiling and forbid new `cells/*` from importing `legacy/*`.
- **Sandbox safety.** Never execute unread repository scripts, hooks, or installers; never deploy, provision paid infrastructure, touch production, or rotate secrets.
