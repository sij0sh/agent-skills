# Scanner, bridge, and renderer: how the numbers work

Reference for interpreting results, explaining numbers, or diagnosing a scan.
Do not recompute these metrics by hand.

## Modules (`scripts/`, stdlib Python 3.11+)

| Module | Role |
| --- | --- |
| `reportflow.py` | CLI: `scan`, `prep-commit`, `append`, `render`, `rollup`, `verify` |
| `remember_bridge.py` | Read-only subprocess client for sibling `remember.py` (JSON envelope v2, continuation paging, timeout, coverage notes) |
| `scan_facts.py` | Builds `facts/2`: layers, LoC, churn, edges, blast radius, test mapping, provenance |
| `commit_delta.py` | Computes diff stats, capability deltas, cross edges, reversibility, warning flags, commit packet |
| `validate.py` | JSON Schema validation, capability aggregation, strict partition/prose/flag matrix |
| `render_html.py` | Compiles the offline two-tab `report.html` (System Map + Build Log) |
| `render_svg.py` | SVG capability map and risk matrix |

`docs/report.html` is excluded from the file walk so rendering cannot change
its own input totals.

## `remember_bridge.py`

Discovers `remember.py` in priority order: `--remember-bin`, `$REMEMBER_BIN`,
sibling skill directory, `~/.agents/skills/remember/scripts/remember.py`,
`~/.claude/skills/remember/scripts/remember.py`. Always calls it as a read-only
subprocess with `--format json` and `--max-bytes`, checks
`schema_version == 2`, and follows `next[]` `effect == "delivery"` pages with
`show <ref>` up to 8 pages.

`prep-commit` passes `--include-current` on every history/session command so
the just-created commit's session prompt, tool runs, and outcomes are visible.
If `remember` is missing, fails, or returns `status == "partial"`, the packet
stamps `fallback_regex` (not installed) or `remember_partial` (present but
partial) and records `coverageNotes`. Renderer shows amber `fallback scan` or
`partial history` badges instead of green all-clear.

## Walk, layers, lines, churn

Skips `.git`, `node_modules`, `dist`, `build`, `coverage`, `.agents`,
`__pycache__`, `.venv`, `venv`, `target`, `vendor`, `results`, unreadable
files, and `docs/report.html`.

| Layer | Rule |
| --- | --- |
| `tests` | code file matching `.test.`/`.spec.`/`.fixture.`, `test_*.py`, `*_test.py`/`*_test.rs`, or under `test/`/`tests/`/`__tests__/` |
| `tooling` | code file under `scripts/`, `evals/`, `bench/`, `benchmarks/`, `tools/` |
| `product` | JS/TS under `src/`, `lib/`, `app/`, `packages/*/src/`; Rust under `crates/*/src/` or `src/`; Python anywhere except `setup.py`/`conftest.py` |
| `schemas` | under `schemas/` |
| `docs` | `*.md` |
| `config` | everything else |

- Script-only repos with no product-layer code promote their `tooling` code to
  product so the skill can report on itself.
- Go (`.go`) is unsupported and classifies as `config` with no edges.
- `lines`: newline count. `effectiveLoc`: non-empty lines not starting with
  `//` (or `#` for Python); block comments/docstrings partially excluded.
- `churn90d`: commits in the last `--days` (default 90) touching the file.
- `entries`: declared entries (`package.json` main/bin/exports/pi extensions
  mapping `dist/x.js -> src/x.ts`; Rust `lib.rs`/`main.rs`; Python
  `__main__.py`) unioned with zero-in-degree product files.

## Graph: AST via remember, regex fallback

When `remember` is available and exposes `nodes`/`edges` tables,
`scan_facts.py` queries typed `IMPORTS`, `CALLS_STATIC`, `TESTS`, and
`REFERENCES` edges, joins node paths, keeps edges whose endpoints are product
files (or test -> product for tests), and stores `kind` with provenance
`provider: "remember"`. `CALLS_STATIC` and `REFERENCES` are collapsed into the
file adjacency; `facts.edges` keeps deduped `(from, to, kind)` rows.

If `remember` is absent, or its graph returns no file-level edges while regex
finds some, it falls back to a Python port of the regex resolver:

- JS/TS: `import`/`export ... from`, dynamic `import()`, `require()`; relative
  resolution with `.js -> .ts` and `/index.*`; bare specifiers become
  `externalDeps` (`node:` excluded).
- Python: `import`, `from ... import`, relative imports. Roots: repo root,
  `src/`, package parents, and product file directories; stdlib filtered.
- Rust: `use` brace expansion (`crate::`/`self::`/`super::`/workspace crates)
  and file-backed `mod foo;`; `std`/`core`/`alloc`/`proc_macro`/`test` excluded.

Limits: no path aliases, no re-export chasing, no computed specifiers. Unresolved
aliases yield fewer edges, never invented ones.

Test mapping uses remember `TESTS` edges when present, else the same import
resolvers with a filename-stem fallback. Helpers get `isHelper: true` and no
targets. `primaryTarget`: stem match first, else lowest in-degree.
`hasInlineTests`: Rust `#[cfg(test)]`.

Per-file metrics: `blastPct` = % of product files transitively importing this
file; `exclusiveFiles` = files reachable from `entries` only through this file;
`fragility = blastPct * log2(1 + churn90d)` rounded to one decimal.

## ## Reference files and symbols

