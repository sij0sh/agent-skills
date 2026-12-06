# AGENTS.md

## Architecture and Boundaries

One-way dependency direction:
`src/shell -> src/flows -> src/features/<name> -> src/kernel, src/contracts`

- `src/shell/`: App boot, top-level router, read-only session/theme context, typed event bus.
- `src/flows/`: Thin multi-feature step orchestration only. Zero deep domain UI.
- `src/features/<name>/`: Self-contained vertical cell (UI, local state, API client, query keys, tests).
- `src/kernel/`: Domain-free UI primitives (`ui/`) and pure stateless utilities (`stdlib/`).
- `src/contracts/`: Wire schemas for cross-feature events (`events.ts`) and typed route builders (`routes.ts`).

Filename grammar:
- `index.ts(x)`: Sole public export surface for a cell.
- `*.internal.*`: Private to its owning unit.
- `*.seam.test.*`: Cross-boundary contract test (protected suite).
- `*.fixture.*`: Deterministic sandbox data (never imported by production code).

## Hard Rules

1. Zero cross-feature imports; communicate across cells only via `src/contracts/`.
2. No global mutable store; each cell namespaces its own server cache keys (`['<cell>', ...]`).
3. Closed styling inside `src/features/`: use `src/kernel/ui` primitives and semantic tokens only (no raw `<button>`, `<input>`, raw hex colors, or arbitrary spacing).
4. Intentional anti-DRY for domain logic: duplicate helpers under 50 LoC inside a cell; promote only pure, domain-free utilities used in 3+ cells to `src/kernel/stdlib/`.
5. Declare every env var in `.env.example` and `.agents/credentials.yaml`, and every outbound host in `.agents/system-context.yaml`.
6. Budget thresholds and graduation tripwires live in `.agents/foundation.json` (single source of truth). Do not edit `.dependency-cruiser.cjs`, `scripts/check-budgets.mjs`, `.agents/waivers.json`, `eslint.config.*`, or `knip.json` without explicit user approval (enforced by `ci-guard`).

## Required Workflow

1. Orient in O(log N): read `.agents/foundation.json` (`must_not_change`), `.agents/maps/root.map.json`, then only the target `cell.map.json` plus applicable entries in `.agents/constraints.yaml` and `.agents/system-context.yaml`.
2. Scope reads and edits to the single target cell (plus `src/contracts/` only for approved cross-boundary changes).
3. Run `mise run maps:write` whenever cell exports, files, or invariants change.
4. Run `mise run check` and resolve every failure before committing.
