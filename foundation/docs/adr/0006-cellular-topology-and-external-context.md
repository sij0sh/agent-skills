# 0006. Cellular topology, external context, and delegated repo-topo engine

Date: 2026-12-06
Status: accepted

## Context

`foundation` governs repository perimeter hygiene (pinned runtimes, CI parity, credential inventories, ADRs, and diff-scoped guardrails via `ci-guard`). As repositories grow from 5k LoC to 100k–1M LoC—especially with parallel coding agents—perimeter checks alone do not prevent cross-feature coupling, context-window bloat, undeclared external dependencies, or multi-session brownfield migration drift.

## Decision

Unify perimeter and interior topology governance inside `foundation` (`0.3.0`) while preserving the skill's `Python 3.9+ stdlib-only`, `stateless`, and `read-only` invariants:

1. **Capabilities:** Add `topology-bounded`, `external-context`, and `migration-ratchet` to `scripts/workflowlib/registry.py` (19 total, within ADR 0003's ~30-entry ceiling).
2. **Stdlib Validation:** Add `scripts/validate_topology.py` (Python 3.9+ stdlib-only, read-only) to validate `.agents/maps/root.map.json` (`repo.map/1`), `.agents/system-context.yaml`, `.agents/constraints.yaml`, `.agents/waivers.json` (`repo.waivers/1`), `.agents/migration-ledger.json` (`repo.migration/1`), and external env/host closure.
3. **Delegated Engine Contract:** Mirror ADR 0004 (`guard.py`) with `scripts/workflowlib/topology.py` probing an optional `repo-topo` binary on `PATH` (`build-maps`, `scope-pack`, `mri`, `migration next`) via JSON/exit-code (`0`/`2`/`3`) subprocess contracts. Provide a reference implementation under `tools/repo_topo/`.
4. **Day-1 Assets:** Provide zero-dependency Day-1 starter templates (`assets/topology/`) so small repos pay near-zero overhead until graduation tripwires fire.

## Consequences

- Small repos can mark the new capabilities `n/a` at `assess` with zero runtime overhead.
- Greenfield repos get Day-1 `repo.map/1` and boundary templates that graduate seamlessly to `repo-topo` at Stage 2+ without changing `.agents/` paths or schemas.
- `foundation/scripts/` remains 100% Python 3.9+ stdlib-only.