`scan_facts.py` still keeps `facts.files[]` product-code only so blast radius is
not diluted. Each file carries its Git blob hash (`blobSha`) and up to eight
top-level public declarations (`symbols`) from remember's graph or a regex
fallback. High-signal non-script files (schemas, manifests, guardrail configs,
and architectural docs) go into `facts.referenceFiles[]` with `kind`, `lines`,
`churn90d`, `blobSha`, and `referencedBy` from remember `REFERENCES` edges.
Lockfiles, generated assets, fixtures, and `docs/report-data/*` are skipped.

## `facts.json` provenance

- `provider`: `remember` or `fallback_regex`
- `status`: `ok` or `partial`
- `headSha`: current git HEAD or null
- `snapshotId`: remember graph snapshot ref when available
- `gapsCount`: remember graph gaps count
- `parsersUnavailable`: incomplete graph reasons or unavailable parser notes

## Commit packet rules (`commit_delta.py`)

`prep-commit` scans current product/test facts, extracts the parent commit tree
via `git archive` and scans it with the local fallback parser, then computes:

- Diff stats `locAdded`/`locDeleted`/`locDelta` over product files and
  `filesChanged` over product+test files.
- `mapSync`: added/deleted/renamed product files, touched capability ids, and
  current product files unassigned in `map.json`.
- `capabilityDeltas`: touched or changed capabilities with `blastBefore/After`,
  `locDelta`, `safetyBefore/After` (safety ratings `Strong|Moderate|Thin|None`).
- `blastDeltaPct`: largest capability blast-radius increase.
- `newCrossEdges`: cross-capability file edges absent from parent facts.
- `newDeps`: external dependencies present now but absent at parent.
- `reversibility`: `hard` if new dependency, foundation/schema change, or
  blast delta >= 15; else `moderate` if `COUPLING_JUMP` or > 5 files changed;
  else `easy`.
- `trivial`: product changed lines < 20 and no flags/cross edges/new deps.

### Deterministic flag triggers

| Flag | Severity | Trigger |
| --- | --- | --- |
| `COUPLING_JUMP` | high | New cross-capability edge, or `remember inspect` reports a cross-cutting sibling, or capability blast radius jumps >= 10 points |
| `UNVERIFIED_CHANGE` | med | Product changed lines > 30 AND (remember verified outcome not `succeeded`, or signals report `bugfix_without_test`/`verification_gap`; fallback: zero touched mapped tests) |
| `TEST_WEAKENED` | high | Signals report `test_weakened_after_failure`/`test_edited_after_failure`, or preset `test_weakening_sessions` matches session/paths; fallback: touched tests delete more lines than they add while product changed |
| `BLOAT_CEILING` | med | Any touched product file has > 500 lines or grew > 200 lines in one commit |
| `NEW_DEPENDENCY` | med | `facts.externalDeps` contains a package absent at parent |
| `SESSION_THRASH` | low | Two or more `failure_after_fix` or `correction_candidate` signal rows on touched files in the active session |
| `DESIGN_REVERSAL` | med | `possible_revision` linked to a touched path, or preset `vision_drift_tests` hits a test covering touched files |

When remember is missing or partial, session-only checks (`SESSION_THRASH`,
`DESIGN_REVERSAL`, remember-based `TEST_WEAKENED`) are skipped and recorded as
coverage notes; `remember` commands used are `describe`, `query` edges/gaps,
`trace REV`, `inspect --path ... --intent change`, `signals PATH`, `query
--preset test_weakening_sessions`, `query --preset vision_drift_tests`, and
`session_digests` / `episode_links` queries, all with `--include-current` during
prep.

## Renderer (`render_html.py`, `render_svg.py`)

Capability aggregates from facts + map:

- `lines`, `sharePct`, `fileCount`, `churn90d`: sums over member files.
- `blastPct`: % of files outside the capability transitively importing any
  member file.
- `deps` / `impactedCaps`: capability-level edges from `facts.edges`.
- Safety net: `Strong` (test/product LoC ratio >= 0.4, or >= 0.15 with inline
  Rust tests), `Moderate` (>= 0.15 or inline tests), `Thin` (> 0), else `None`.

Output is a single offline page (inline CSS/JS/SVG, no network):

1. **System Map tab:** KPI cards, effort stack bar, interactive capability map
   (click boxes to inspect blast radius/deps/source files), capability cards,
   risk-vs-churn matrix, takeaways, glossary, and a shared search box above two
   collapsed appendix panels. Product rows expand into simple terms blurbs,
   symbol-anchored pieces, deterministic Needs / Used by / Safety net wiring,
   and map or Build Log jump links. Reference rows expand into key rules and
   Referenced by wiring; the second panel is omitted when no reference files
   exist.
2. **Build Log tab:** reverse-chronological receipt cards with headline, plain
   summary, touched capability pills (click jumps to and highlights the box on
   System Map), what changed, strengths, watch-outs, reversibility badge,
   coverage badge, and collapsible evidence drawer (SHAs, files, session cites).
   Default view groups receipts by session/milestone (`<details>` story cards
   with cumulative line/blast delta, union flags, worst coverage); toggle to
   **Every Commit** for a flat timeline. Trivial `chore` receipts collapse to
   compact one-line maintenance entries. `pushback` prompts get one-click copy
   buttons. Superseded commit cards covered by a rollup are hidden while their
   SHAs stay in the rollup evidence; unreachable SHAs badge `squashed`.

`verify` rescans fresh facts, re-validates map, files blurbs, and ledger
strictly, writes `docs/report.html`, and removes the temp run directory.
