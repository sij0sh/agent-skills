# foundation

Stateless repository foundation skill and checker for hexagonal/cellular codebases.

## What It Checks (The 7 Convictions)

1. **runtime-parity** — Pinned runtimes (`mise.toml` + `mise.lock`, no `latest`), real `setup`/`lint`/`test`/`check` tasks, and CI running the same `mise run check` chain.
2. **hexagonal-boundaries** — One-way DAG (`shell -> flows -> cells -> kernel/contracts`) enforced by `dependency-cruiser`, `tach`, `import-linter`, or import tests wired into `arch`/`check`.
3. **topology-budgets** — Non-test files `<= 400` LoC; cellular layouts enforce public barrels, filename grammar, branching factor, cell LoC/token budgets, and optional brownfield `legacy_root` ratchets via `scripts/topology.py`.
4. **derived-maps** — Compiler-generated `repo.map/1` indexes (`.agents/maps/root.map.json` + `cell.map.json`) verified fresh in CI and updated with `maps:write`.
5. **static-hygiene** — One fast formatter/linter per stack (`biome` for JS/TS, `ruff` for Python), plus `tsc --noEmit` and `knip` for TypeScript.
6. **secrets-hygiene** — `.env*` gitignored, zero tracked `.env` or `.agents/artifacts/` files, and a content-level scanner (`gitleaks`) wired in tasks or CI.
7. **tamper-resistance** — `ci-guard` diff gate in CI or `CODEOWNERS` protecting boundary, linter, and workflow configs.

## Usage

```sh
# Check a repository (read-only)
python3 scripts/check_convictions.py --root /path/to/repo

# Regenerate repo.map/1 indexes for a cellular repository
python3 scripts/topology.py --root /path/to/repo --write

# Verify this repository (lint, tests, secrets, convictions)
mise install && mise run check
```
