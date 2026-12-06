# Cellular Topology & Scaling Rules

Enforce cheap structural invariants on Day 1 while deferring runtime complexity until numeric tripwires fire.

## Stage Progression (5k -> 100k -> 1M LoC)

1. **Stage 1: Cellular-Ready Monolith (5k–30k LoC)**
   - Layout: `src/{shell,kernel,contracts,flows,features/<name>}` with one `index.ts(x)` barrel per feature.
   - Tools: `assets/topology/dependency-cruiser.cjs` + `assets/topology/check-budgets.mjs` (or `import-linter` for Python) + `scripts/validate_topology.py`.
   - Budgets live once in `.agents/foundation.json` (`budgets` block); `check-budgets.mjs` emits `repo.map/1` at `.agents/maps/root.map.json` and `src/features/<name>/cell.map.json`.
   - Keep `enforce_cell_budgets: false` at Stage 1 (warns at 5k LoC / 35k tokens per feature, 30k LoC total).

2. **Stage 2: Hardened Workspace Cells (30k–250k LoC)**
   - *Tripwire:* Feature > 5k LoC / 35k tokens, or Total App > 30k LoC / > 6 features.
   - Promote `src/features/*` to workspace packages (`cells/*`), set `budgets.enforce_cell_budgets: true`, and adopt `repo-topo` (`build-maps`, `scope-pack`, `mri`) for Tree-sitter/SQLite-speed incremental maps and airlocked worker contexts.

3. **Stage 3: Fractal Domains & Cell Mitosis (250k–1M+ LoC)**
   - *Tripwire:* Cell > 10k LoC / 60k–65k tokens, or directory > 15 direct children (`max_children`).
   - Split oversized cells into `domains/<name>/{domain-shell,domain-contracts,cells/*}` while preserving the original public contract, keeping $O(\log N)$ B-Tree routing depth.

## Semi-Compliant & Brownfield Rules

- **Quarantine & Boy Scout Ratchet (`.agents/waivers.json`):** Baseline pre-existing violations with `owner` and `expires_at` (`YYYY-MM-DD`). Expired waivers fail `validate_topology.py` immediately. Run `repo-topo scope-pack` to include 1-hop leaked callers in `read_only_context`.
- **Brownfield Strangler Ratchet (`.agents/migration-ledger.json`):** Run `repo-topo mri` in `discover` to identify natural clusters and seed the ledger. Drive multi-session conversions statelessly via `repo-topo migration next` (`queued -> characterizing -> severing -> extracted -> hardened`), never prose handoffs.

## External Context & Hardened CI

- **External Context:** Declare every external API/DB/SaaS in `.agents/system-context.yaml` and non-code rules in `.agents/constraints.yaml` (`assets/topology/` templates). `scripts/validate_topology.py` checks closure against `process.env.*`/`os.environ` and outbound `https://` hosts.
- **Hardened CI & Naming:** Pair boundary checks with `gitleaks` (`secrets` task), `biome` (deterministic formatting), `ls-lint` (`assets/topology/ls-lint.yml` filename grammar), `semgrep` (`assets/topology/semgrep-cellular.yml`), `actionlint` + `zizmor`, `osv-scanner`, and `typos`.
