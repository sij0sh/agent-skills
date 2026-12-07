# Plan: tiered rename plan

Worq plan agent · final revision after review · 2026-12-07

## Request

USER REQUEST: "draft fixes for each tier" — for the completed naming review of this repo (/home/joshsimon/Projects/pi-skills/foundation, a pi "foundation" skill), draft the rename/fix plan grouped into the approval tiers below, for SEPARATE user approval before any code edit. You are READ-ONLY: read/grep only; do NOT edit code; do NOT run any project script or test — verification commands belong in the plan for a later approved execute phase. Your only write is the plan document.

BACKGROUND: A three-scout naming audit (full reports attached) covered ~7.6k LoC: scripts/*.py + scripts/workflowlib/*.py, tools/repo_topo/**/*.py, tests/*.py, assets/topology/check-budgets.mjs + dependency-cruiser.cjs. Style layer is clean (snake_case/PascalCase/UPPER_SNAKE, no camelCase, no builtin shadowing); findings are semantic: misnomers, cross-module homonyms, synonym drift, cryptic locals. Constraints: Python 3.9+ stdlib-only; ruff.toml selects E4/E7/E9/F only; kebab-case CLI subcommands and JSON schema shapes are contracts; docs/adr/*.md are immutable records; VERSION 0.3.0 (+0.0.1 per commit at execute time).

METHOD: For EVERY rename, grep the whole repo (scripts/, tools/repo_topo/, tests/, assets/, docs/, references/, README.md, SKILL.md) and list EVERY occurrence site as file:line — including tests calling renamed functions and doc mentions. A rename missing its complete site list is an incomplete entry. For each tier give: change table (old -> new + all sites), execution order, verification commands for the execute phase (read README.md/guard wiring for the canonical checks — ruff, the test runner, validate scripts; LIST them, do not run them), and rollback note (one commit per tier). Anything that is a schema/contract change or policy decision must be flagged, never buried in a safe tier.

TIER 1 — safe module-internal renames:
1. Homonym constants: guard.py:17 TOOL=ci-guard -> GATE_TOOL; guard.py:18 + topology.py:13 RECORD=.agents/foundation.json -> RECORD_PATH; topology.py:12 TOOL=repo-topo -> TOPO_TOOL; steps.py:23 RECORD=decisions-record (a string id, not a path) -> RECORD_ID.
2. steps.py:147 _text (returns bool) -> is_nonempty; steps.py:164 _verboten -> _forbidden_token (caller :313).
3. Predicate-shaping: guard.py:159 _test_path, guard.py:126 available, steps.py:172 _covered, steps.py:192 _anchored -> is_* forms.
4. ci_read.py:172 clip -> truncate; :155 envelope -> new_envelope; :392 emit -> print_envelope (grep tests/test_ci_read.py call sites).
5. flow.py:15 launcher (str prefix) -> cmd_prefix; unify phase vs --stage on stage.
6. argv runners: cli.py:39 run, topology.py:128 run, steps.py:100 _run, guard.py:252 _run_gate -> one name run_argv (preserve public/private status).
7. registry.py:15/19 BOUNDARY_WIRING/SECRET_WIRING (substring match lists) -> *_TOKENS (grep usages + docs/deep-dive.html); registry.py FULL_SHA raw string vs compiled PLACEHOLDER (audit.py:34) — check usage, compile or leave with rationale.
8. Cryptic locals: steps.py:132 n; validate_topology.py:108 wid, :264 cid, :113 exp; audit.py:204 cap -> count, waiver_id, rule_id, expires, capability.
9. repo_topo internals: cli.py:21-46 p/p_maps/p_scope/p_mri/p_mig/p_next -> parser_*; scanner.py:86 t, dag.py:42 w, scanner.py:37 low, scanner.py:108 up, cluster.py:68 rest; scanner.py:160 m (regex match) vs btree.py:131 + scope_pack.py:50 m (metrics) -> match/metrics; dag.py:24 nested strongconnect -> _strongconnect; build_maps.py:8 write param -> should_write (keep --write flag); dag.py:59 leaked local -> neighbors.
10. tests: test_ci_read.py:92-96 step()/job() factories + *steps shadowing -> make_step/make_job or *parts; test_topology.py:15 _make_fake_bin -> make_fake_bin; test_validate_topology.py:12 vt alias -> full module name (~6 uses), :19/:65 c -> check.
11. check-budgets.mjs: :42 p -> filePath; :94/:316 w -> waiver/warning; :165 declRe -> declarationRe; :188 m -> match (5 sites :166-197); :228/:230 l -> layer; :294 (s,u) -> (total,unit); :250 v -> envVar; :310 l/f -> layer/file.

TIER 2 — multi-file in-repo unifications (safe):
1. walk (audit.py:70) vs walk_files (validate_topology.py:44); matches (audit.py:80) vs match_glob (validate_topology.py:87): unify NAMES only — the SKIP pruning policies differ (see OQ1), so do not merge implementations.
2. git() helpers audit.py:45, ci_read.py:178, validate.py:30 vs steps.py:412 _git: pick one naming direction, justify.
3. btree.py module rename -> cell_maps.py (not a B-tree; max_depth 2 at btree.py:234): fix docstring, 3 imports (build_maps.py:5, scope_pack.py:5, mri.py:2), grep btree for tests/other refs.
4. Cell-id variants: btree.py:46-47 cid, scope_pack.py:48-53 tid -> cell_id (ratchet.py:71 already cell_id; cluster.py:73 gid is a DIFFERENT concept — keep distinct).
5. Cluster vocabulary: cluster.py:62 propose_clusters vs mri.py:16 cell_paths / :22 proposed_cells -> proposed_clusters.

TIER 3 — contract/cache-sensitive (explicit strategy, user sign-off):
1. invs -> invariants (FileFact field ir.py:36; producers scanner.py:175/192; consumers btree.py:82/108; serializes via FileFact.to_dict into the sqlite cache — sqlite_cache.py:41 writes, ir.py:42 from_dict reads, cache at CACHE_REL sqlite_cache.py:9). Read how rows are keyed (rel_path, mtime_ns, size, digest) and recommend ONE migration strategy: tolerant from_dict accepting legacy invs, schema/version bump, or documented cache wipe. State exactly what silently breaks if skipped (old rows -> empty invariants).
2. blast_radius_leaks JSON key (scope_pack.py:88, topo.scope-pack/1): grep docs/references; verify workflowlib/topology.py payload handling is key-agnostic; options: rename key (+doc sync) vs keep key (local leaked rename already in Tier 1). Recommend.
3. ratchet.py:76 scope_pack_argv vs :83 check: determine if these are emitted JSON packet fields (schema => sign-off) or internal dicts (=> Tier 2); tier accordingly.
4. mri (cli.py:37, commands/mri.py): do NOT rename the subcommand (ADR 0006 contract). Expand the acronym in docstrings (mri.py:1,7) and optionally a gloss in references/cellular.md. Infer the expansion from code + ADR0006 + references; if ambiguous, list candidates as an OPEN QUESTION.

OPEN QUESTIONS — surface, never decide silently:
OQ1 SKIP (audit.py:23) vs SKIP_DIRS (validate_topology.py:16) contents differ (audit prunes vendor/target/.terraform but not .agents; validate_topology prunes .agents but not those) — policy decision, not a rename.
OQ2 ENV_OK duplicated (audit.py:31 = validate.py:17); validate.py:131 ENV_OK[:3] silently drops .envrc — consolidate or document (refactor beyond naming).
OQ3 mri expansion wording.
OQ4 blast_radius_leaks key rename vs keep.
OQ5 registry *_TOKENS judgment (grep docs/deep-dive.html for citations).

## Summary

Revised plan fixes all five findings: (1) Tier 3 is now a single commit 0.3.2→0.3.3 with single revert line, per-item alternative deleted; (2) T2.5 lists all six cell_paths sites (mri.py:16,18,21 + cluster.py:30,32,36) with deterministic rename-all to cluster_paths, verb kept, JSON key deferred; (3) T3.1 adds invs_idx at btree.py:186,197,228 → invariants_idx and replaces FIELDS with exact dict/pop from_dict code; (4) T1.10 corrected to vt :11 + :17,36,63,90,115,140 and c :19,65,141, deferral deleted; (5) T1.5 keeps persisted state['phase'] key unchanged (flow.py:27,52 + reads) and defers key migration to new OQ6 as CONTRACT/POLICY. Full tier tables, LIST-only verification, one-commit-per-tier rollback, and OQ1–OQ6 retained; no code edited or run.

# Rename/fix plan — grouped into approval tiers (READ-ONLY, no code edited) — REVISED

> USER REQUEST: "draft fixes for each tier" for the completed naming review. SEPARATE user approval required before any code edit. This plan is the only write. Execute phase bumps `VERSION` +0.0.1 per tier commit: Tier 1 →0.3.1, Tier 2 →0.3.2, Tier 3 →0.3.3 (single commit per tier, no alternatives).

**Method:** every rename was grepped across `scripts/`, `tools/repo_topo/`, `tests/`, `assets/`, `docs/`, `references/`, `README.md`, `SKILL.md`. `.agents/artifacts/**` and `.agents/plans/**` are generated bundles/plans — cited only to prove no shipped-code use; NOT edit targets. Every table lists definition + every use site as `file:line`. Schema/contract/persisted-state items carry `CONTRACT`/`POLICY` flags and never sit in Tier 1/2.

**Binding constraints:** Python 3.9+ stdlib-only; `ruff.toml:3-6` selects `E4,E7,E9,F`; kebab-case CLI subcommands are contracts (`build-maps`, `scope-pack`, `mri`, `migration next`, `--stage` at `scripts/workflow.py:28-29`, `tools/repo_topo/repo_topo/cli.py:25,31,37,42-44`); JSON schema shapes are contracts (`topo.build-maps/1`, `topo.scope-pack/1`, `topo.mri/1`, `topo.migration-next/1`, `repo.map/1`, `repo.waivers/1`, `repo.migration/1`); `docs/adr/*.md` immutable; `VERSION:1` is `0.3.0`.

**Revision notes (review findings 1–5 addressed):**
- F1: Tier 3 is now SINGLE commit `0.3.2→0.3.3` with single rollback line; per-item `tier3a/b/c/d` alternative DELETED.
- F2: T2.5 now lists ALL `cell_paths` sites (caller + callee) with a deterministic rename-all rule; conditional language removed; verb/noun resolved.
- F3: T3.1 now lists `invs_idx` (`btree.py:186,197,228`) with explicit rename decision and replaces undefined `FIELDS` with exact `from_dict` code using only existing names.
- F4: T1.10 now gives exact `vt` (`:11` + uses `:17,36,63,90,115,140`) and `c` (`:19,65,141`) lists; `:66,91,142` string lines removed; verify-at-execute deferral DELETED.
- F5: T1.5 keeps persisted `state['phase']` key UNCHANGED; only params/locals rename; persisted-key migration flagged `CONTRACT`/`POLICY` and deferred to new OQ6.

---

## TIER 1 — safe module-internal renames (ONE commit, `VERSION` 0.3.0→0.3.1)

Execution order T1: constants (1) → predicates/bools (2,3) → envelope helpers (4) → flow/cli params (5,6) → registry/sha (7) → locals (8,9,11) → tests (10). Rename definitions before call sites in the same commit; tests last.

Verification Tier 1 (LIST ONLY, do not run — canonical checks from `README.md:41-49` + `mise.toml:21-34`):
```
ruff check .
python -m unittest discover -s tests -v
python -m unittest discover -s tools/repo_topo/tests -v
python scripts/audit.py --root . > /tmp/audit.json
python scripts/validate.py --root . ; python scripts/validate_topology.py --root .
python -m compileall -q scripts tests
```
Rollback Tier 1 (deterministic, single commit): `git revert <tier1-commit>`.

### T1.1 Homonym constants → qualified names

| old | new | all sites |
|---|---|---|
| `guard.TOOL` (`scripts/workflowlib/guard.py:17`) | `GATE_TOOL` | def `:17`; uses `guard.py:86,107,137,142`; tests `tests/test_guard.py:23,47,396,410`, `tests/test_workflow.py:637`; prose `references/guardrails.md:122` (`TOOL` word, update if it names the symbol) |
| `guard.RECORD` (`guard.py:18`) | `RECORD_PATH` | def `:18`; use `:54`; tests `tests/test_guard.py:56,172` (`guard.RECORD`) |
| `topology.TOOL` (`scripts/workflowlib/topology.py:12`) | `TOPO_TOOL` | def `:12`; uses `:64,96,101,109,114`; tests use string `'repo-topo'` at `tests/test_topology.py:45,61` (no symbol use — no change) |
| `topology.RECORD` (`topology.py:13`) | `RECORD_PATH` | def `:13`; use `:28` |
| `steps.RECORD` (`scripts/workflowlib/steps.py:23`) | `RECORD_ID` | def `:23`; uses `:56,294,296,302,339,340,342,343`. Distinct from `steps.DECISIONS` (`:22`, path — do NOT touch) and test-local `RECORD` dict in `tests/test_workflow.py:21,48` (different namespace — do NOT touch, add comment) |

### T1.2 `steps._text` + `_verboten`

| old | new | all sites |
|---|---|---|
| `steps._text` (`steps.py:147`, returns `bool`) | `is_nonempty` | def `:147`; uses `:152,156,161,235,238,249,285,422,467,474,495`. `guard._text` (`guard.py:40`) and `topology._text` (`topology.py:19`) are `str\|None` — NOT renamed here |
| `steps._verboten` (`:164`) + `VERBOTEN` (`:144`) | `_forbidden_token` (keep `VERBOTEN`) | def `:164`; const `:144`; body `:167`; caller `:313` |

### T1.3 Predicate-shaping → `is_*`

| old | new | all sites |
|---|---|---|
| `guard.available` (`guard.py:126`) | `is_available` | def `:126`; uses `tests/test_guard.py:122`, `tests/test_workflow.py:639` |
| `topology.available` (`topology.py:88`) | `is_available` | def `:88`; use `scripts/workflowlib/steps.py:536`. Always qualified (`guard.is_available` vs `topology.is_available`) |
| `guard._test_path` (`guard.py:159`) | `is_test_path` | def `:159`; use `:245`. Collides by name with `tools/repo_topo/repo_topo/extractors/scanner.py:36` `is_test_path` — different domain, both qualified; acceptable |
| `steps._covered` (`steps.py:172`) | `is_covered` | def `:172`; uses `:291,297` |
| `steps._anchored` (`steps.py:192`) | `is_anchored` | def `:192`; use `:303` |

### T1.4 `ci_read` envelope helpers

| old | new | all sites |
|---|---|---|
| `clip` (`scripts/ci_read.py:172`) | `truncate` | def `:172`; uses `:265,266,294,340,385,445` |
| `envelope` (`:155`) | `new_envelope` | def `:155`; use `:421` |
| `emit` (`:392`) | `print_envelope` | def `:392`; uses `:355,369,379,389,431,435,439,446` |
| tests | — | `tests/test_ci_read.py` has NO direct imports of these three (subprocess-driven via `:135-150`); no test change |

### T1.5 `flow.launcher` + `phase`/`stage` — CONTRACT: persisted `state['phase']` key UNCHANGED in Tier 1

| old | new | all sites + rule |
|---|---|---|
| `launcher` params | `cmd_prefix` | `flow.py:15` (`show(phase, launcher)`), `:21,32,48` (`start/status/done` params), `:18,23,29,35,53,64` (uses); `cli.launcher` builder (`cli.py:17-22`) KEEP name; `scripts/workflow.py:32` (`launch = cli.launcher…`) → `cmd_prefix` var, `:33-35` pass-through |
| `phase` params/locals | `stage` / `stage_flag` | `flow.show` param `phase` (`flow.py:15`) → `stage`; inner flag-string local `stage` (`:16`) → `stage_flag`; `flow.start/status/done` display uses `:17-18,23,29,35,53,64` follow the param; `steps.advance` local `phase` (`steps.py:592`) → `stage` (`stage = state['phase']`; comparisons `:593,595` follow; `NEXT[phase]` → `NEXT[stage]`) |
| persisted key `state['phase']` | KEEP `'phase'` — NO CHANGE in Tier 1 (`CONTRACT`/`POLICY`, see OQ6) | constructed at `flow.py:27` (`state = {'phase': …}`), `:52` (`{'phase': stage}`); read at `:29,35,42,57,62`; written via `storage.write_json` (`flow.py:28,63`, `storage.py:37-38,45-50`); persisted file is `storage.base_dir(root)/workflow.json` (`flow.py:5-6`); stateful path documented at `scripts/workflow.py:6`. Renaming the key would break in-flight stateful runs (`{'phase':…}` unreadable) and `MODE` is mutable — so Tier 1 explicitly does NOT rename the key |

### T1.6 argv runners → `run_argv` family (preserve public/private)

| old | new | all sites |
|---|---|---|
| `cli.run` (`cli.py:39`) | `run_action` (EXCEPTION to `run_argv` — prints an action thunk, takes no argv) | def `:39`; use `scripts/workflow.py:36` |
| `topology.run` (`topology.py:128`) | `run_argv` | def `:128`; use `tests/test_topology.py:68` |
| `steps._run` (`steps.py:100`) | `_run_argv` | def `:100`; uses `:110,554,558` |
| `guard._run_gate` (`guard.py:252`) | `_run_gate_argv` | def `:252`; uses `:276,278`; local `run` var `:255,259` → `proc` |

### T1.7 Registry substring lists + `FULL_SHA`

| old | new | all sites |
|---|---|---|
| `BOUNDARY_WIRING` (`registry.py:15`) | `BOUNDARY_TOKENS` | def `:15`; import `scripts/audit.py:21`; use `audit.py:233`. Grep `docs/ references/ README.md SKILL.md assets/`: NO citations — safe |
| `SECRET_WIRING` (`registry.py:19`) | `SECRET_TOKENS` | def `:19`; import `audit.py:21`; use `audit.py:226`. Same grep: no citations — safe |
| `FULL_SHA` (`scripts/ci_read.py:53` raw) | KEEP raw (no compile) | def `:53`; use `:190` (single `re.match` site). `PLACEHOLDER` stays compiled (`audit.py:34`, use `:182`) |

### T1.8 Cryptic locals

| old | new | all sites |
|---|---|---|
| `n` (`steps.py:132`) | `questions_asked` | `:132-133` |
| `cap` (`audit.py:204`) | `capability` | def `:204`; body `:205-213`, `:253,257,259,261,263,265,273,285,287`; callers `:265,273` |
| `wid` (`validate_topology.py:108`) | `waiver_id` | `:108,112,115,117` |
| `exp` (`validate_topology.py:113` + `:333`) | `expires` | waiver `:113-117`; adapter `:333-335` |
| `cid` (`validate_topology.py:264` + `:329`) | `rule_id` (`:264`) / `cell_id` (`:329`) | constraints `:264,267,271,274,279,281,283,286`; ledger `:329,331,335,338,340,343` |

### T1.9 `repo_topo` internals

| old | new | all sites |
|---|---|---|
| `p/p_maps/p_scope/p_mri/p_mig/p_next`, `add_common(p)` (`cli.py:21-46`) | `parser/parser_maps/parser_scope/parser_mri/parser_mig/parser_next`, `add_common_args(argument_parser)` | `:21,25-26,31-35,37-40,42,44-47` |
| `t` (`scanner.py:85`) | `target` | `:85-86` |
| `w` (`dag.py:42`) | `member` | `:42-45` |
| `low` (`scanner.py:37`) | `lowered` | `:37-38` |
| `up` (`scanner.py:108`) | `levels_up` | `:108-109` |
| `rest` (`cluster.py:68`) | `remainder` | `:68-69` |
| `m` regex (`scanner.py:159-160,164-167,173`) | `match` | `:159-163,164-165,166-169,173` |
| `m` metrics (`btree.py:131-134,163-166,201-202,209`; `scope_pack.py:50-51,55-57`) | `metrics` | as listed |
| `strongconnect` (`dag.py:24`) | `_strongconnect` | def `:24`; `:34,52` |
| `write` (`commands/build_maps.py:8`) | `should_write` | def `:8`; uses `:19`; caller `cli.py:75` (`should_write=args.write`); message `:32` `--write` flag UNCHANGED. `topology.build_maps_argv(root, write=False)` (`topology.py:93,95`) → `should_write` in same commit (callers `tests/test_topology.py:73`) |
| `leaked` (`dag.py:59`) | `neighbors` | `:59,63,66-67`. Caller `scope_pack.py:68` `leaks` → `neighbors`; JSON key `:88` UNCHANGED here (Tier 3 OQ4) |

### T1.10 Tests (exact lists — no deferrals)

| old | new | all sites |
|---|---|---|
| `step`/`job` + `*steps` (`tests/test_ci_read.py:92,96`) | `make_step`/`make_job` + `*parts` | defs `:92,96`; uses `:169,185,186,187,209,223,224,237,255,256,316,373,398` |
| `_make_fake_bin` (`tests/test_topology.py:15`) | `make_fake_bin` | def `:15`; uses `:45,61` |
| `import validate_topology as vt` (`tests/test_validate_topology.py:11`) | `import validate_topology` | import `:11`; uses `:17,36,63,90,115,140` (the six `vt.run_checks` call sites). `tools/repo_topo/tests/test_repo_topo.py:73` same alias → same rename (uses `:91,93`); one commit covers both files |
| `c` (`test_validate_topology.py:19,65,141`) | `check` | `:19` (`all(c['status'] …)`), `:65` (`{c['name']: c['status'] …}`), `:141` (same). Lines `:66,91,142` are string asserts (`'btree topology budgets hold'`, `'migration ledger ratchet holds'`) — NOT `c` uses, excluded |

### T1.11 `check-budgets.mjs` locals (module-internal)

| old | new | all sites (`assets/topology/check-budgets.mjs`) |
|---|---|---|
| `p` (`:42`; also `:118-121`, `:161`) | `filePath` / `candidate` | `:42` (`toPosix`); `:118-121` (`const p = path.join…`) → `candidate`; `:161` (`.find((p) =>…)`) → `candidate` |
| `w` (`:94`, `:316`) | `waiver` / `warning` | `:94-109` loop + `w?.` uses; `:316` warnings loop |
| `declRe` (`:165`) | `declarationRe` | `:165-166` |
| `m` (`:166,167,174,188,195,196,197`) | `match` | 7 sites as listed |
| `l` (`:228,230,309`) | `layer` | `:228-230`, `:309` |
| `(s,u)` (`:294-296`) | `(total,unit)` | `:294-296` (3 reduces) |
| `v` (`:250`) | `envVar` | `:250-251` |
| `f` (`:272,277-282,284-290,310-312`) | `feature` | as listed (`file` rejected — collides with `filePath`; `host` loop `:255` already clear) |

---

## TIER 2 — multi-file in-repo unifications, NAMES ONLY (ONE commit, `VERSION` 0.3.1→0.3.2)

Execution order T2: walk/match (1) → git direction (2) → btree module (3) → cell-id (4) → cluster vocab (5). Pure renames, no logic change.

Verification Tier 2 (LIST ONLY):
```
ruff check . && python -m unittest discover -s tests -v && python -m unittest discover -s tools/repo_topo/tests -v
git grep -n 'audit\.walk\|audit\.matches\|from ..graph.btree\|\btid\b\|propose_clusters' -- scripts tools tests || true
python scripts/validate_topology.py --root .  # 'btree topology budgets hold' string UNCHANGED (T2.3 CONTRACT note)
```
Rollback Tier 2 (deterministic, single commit): `git revert <tier2-commit>`.

### T2.1 `walk`/`matches` → `walk_files`/`match_glob` (NAMES only; `POLICY` pruners differ — OQ1)

| old | new | all sites |
|---|---|---|
| `audit.walk` (`audit.py:70`) | `walk_files` | def `:70`; uses `:299,300,301` (`:73` is `os.walk`, unchanged) |
| `validate_topology.walk_files` (`:44`) | canonical — no change | def `:44`; uses `:350` |
| `audit.matches` (`:80`) | `match_glob` | def `:80`; uses `:286,300,301` |
| `validate_topology.match_glob` (`:87`) | canonical — no change | def `:87`; use `:285` |

Canonical: `walk_files` (not bare `walk`; collides with `steps.walk/:176` + `os.walk`) and `match_glob` (states glob semantics). `steps.walk/:176-184` nested helper → `_match_step` in same commit (uses `:180,182,184`). Pruning sets (`audit.SKIP/:23` vs `validate_topology.SKIP_DIRS/:16` vs `scanner.SKIP_DIRS/:11`) UNCHANGED (OQ1).

### T2.2 `git()` helpers vs `steps._git` → private `_git`

Sites: `audit.git` def `:45`, uses `:58,62-63,87`; `ci_read.git` def `:178`, uses `:189,422,424`; `validate.git` def `:30`, uses `:200,201,202`; `steps._git` def `:412`, uses `:429,508`; test-locals `tests/test_audit.py:71`, `tests/test_validate.py:13`, `tests/test_workflow.py:105` unchanged. No cross-module `from audit import git` (grep verified). Decision: unify on private `_git` for all four (internal wrappers). Signatures UNCHANGED (tuple vs str shapes stay; unifying shapes is out of scope).

### T2.3 `btree.py` → `cell_maps.py` (max depth 2)

Sites: file `tools/repo_topo/repo_topo/graph/btree.py:1` (docstring), `:115`, `:234` (depth evidence); imports `commands/build_maps.py:5`, `commands/scope_pack.py:5`, `commands/mri.py:2`; no direct test imports (driven via `topo_main` at `tools/repo_topo/tests/test_repo_topo.py:35,41-43,54,90`); `git grep btree` also hits `scripts/validate_topology.py:123,367`, `tests/test_validate_topology.py:39,66,91`, `tools/repo_topo/tests/test_repo_topo.py:94`, `docs/adr/0006:16`, `.agents/foundation.json:12,56` (record data — do NOT edit).
Execute: `git mv btree.py cell_maps.py` + 3 imports + 2 docstrings. Do NOT rename `check_btree_topology` or display string `'btree topology budgets hold'` — JSON output + test-asserted → `CONTRACT`, deferred (follow-up rename or keep, user signs).

### T2.4 Cell-id variants → `cell_id` (`gid` DISTINCT — keep)

| old | new | all sites |
|---|---|---|
| `cid` (`btree.py:46-47,68,88,126-127,137,158-159,165,188,191,193,195,197,199,209`) | `cell_id` | as listed |
| `tid` (`scope_pack.py:48-49,53`) | `cell_id` | as listed |
| `cid` (`ratchet.py:63,70,76,78,80`) | `cell_id` (`:71` key already `cell_id`) | as listed |
| `cid` (`cluster.py:39-41`) | `cell_id` | `:39-41` |
| `gid` (`cluster.py:73,83-84`) | KEEP (legacy-bucket group, NOT routed cell) | as listed + comment |
| `a,b` (`cluster.py:47-48`) | `cell_a, cell_b` | `:47-48` |

### T2.5 Cluster vocabulary — deterministic rule (all `cell_paths` → `cluster_paths`; verb kept; JSON key deferred)

Complete `cell_paths` site list (caller + callee, all renamed TOGETHER — no conditional):
- `tools/repo_topo/repo_topo/commands/mri.py:16` (`cell_paths = dict(flat_cells)`), `:18` (`cell_paths.update(dom['cells'])`), `:21` (`detect_seam_drift(commits, cell_paths, …)` call)
- `tools/repo_topo/repo_topo/graph/cluster.py:30` (`def detect_seam_drift(commits, cell_paths, …)` param), `:32` (`if not commits or not cell_paths`), `:36` (`ordered_cells = sorted(cell_paths.items())`)
- Deterministic rule: rename ALL SIX to `cluster_paths` in one commit (caller locals + callee param + both internal uses + the call). Rationale: caller and callee name the same dict (routed cell-id → path); renaming only one side leaves the flagged synonym and a caller/callee mismatch.
Verb vs noun resolved: `propose_clusters(facts)` (`cluster.py:62`, called at `mri.py:22` via import `:3`) is a factory VERB — KEEP function name. Data noun `proposed_cells` (`mri.py:22` local, `:49` use) → `proposed_clusters`. Emitted JSON key `'proposed_cells'` (`mri.py:38`, schema `topo.mri/1`; counted at `:49`) UNCHANGED in Tier 2 — renaming the wire key is SCHEMA → Tier-3 sign-off (defer; alternative renames key + ledger-seed sync + doc sync only with explicit approval).

---

## TIER 3 — contract/cache-sensitive (SINGLE commit, `VERSION` 0.3.2→0.3.3)

Execution order T3: (a) `invs` cache-tolerant rename → (b) `blast_radius_leaks` keep → (c) ratchet keep → (d) `mri` gloss. All in ONE commit; single rollback.

Verification Tier 3 (LIST ONLY):
```
ruff check . && python -m unittest discover -s tests -v && python -m unittest discover -s tools/repo_topo/tests -v
rm -rf .agents/artifacts/topo/index.db && python -m repo_topo.cli build-maps --root . --write --no-cache || true
git grep -n 'blast_radius_leaks\|proposed_cells\|scope_pack_argv\|"check"' -- tools scripts docs references assets || true
```
Rollback Tier 3 (deterministic, single commit): `git revert <tier3-commit>`.

### T3.1 `invs` → `invariants` (FileFact field + `invs_idx`) — `CONTRACT`/CACHE

Field sites: `tools/repo_topo/repo_topo/extractors/ir.py:36` (`invs: list`), `:38-39` (`to_dict` via `asdict`), `:42-43` (`from_dict` strict `cls(**data)`); producers `scanner.py:175,192`; consumers `btree.py(cell_maps.py):82` (`f.invs`), `:108` (`'invariants': invs` wire key already correct), `:196-197` (`surf['invariants']` loop).
Index sites (explicit decision): `btree.py:186` (`routes_idx, events_idx, invs_idx, ext_idx = …`), `:197` (`invs_idx[inv].append(cid)`), `:228` (`files_to_sync['.agents/maps/invariants.index.json'] = {… sorted(invs_idx.items())}`) — all INTERNAL locals whose serialized output key is already `invariants.index.json`: rename `invs_idx` → `invariants_idx` at all three sites in the same commit (safe; output path/key unchanged).
Cache sites: `store/sqlite_cache.py:9` (`CACHE_REL`), `:20` (DDL `payload TEXT`), `:31,34` (`from_dict(json.loads(row[3]))`), `:41` (`json.dumps(fact.to_dict())`); rows keyed `(rel_path, mtime_ns, size, sha256)` (`:24-30`).
Silent-break if skipped: post-rename `from_dict` on pre-rename rows (payload key `invs`) raises `TypeError` or yields `invariants == []` → `invariants.index.json` empties, closure/context loses links; `mtime_ns+size` fast-path reads stale rows until files change.
RECOMMENDED single strategy (tolerant reader, no version bump, no wipe):
1. Rename field `invs`→`invariants` (`ir.py:36`, `scanner.py:175,192`, `btree.py:82`, `invs_idx`→`invariants_idx` at `:186,197,228`).
2. Replace `ir.py:41-43` with EXACT code (no new constants, no undefined names):
```python
    @classmethod
    def from_dict(cls, data):
        cleaned = dict(data)
        if "invs" in cleaned and "invariants" not in cleaned:
            cleaned["invariants"] = cleaned.pop("invs")
        return cls(**cleaned)
```
Legacy rows self-heal on read; new rows write `invariants`; unknown keys still raise (strict, as before). Document in `sqlite_cache.py:1` docstring: `rm .agents/artifacts/topo/index.db` or `--no-cache` forces rescan. REJECTED: table version bump (heavy for ephemeral cache); wipe-only (full rescan + crash window).

### T3.2 `blast_radius_leaks` key (`scope_pack.py:88`, `topo.scope-pack/1`) — `CONTRACT`

Sites: `scope_pack.py:68` (`leaks = blast_radius_one_hop…` → `neighbors` in Tier 1), `:88` (`'blast_radius_leaks': leaks[:30]`); schemas `:19,34,72`; impl `dag.py:56-67`; consumer `scripts/workflowlib/topology.py` has NO `blast_radius` reference (key-agnostic passthrough `:128-146`, verbatim persist `:149-155`); shipped docs `references/cellular.md:23` (`read_only_context`, not the key), `assets/` (no key); example payloads in generated bundles only.
Options — user signs ONE (RECOMMENDED: (A) KEEP key, rename locals only; (B) RENAME key → `neighbors_1hop` + sync examples/docs + schema bump — breaking, only with explicit approval). Do NOT do (B) in a safe tier.

### T3.3 `ratchet.scope_pack_argv` (`:76`) vs `check` (`:83`) — emitted packet fields → `CONTRACT` (Tier 3)

Sites: `ratchet.py:69-85` packet (`:70 packet_id`, `:71 cell_id`, `:76 'scope_pack_argv'`, `:77-84 suggested_plan_item{…,check,evidence}`, `:83 'check'`); emitter `migration_next.py:29,52-58` (`'packet': packet` under `topo.migration-next/1`), `:40,47` server-side reads. Verdict: BOTH ARE emitted JSON read by agents/harnesses → SCHEMA → Tier 3. `suggested_plan_item` mirrors assess `ITEM_KEYS` (`steps.py:139`) but is produced by `repo-topo`. RECOMMEND (A) KEEP both keys (`check` matches plan vocabulary; `scope_pack_argv` self-describes); (B) rename (`check`→`check_argv`) only with schema bump + `references/brownfield.md:12`/`cellular.md:24` sync. Tier accordingly.

### T3.4 `mri` — do NOT rename subcommand (ADR 0006 `CONTRACT`); gloss only

Keep: `cli.py:37,78-80`, `topology.py:108-109`, `steps.py:32`, tests `test_topology.py:76`/`test_repo_topo.py:54`, `docs/adr/0006:16`, `references/cellular.md:15,24`. Gloss targets (doc-only): `commands/mri.py:1,7`, `cli.py:37` help. NO expansion exists in code/ADR/references (grep verified) — do NOT invent. Candidates OQ3: (a) Migration Readiness Index, (b) Module Relationship Index, (c) Map Readiness Inspection. Default: bare `mri` + `Structural and git co-change cluster report (mri)` with no expansion unless owner picks.

---

## OPEN QUESTIONS (never decided silently)

- **OQ1 — `SKIP` vs `SKIP_DIRS` contents differ (`POLICY`).** `audit.py:23` (prunes `vendor/target/.terraform`, not `.agents`) vs `validate_topology.py:16` (prunes `.agents`, not those) vs `scanner.py:11` (prunes `.agents+coverage`). Which trees must each tool see? Owner decides; Tier 2 does names only.
- **OQ2 — `ENV_OK` duplicated + `ENV_OK[:3]` drops `.envrc` (refactor).** `audit.py:31` = `validate.py:17`; `validate.py:131` slices `[:3]` while `audit.py:91`/`validate.py:228` use full tuple. Consolidate or document? Owner decides.
- **OQ3 — `mri` expansion.** Candidates (a)/(b)/(c) above; owner supplies or accepts bare gloss.
- **OQ4 — `blast_radius_leaks` keep vs rename.** T3.2 (A)/(B); owner signs.
- **OQ5 — registry `*_TOKENS` doc safety.** `docs/deep-dive.html` has NO `BOUNDARY_WIRING`/`SECRET_WIRING` citations (grep `docs/` verified — only pills for `validate_topology.py`/`repo-topo`/`check-budgets.mjs`); symbols appear only in `registry.py:15,19` + `audit.py:21,226,233`. Rename doc-safe; owner confirms token semantics.
- **OQ6 — persisted `workflow.json` state key `'phase'`→`'stage'` (`CONTRACT`/`POLICY`, deferred from T1.5).** Tier 1 keeps `'phase'` (sites `flow.py:27,29,35,42,52,57,62`, `steps.py:592-596`, storage `storage.py:37-38,45-50`, doc `scripts/workflow.py:6`). If ever renamed: requires read-both-keys migration (`state.get('stage', state.get('phase'))` + write-back) and a stateful-mode test with a pre-existing `{'phase':…}` file; in-flight stateful runs otherwise break. Owner decides whether to schedule (Tier-3-class change) or keep `'phase'` permanently with a comment.

---

## Criteria

- Tier 1: listed `git grep` for old names returns only allowed hits; `ruff` + both suites green; `audit/validate` JSON unchanged except names; `workflow.json` from stateful runs still reads (key unchanged).
- Tier 2: module `cell_maps.py` imports resolve; `git grep` for `..graph.btree`/`\btid\b`/caller-only `cell_paths` empty; `validate_topology --root .` behaviour + `'btree topology budgets hold'` string unchanged.
- Tier 3 (single commit): legacy `{"invs":…}` row reads as `invariants` non-empty; `topo.*` payloads validate under approved key set; `repo-topo mri --help` still offers `mri`.
- OQ1–OQ6 answered by owner text; no `docs/adr/*` modified; `VERSION` 0.3.1/0.3.2/0.3.3 after tiers 1/2/3.

## Decisions

- **D1 Homonyms → `GATE_TOOL/TOPO_TOOL/RECORD_PATH/RECORD_ID`.** Basis: distinct values/namespaces; qualified reads. Alternative shared constants module rejected (import-edge/test budget).
- **D2 `is_nonempty`; keep `guard/topology._text`.** Bool vs `str|None` contracts differ; minimal diff.
- **D3 `is_*` qualified.** Collisions (`is_available`, `is_test_path`) always module-qualified.
- **D4 `truncate/new_envelope/print_envelope`.** Names state truncation/creation/printing+scrub.
- **D5 Flow: params/locals → `stage`, persisted key stays `'phase'` (OQ6).** Basis: CLI is already `--stage`; persisted file is a separate schema. Alternative (rename key in Tier 1) rejected — breaks stateful runs, buries a contract.
- **D6 Runners → `run_argv` family + `cli.run_action` + `_run_gate_argv`.** Literal single name rejected (misnames `cli`, collapses gate semantics).
- **D7 `*_TOKENS`; `FULL_SHA` raw.** Substring-token semantics; single `re.match` site.
- **D8–D11 Locals as tabled.** Domain nouns; `feature` not `file` for units.
- **D12 Tier 2 names-only (`walk_files/match_glob`); pruners untouched (OQ1).**
- **D13 Git → private `_git`; signatures unchanged.**
- **D14 `btree→cell_maps`; check string kept (contract).**
- **D15 `cell_id` canonical; `gid` distinct.**
- **D16 All `cell_paths`→`cluster_paths` together; verb `propose_clusters` kept; data `proposed_cells`→`proposed_clusters`; wire key deferred to Tier 3.**
- **D17 Cache tolerant-reader with exact `dict`+`pop` code (no `FIELDS`); `invs_idx`→`invariants_idx`.**
- **D18 Blast key KEEP (recommended).** **D19 Ratchet keys KEEP (recommended, schema).** **D20 `mri` kept; gloss per OQ3.**

## Assumptions

- Grep sets for shipped dirs are complete; `.agents/artifacts/**` examples need sync only if Tier-3 (B) options are elected.
- No external importers of renamed privates (verified for Tier 1/2 sets; execute re-greps each old name pre-commit).
- `index.db` ephemeral/git-ignored; tolerant reader sufficient.
- One commit per tier with `+0.0.1` VERSION bumps; no code run during planning (verification listed for execute).

```json
{
  "requirements": [
    {"id": "R1", "statement": "Draft the rename/fix plan grouped into the approval tiers (Tier 1 safe module-internal, Tier 2 multi-file in-repo unifications, Tier 3 contract/cache-sensitive), for SEPARATE user approval before any code edit.", "observableTest": "Plan contains Tier 1 / Tier 2 / Tier 3 sections each with change table, execution order, verification commands, and rollback note; no code file modified."},
    {"id": "R2", "statement": "For EVERY rename, grep the whole repo (scripts/, tools/repo_topo/, tests/, assets/, docs/, references/, README.md, SKILL.md) and list EVERY occurrence site as file:line; a rename missing its complete site list is an incomplete entry.", "observableTest": "Each entry lists definition plus all uses as file:line; spot-check via git grep returns no unlisted shipped-code hit."},
    {"id": "R3", "statement": "For each tier give: change table (old -> new + all sites), execution order, verification commands for the execute phase (read README.md/guard wiring for the canonical checks — ruff, the test runner, validate scripts; LIST them, do not run them), and rollback note (one commit per tier).", "observableTest": "Each tier has a change table, ordered steps, a fenced LIST-only verification block, and a single-commit revert line with deterministic VERSION sequence."},
    {"id": "R4", "statement": "Anything that is a schema/contract change or policy decision must be flagged, never buried in a safe tier.", "observableTest": "Schema/contract/persisted-state items carry CONTRACT/POLICY flags in Tier 3 or OPEN QUESTIONS, never in Tier 1/2 tables."},
    {"id": "R5", "statement": "Remain READ-ONLY: read/grep only; do NOT edit code; do NOT run any project script or test; the only write is the plan document.", "observableTest": "Working tree has no code modifications; only the plan document is added via submit."},
    {"id": "R6", "statement": "Respect constraints: Python 3.9+ stdlib-only; ruff.toml selects E4/E7/E9/F only; kebab-case CLI subcommands and JSON schema shapes are contracts; docs/adr/*.md are immutable records; VERSION 0.3.0 (+0.0.1 per commit at execute time).", "observableTest": "Plan cites constraint sources, proposes no violations, and schedules VERSION 0.3.1/0.3.2/0.3.3 for tiers 1/2/3."},
    {"id": "R7", "statement": "Surface OPEN QUESTIONS OQ1-OQ5, never decide silently (SKIP vs SKIP_DIRS policy, ENV_OK duplication and ENV_OK[:3] drop, mri expansion wording, blast_radius_leaks key rename vs keep, registry *_TOKENS judgment with docs/deep-dive.html citations).", "observableTest": "OPEN QUESTIONS lists OQ1-OQ5 (+OQ6 persisted-key deferral) with evidence, each left to the owner."}
  ],
  "slices": {
    "sharedContracts": ["scripts/workflowlib/registry.py", "tools/repo_topo/repo_topo/extractors/ir.py"],
    "slices": [
      {"name": "workflowlib", "writePaths": ["scripts/workflowlib/guard.py", "scripts/workflowlib/topology.py", "scripts/workflowlib/steps.py", "scripts/workflowlib/flow.py", "scripts/workflowlib/cli.py", "tests/test_guard.py", "tests/test_workflow.py", "tests/test_topology.py"], "task": "Tier 1 items 1-6 plus Tier 2 git-direction renames touching workflowlib; update paired tests."},
      {"name": "core-scripts", "writePaths": ["scripts/audit.py", "scripts/ci_read.py", "scripts/validate.py", "scripts/validate_topology.py", "assets/topology/check-budgets.mjs", "tests/test_audit.py", "tests/test_ci_read.py", "tests/test_validate.py", "tests/test_validate_topology.py"], "task": "Tier 1 items 4/7/8/10/11 plus Tier 2 walk/match unification; update paired tests."},
      {"name": "repo-topo", "writePaths": ["tools/repo_topo/repo_topo/cli.py", "tools/repo_topo/repo_topo/extractors/scanner.py", "tools/repo_topo/repo_topo/extractors/ir.py", "tools/repo_topo/repo_topo/graph/btree.py", "tools/repo_topo/repo_topo/graph/cluster.py", "tools/repo_topo/repo_topo/graph/dag.py", "tools/repo_topo/repo_topo/graph/ratchet.py", "tools/repo_topo/repo_topo/commands/scope_pack.py", "tools/repo_topo/repo_topo/commands/build_maps.py", "tools/repo_topo/repo_topo/commands/mri.py", "tools/repo_topo/repo_topo/commands/migration_next.py", "tools/repo_topo/repo_topo/store/sqlite_cache.py", "tools/repo_topo/tests/test_repo_topo.py"], "task": "Tier 1 item 9 plus Tier 2 btree/cell-id/cluster renames plus Tier 3 invs-cache migration, blast-key, ratchet-packet, and mri-gloss decisions with paired tests."}
    ]
  }
}
```

