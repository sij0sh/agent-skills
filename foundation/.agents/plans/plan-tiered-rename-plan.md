# Plan: tiered rename plan

Worq plan agent · submission for independent review · 2026-12-07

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

Plan drafts all tier renames with complete file:line site lists. Tier 1: 11 safe module-internal groups (homonym constants→GATE_TOOL/TOPO_TOOL/RECORD_PATH/RECORD_ID, is_nonempty/_forbidden_token, is_* predicates, truncate/new_envelope/print_envelope, cmd_prefix+stage, run_argv family with cli exception, *_TOKENS with FULL_SHA kept raw, cryptic locals, repo_topo parser/match/metrics/neighbors/should_write, test make_*/full-import/check, JS filePath/waiver/match/layer/feature/envVar). Tier 2: names-only unifications (walk_files/match_glob canonical, git→_git private, btree→cell_maps keeping check string, cell_id canonical with gid distinct, cluster noun unified with JSON key deferred). Tier 3: tolerant from_dict for invs→invariants cache migration (recommended), keep blast_radius_leaks key (recommended), ratchet packet fields ARE schema (keep recommended), mri subcommand kept with gloss OQ. OQ1–OQ5 surfaced unsolved. Each tier has execution order, LIST-only verification (ruff, both unittest suites, audit/validate/topology scripts, compileall), and one-commit rollback with VERSION +0.0.1 per commit. README/mise/ADR-0001/0006/SKILL constraints observed; no code edited or run.

# Rename/fix plan — grouped into approval tiers (READ-ONLY, no code edited)

> USER REQUEST: "draft fixes for each tier" for the completed naming review. SEPARATE user approval required before any code edit. This plan is the only write. Execute phase must bump `VERSION` +0.0.1 per tier commit (0.3.0 → 0.3.1 → 0.3.2 → 0.3.3).

**Method followed:** for every rename the whole repo was grepped (`scripts/`, `tools/repo_topo/`, `tests/`, `assets/`, `docs/`, `references/`, `README.md`, `SKILL.md`). `.agents/artifacts/source/*` and `.agents/plans/*` are generated bundles/plans — cited only when they prove no shipped-code use; they are NOT edit targets. Every table below lists definition + every use site as `file:line` (from grep/read). Anything that is a schema/contract or policy decision is flagged `CONTRACT`/`POLICY` and never buried in a safe tier.

**Contracts that bind all tiers (do not change without explicit sign-off):**
- Kebab-case CLI subcommands are contracts: `build-maps`, `scope-pack`, `mri`, `migration next`, `--write/--check`, `--stage` (`scripts/workflow.py:28-29`, `tools/repo_topo/repo_topo/cli.py:25,31,37,42-44`, `scripts/workflowlib/steps.py:592-596`).
- JSON schema shapes are contracts: `topo.build-maps/1`, `topo.scope-pack/1`, `topo.mri/1`, `topo.migration-next/1`, `repo.map/1`, `repo.waivers/1`, `repo.migration/1` (`tools/repo_topo/repo_topo/commands/*.py`, `scripts/validate_topology.py`).
- `docs/adr/*.md` are immutable records (ADR 0001, 0004, 0006 cited; do not edit).
- Python 3.9+ stdlib-only (`ruff.toml:3-6` selects `E4,E7,E9,F` only; `tests/test_imports.py` enforces); `VERSION:1` is `0.3.0`.

---

## TIER 1 — safe module-internal renames (one commit, `VERSION` 0.3.0→0.3.1)

Execution order T1: constants (1) → predicates/bools (2,3) → envelope helpers (4) → flow/cli (5,6) → registry/sha (7) → locals (8,9,11) → tests (10). Order matters: rename definitions before fixing call sites in the same commit; tests last so they assert new names.

Verification for Tier 1 execute phase (LIST ONLY, do not run now — canonical checks from `README.md:41-49` + `mise.toml:21-34`):
```
ruff check .
python -m unittest discover -s tests -v
python -m unittest discover -s tools/repo_topo/tests -v
python scripts/audit.py --root . > /tmp/audit.json
python scripts/validate.py --root . ; python scripts/validate_topology.py --root .
python -m compileall -q scripts tests
# equivalent: mise run lint / mise run test / mise run check / mise run validate
```
Rollback Tier 1: `git revert <tier1-commit>` (single commit; restores all Tier-1 renames + VERSION bump).

### T1.1 Homonym constants → qualified names

| old | new | all sites (def + uses) |
|---|---|---|
| `guard.TOOL` (`scripts/workflowlib/guard.py:17`) | `GATE_TOOL` | def `guard.py:17`; uses `guard.py:86,107,137,142`; tests `tests/test_guard.py:23,47,396,410`, `tests/test_workflow.py:637`; prose `references/guardrails.md:122` (`TOOL` word, update if it names the symbol) |
| `guard.RECORD` (`guard.py:18`) | `RECORD_PATH` | def `guard.py:18`; use `guard.py:54`; tests `tests/test_guard.py:56,172` (`guard.RECORD`) |
| `topology.TOOL` (`scripts/workflowlib/topology.py:12`) | `TOPO_TOOL` | def `topology.py:12`; uses `topology.py:64,96,101,109,114`; tests use string `'repo-topo'` at `tests/test_topology.py:45,61` (no symbol use — no change) |
| `topology.RECORD` (`topology.py:13`) | `RECORD_PATH` | def `topology.py:13`; use `topology.py:28` |
| `steps.RECORD` (`scripts/workflowlib/steps.py:23`) | `RECORD_ID` | def `steps.py:23`; uses `steps.py:56,294,296,302,339,340,342,343` (f-string + membership tests). Distinct from `steps.DECISIONS` (`steps.py:22`, path — do NOT touch) and test-local `RECORD` dict in `tests/test_workflow.py:21,48` (different namespace — do NOT touch, add comment) |

Rationale: `TOOL`/`RECORD` collide across `guard`/`topology`/`steps` with different values (`ci-guard` vs `repo-topo`; path vs record-id). Qualified names keep `guard.RECORD_PATH` vs `topology.RECORD_PATH` unambiguous at import sites. No schema change (constants are internal; binary names emitted in argv stay `ci-guard`/`repo-topo`).

### T1.2 `steps._text` + `_verboten`

| old | new | all sites |
|---|---|---|
| `steps._text` (`steps.py:147`, returns `bool`) | `is_nonempty` | def `:147`; uses `:152,156,161,235,238,249,285,422,467,474,495`. Collides by name with `guard._text` (`guard.py:40`, `str\|None`) and `topology._text` (`topology.py:19`, `str\|None`) — those two are NOT renamed here (see Decisions) |
| `steps._verboten` (`steps.py:164`) + `VERBOTEN` (`steps.py:144`) | `_forbidden_token` (keep `VERBOTEN` tuple name) | def `:164`; const `:144`; body `:167`; caller `:313` (`bad = _verboten(argv)`) |

### T1.3 Predicate-shaping → `is_*`

| old | new | all sites |
|---|---|---|
| `guard.available` (`guard.py:126`) | `is_available` | def `:126`; uses `tests/test_guard.py:122`, `tests/test_workflow.py:639` (`guard.available(root)`). Docstring `guard.py:127` update |
| `topology.available` (`topology.py:88`) | `is_available` | def `:88`; use `scripts/workflowlib/steps.py:536` (`topology.available(root)`). Still homonymous across modules but always qualified (`guard.is_available` vs `topology.is_available`) — acceptable, noted |
| `guard._test_path` (`guard.py:159`) | `is_test_path` | def `:159`; use `:245` (`all(_test_path(one)…)`). NOTE collision with `tools/repo_topo/repo_topo/extractors/scanner.py:36` `is_test_path` (different domain, both qualified — acceptable; alternative `is_test_file` rejected to keep minimal) |
| `steps._covered` (`steps.py:172`) | `is_covered` | def `:172`; uses `:291,297` |
| `steps._anchored` (`steps.py:192`) | `is_anchored` | def `:192`; use `:303` |

Also update `steps._kebab/:151`, `_invariant/:155`, `_argv/:160`, `_hex/:421` callers that take `_text` (`:152,156,161,422`) to call `is_nonempty` — same commit, no behaviour change.

### T1.4 `ci_read` envelope helpers

| old | new | all sites |
|---|---|---|
| `clip` (`scripts/ci_read.py:172`) | `truncate` | def `:172`; uses `:265,266,294,340,385,445` |
| `envelope` (`ci_read.py:155`) | `new_envelope` | def `:155`; use `:421` (`report = envelope()`) |
| `emit` (`ci_read.py:392`) | `print_envelope` | def `:392`; uses `:355,369,379,389,431,435,439,446` |
| tests | — | `tests/test_ci_read.py` has NO direct imports of `clip/envelope/emit` (exercised via subprocess `run_ci` `:135-150` + `jobs_payload/job/step` factories) — update only if a test imports them (grep confirms none); docstring `ci_read.py:393` + module docstring `:2-13` wording update |

### T1.5 `flow.launcher` + `phase` vs `--stage`

| old | new | all sites |
|---|---|---|
| `launcher` param (`flow.py:15,21,32,48`, `cli.launcher` `scripts/workflowlib/cli.py:17`) | `cmd_prefix` (for `flow.*` params; `cli.launcher` fn name KEEP — it builds the prefix) | `flow.py:15` (`show(phase, launcher)`), `:18` (`{launcher} done{stage}`), `:21,23`, `:29`, `:35`, `:48,53,64`; `cli.py:17-22` def + `scripts/workflow.py:32` (`launch = cli.launcher(__file__, root)`) + `workflow.py:33-35` (`launch` var passed as `cmd_prefix`); update local `launch` var name in `workflow.py:32-35` to `cmd_prefix` for consistency (internal only) |
| `phase` (`flow.py:15-16,27,35,42,50-52,57-62`, `steps.advance` `steps.py:592-596`) | `stage` | `flow.py:15` (`show(phase,…)`), `:16` (`--stage {phase}` + `STEP: {phase.upper()}` + `PROMPTS[phase]`), `:27` (`state['phase']`), `:35`, `:42`, `:50-52`, `:57-62`; `steps.py:592` (`phase = state['phase']`), `:593,595`; state dict key `'phase'` (`flow.py:27,42,52,57,62`, `steps.py:593-596`) → `'stage'` (internal dict only — NOT the CLI flag, which is already `--stage` at `workflow.py:29`). `flow._step/:38`, `_load/:9`, `_path/:5` unchanged |

Unify on `stage` because the user-visible contract is already `--stage S` (`workflow.py:29`, `SKILL.md:7-10`, all `done --stage` prompts). No state migration needed (stateless `MODE`, ADR 0001 — nothing persisted).

### T1.6 argv runners → `run_argv` family (preserve public/private)

| old | new | all sites + note |
|---|---|---|
| `cli.run` (`cli.py:39`) | `run_action` — EXCEPTION to literal `run_argv` (see Decisions) | def `:39`; use `scripts/workflow.py:36` (`cli.run(actions[…])`) |
| `topology.run` (`topology.py:128`) | `run_argv` | def `:128`; use `tests/test_topology.py:68` (`topology.run(root, […])`) |
| `steps._run` (`steps.py:100`) | `_run_argv` | def `:100`; uses `:110` (`audit.py`), `:554,558` (`validate.py`, `validate_topology.py`) |
| `guard._run_gate` (`guard.py:252`) | `_run_gate_argv` (preserve `gate` distinction) | def `:252`; uses `:276,278`; local `run` var `:255,259` → `proc` (incidental, same commit to avoid shadowing `run`) |

Decision recorded below: literal single name `run_argv` for all four would misname `cli.run` (prints an action, takes no argv) and collapse `_run` vs `_run_gate` (different retry/subprocess semantics). Preserve `public ↔ run_*` / `private ↔ _run_*` and gate qualifier.

### T1.7 Registry substring lists + `FULL_SHA`

| old | new | all sites |
|---|---|---|
| `BOUNDARY_WIRING` (`registry.py:15`) | `BOUNDARY_TOKENS` | def `:15`; import `scripts/audit.py:21`; uses `audit.py:233` (`any(token in text for token in BOUNDARY_WIRING)`). Grep `docs/`, `references/`, `README.md`, `SKILL.md`, `assets/`: NO citations (only `docs/deep-dive.html` pill mentions of `validate_topology.py`/`repo-topo`, not the symbol) — safe |
| `SECRET_WIRING` (`registry.py:19`) | `SECRET_TOKENS` | def `:19`; import `audit.py:21`; use `audit.py:226`. Same grep: no doc citations — safe |
| `FULL_SHA` (`scripts/ci_read.py:53`, raw string `r'^[0-9a-f]{40}([0-9a-f]{24})?$'`) vs compiled `PLACEHOLDER` (`scripts/audit.py:34`) | KEEP raw `FULL_SHA` (no compile) — see Decisions | def `:53`; use `:190` (`re.match(FULL_SHA, full)` — single call site, negligible perf; raw keeps diff minimal). `PLACEHOLDER` stays compiled (`audit.py:34`, uses `:182`). No test refs to `FULL_SHA` |

### T1.8 Cryptic locals

| old | new | all sites |
|---|---|---|
| `n` (`steps.py:132` in `check_interview`) | `questions_asked` (local) | `:132-133` (`n = payload.get('questions_asked')` + `isinstance(n,…)`) |
| `cap` (`audit.py:204` in `runs_task(cap,…)`) | `capability` | def `:204`; body `:205-213` (`.get(cap)`), `:253` (`derive(cap,…)`), `:257,259,261,263,265,273`, `:285,287` loop. Also `runs_task(cap,…)` callers `:265,273` |
| `wid` (`validate_topology.py:108`) | `waiver_id` | `:108,112,115,117` |
| `exp` (`validate_topology.py:113` waiver + `:333` adapter) | `expires` | waiver `:113-117`; adapter `:333-335` (`exp = str(adapter.get('expires_at')…)`). Same new name in both scopes (both are `expires_at` strings) |
| `cid` (`validate_topology.py:264` constraints loop + `:329` ledger loop) | `rule_id` (`:264`) / `cell_id` (`:329`) — two scopes, two names | constraints `:264,267,271,274,279,281,283,286`; ledger `:329,331,335,338,340,343`. Also `validate.py:178` `expires` already correct — no change (reference only) |

### T1.9 `repo_topo` internals

| old | new | all sites |
|---|---|---|
| `p, p_maps, p_scope, p_mri, p_mig, p_next`, `add_common(p)` (`cli.py:21-46`) | `parser, parser_maps, parser_scope, parser_mri, parser_mig, parser_next`, `add_common_args(argument_parser)` | `:21` (`def add_common(p)` + `p.add_argument`), `:25` (`p_maps = …`), `:26`, `:31` (`p_scope`), `:32-35`, `:37` (`p_mri`), `:38-40`, `:42` (`p_mig`), `:44` (`p_next`), `:45-47` |
| `t` (`scanner.py:85` in `resolve_ts_import`) | `target` | `:85-86` (`for t in targets: mapped = t.replace…`) — NOT the `scanner.py:86`?? confirmed `:85-86`; `targets` param `:71,81` unchanged |
| `w` (`dag.py:42` in `tarjan_sccs`) | `member` | `:42-45` (`w = stack.pop(); on_stack.remove(w); comp.append(w); if w == node`) |
| `low` (`scanner.py:37`) | `lowered` | `:37-38` (`low = rel_path.lower(); return any(m in low…)`) |
| `up` (`scanner.py:108`) | `levels_up` | `:108-109` (`up = level - 1; base_parts = parts[:…- up)]`) |
| `rest` (`cluster.py:68`) | `remainder` | `:68-69` (`rest = rel[len(norm_prefix):]; group = rest.split…`) |
| `m` (`scanner.py:159-160,164-167,173`) regex matches | `match` | `:159-163` (`for m in TS_IMPORT_RE…: spec = m.group…`), `:164-165`, `:166-169`, `:173` (`m.group(1) or m.group(2)`) |
| `m` (`btree.py:131-134,163-166,201-202,209`) metrics dicts | `metrics` | `:131` (`m = cnode['metrics']`), `:132-134`, `:163,165-166`, `:201-202,209`. Also `scope_pack.py:50-51,55-57` (`m = node['metrics']`) → `metrics` |
| `strongconnect` (`dag.py:24`) | `_strongconnect` | def `:24`; recursive `:34`; driver `:52`. Private-helper convention |
| `write` (`commands/build_maps.py:8`, `run_build_maps(root,facts,write=False)`) | `should_write` | def `:8`; uses `:19`; caller `cli.py:75` (`write=args.write` → `should_write=args.write`); message `:32` (`--write` flag text UNCHANGED — contract). NOTE `topology.build_maps_argv(root, write=False)` (`topology.py:93,95`) is the same boolean — rename to `should_write` in same commit for consistency (callers `tests/test_topology.py:73`, `steps`? grep shows only test + def) — flagged as consistency fix, flag text unchanged |
| `leaked` (`dag.py:59`) | `neighbors` | `:59,63,66-67`. Caller `scope_pack.py:68` (`leaks = blast_radius_one_hop…`) → `neighbors` local (key `blast_radius_leaks` at `:88` UNCHANGED here — Tier 3 decision OQ4) |

Unused-param note (no rename, informational): `scanner.extract_file_fact(root,…)` (`scanner.py:123`) — `root` unused (body uses `rel_path/text/known_files` only); caller `:215` passes `root`. Defer to execute phase as optional `_root` or drop — NOT in Tier 1 table to keep diff minimal (audit finding recorded, not actioned without approval).

### T1.10 Tests

| old | new | all sites |
|---|---|---|
| `step`/`job` factories + `*steps` (`tests/test_ci_read.py:92,96`) | `make_step`/`make_job` + `*parts` (rename factories AND variadic to break shadowing; alternative rename only param — rejected, factories read as builders) | defs `:92,96`; uses `:169,185-187,209,223-224,237,255-256,316,373,398` (all `job(…step(…))` call sites) |
| `_make_fake_bin` (`tests/test_topology.py:15`) | `make_fake_bin` | def `:15`; uses `:45,61` |
| `import validate_topology as vt` (`tests/test_validate_topology.py:11`, also `tools/repo_topo/tests/test_repo_topo.py:73`) | full `import validate_topology` | `test_validate_topology.py:11` + uses `:17,19,36,63,65,66,90,91,115,140,141,142`; `test_repo_topo.py:73` + uses `:91,93` — same rename in both files (one commit) |
| `c` (`test_validate_topology.py:19,65,141`) | `check` | `:19` (`all(c['status']…)`), `:65,141` (`{c['name']: c['status']…}`); also `:91`? (`by_name` uses `c`? verify at execute — pattern `c[`/`for c in`) |

### T1.11 `check-budgets.mjs` locals (all module-internal, no export)

| old | new | all sites (`assets/topology/check-budgets.mjs`) |
|---|---|---|
| `p` (`:42` `toPosix`) | `filePath` | `:42` (`const toPosix = (p) =>…`); other `p` at `:118-121` (`const p = path.join…`) and `:161` (`.find((p) =>…)`) are distinct scopes → rename to `filePath`/`candidate` respectively in same commit |
| `w` (`:94` waivers loop; `:316` warnings loop) | `waiver` / `warning` | `:94-109` (`for (const w of data.waivers)` + `w?.id`, `w?.[…]` ×5), `:316` (`for (const w of warnings)`) |
| `declRe` (`:165`) | `declarationRe` | `:165-166` (`const declRe = …; for (const m of raw.matchAll(declRe))`) |
| `m` (`:166,167,174,188,195,196,197`) | `match` | `:166` (`for (const m of raw.matchAll(declRe)`), `:167` (`export {…}`), `:174` (`export *`), `:188` (`INV_RE`), `:195` (contracts), `:196` (`ENV_RE`), `:197` (`URL_HOST_RE`) — 7 sites (task says 5 `:166-197`; execute must cover all 7) |
| `l` (`:228,230,309`) | `layer` | `:228-230` (`["shell",…].map((l) => measureUnit(l,…))`), `:309` (`layers.map((l) => [l.name,…])`) |
| `(s,u)` (`:294-296`) | `(total,unit)` | `:294` (`reduce((s,u) => s+u…)` ×3: `totalFiles/totalLoc/totalTokens` `:294-296`) |
| `v` (`:250`) | `envVar` | `:250-251` (`for (const v of unit.envRefs) … externals.envs.has(v)`) |
| `l`/`f` (`:272,277-282,284-290,310-312`) | `layer`/`file` → actually `feature`/`layer` | `:272` (`for (const f of features)`), `:277-282` (`f.name/f.path/…`), `:284-290` (`f.loc/f.tokens/f.name`), `:310-312` (`features.map((f) =>…)` + `l` in `:309`); rename `f` → `feature` (not `file` — it holds a feature unit; `file` already means `filePath` at `:184,250`) — deviation from literal `layer/file` justified to avoid new collision; `host` loop var `:255` (`for (const host…)`) already clear — no change |

---

## TIER 2 — multi-file in-repo unifications, NAMES ONLY (one commit, `VERSION` →0.3.2)

Execution order T2: walk/match (1) → git direction (2) → btree module (3) → cell-id (4) → cluster vocab (5). Each step is a pure rename (no logic change); run Tier-1 verification + `git grep` for old names after each step.

Verification Tier 2 (same as Tier 1 + contract checks):
```
ruff check . && python -m unittest discover -s tests -v && python -m unittest discover -s tools/repo_topo/tests -v
git grep -n '\bwalk\b\|\bmatches\b\|btree\|propose_clusters\|proposed_cells' -- scripts tools tests assets || true
python scripts/validate_topology.py --root .  # 'btree topology budgets hold' string UNCHANGED (see T2.3)
```
Rollback Tier 2: `git revert <tier2-commit>`.

### T2.1 `walk` vs `walk_files` / `matches` vs `match_glob` — unify NAMES, do NOT merge implementations (POLICY: SKIP pruning differs — see OQ1)

| old | new | all sites |
|---|---|---|
| `audit.walk` (`scripts/audit.py:70`) | `walk_files` | def `:70`; uses `:73` (os.walk internal — unchanged), `:299,300,301` (`paths = walk(root)`, `matches(paths,…)`) |
| `validate_topology.walk_files` (`scripts/validate_topology.py:44`) | already `walk_files` — canonical | def `:44`; uses `:350`; internal `:47` os.walk unchanged |
| `audit.matches` (`audit.py:80`) | `match_glob` | def `:80`; uses `:286,300,301` |
| `validate_topology.match_glob` (`validate_topology.py:87`) | already `match_glob` — canonical | def `:87`; use `:285` |

Canonical names: `walk_files` (returns files+dirs as posix paths; clearer than bare `walk` which collides with `steps.walk/:176` nested glob matcher and `os.walk`) and `match_glob` (states glob semantics; `matches` is vague). Implementations stay separate: pruning sets differ by design (OQ1). `steps.walk/:176-184` nested helper is a third scope — rename to `_match_step` in same commit to end the `walk` homonym (internal only, uses `:180,182,184`).

### T2.2 `git()` helpers (`audit.py:45`, `ci_read.py:178`, `validate.py:30`) vs `steps._git` (`steps.py:412`) — one naming direction

Sites: `audit.git` def `:45`, uses `:58,62-63` (`git_record`), `:87` (`tracked_env_files`), `:200-202` (`validate`-side? no — `validate.py:200-202` are `validate.git` uses); `ci_read.git` def `:178`, uses `:189,422,424`; `validate.git` def `:30`, uses `:200,201,202`; `steps._git` def `:412`, uses `:429,508`; test-local `git` helpers `tests/test_audit.py:71`, `tests/test_validate.py:13`, `tests/test_workflow.py:105` (`git_out`) — test-locals unchanged except import updates if renamed.
Decision: unify on private `_git` for ALL FOUR (they are internal subprocess wrappers; grep shows NO cross-module `from audit import git` / `from ci_read import git` — all uses are intra-module; `steps` already private). Alternative (keep public `git` for scripts, private `_git` for lib) rejected: perpetuates the public/private homonym the audit flagged and invites future `import git` collisions. Execute renames `audit.git→_git`, `ci_read.git→_git`, `validate.git→_git` + all intra-module call sites above. Signatures UNCHANGED (audit returns `(ok,stdout,error)` tuple; others return `str`/`stdout|None`) — callers already handle each shape; unifying signatures is out of scope (refactor, not rename).

### T2.3 `btree.py` module → `cell_maps.py` (not a B-tree; max depth 2 at `btree.py:234`)

Sites: file `tools/repo_topo/repo_topo/graph/btree.py:1` (docstring `B-Tree map compiler…`), `:115` (`Compile all B-Tree maps…`), `:234` (`max_depth` evidence — read at execute); imports `tools/repo_topo/repo_topo/commands/build_maps.py:5` (`from ..graph.btree import compile_maps`), `commands/scope_pack.py:5`, `commands/mri.py:2` (`discover_topology`); no test imports `btree` directly (`tools/repo_topo/tests/test_repo_topo.py` drives via `topo_main` CLI: `:35,41-43,54,90`); `git grep btree` also hits `scripts/validate_topology.py:123` (`check_btree_topology`), `:367` (record name `'btree topology budgets hold'`), `tests/test_validate_topology.py:39,66,91`, `tools/repo_topo/tests/test_repo_topo.py:94`, `docs/adr/0006:16`, `references/*` (no `btree` prose — verified), `.agents/foundation.json:12,56` (evidence strings naming `B-Tree` — record data, NOT code; do NOT edit without record-owner approval).
Execute: `git mv btree.py cell_maps.py`, update 3 imports + 2 docstrings. Do NOT rename `check_btree_topology` or the check-display string `'btree topology budgets hold'` in this tier — that string is JSON output (`checks[].name`) consumed by tests and possibly harnesses → CONTRACT, deferred to Tier 3/user sign-off (recommend follow-up rename to `cell topology budgets hold` with test sync, or keep).

### T2.4 Cell-id variants → `cell_id` (`ratchet.py:71` already canonical; `cluster.gid` DISTINCT — keep)

| old | new | all sites |
|---|---|---|
| `cid` (`btree.py:46-47,68,88,126-127,137,158-159,165,188,191,193,195,197,199,209`) | `cell_id` | `:46-47` (`cid = f'{dom.name}-{cell.name}'`), `:68` (param), `:88` (`'id': cid`), `:126-127,137`, `:158-159,165`, `:188` (`cid = cnode['id']`), `:191-199` (index appends), `:209` (message) |
| `tid` (`scope_pack.py:48-49,53`) | `cell_id` | `:48-49` (`for tid in targets: node = cell_nodes[tid]`), `:53` (`'id': tid`) |
| `cid` (`ratchet.py:63,70-71,76,78,80`) | `cell_id` | `:63` (`cid = cell.get('id')…`), `:70-71,76,78,80` (already `cell_id` key at `:71` — rename local to match) |
| `cid` (`cluster.py:39-41` in `detect_seam_drift`) | `cell_id` | `:39-41` (`[cid for cid, cpath…]`, `cell_commits[cid]`) — same concept (cell id), include for completeness |
| `gid` (`cluster.py:73,83-84`) | KEEP `gid` (group id under `src/legacy`, DISTINCT from routed `cell_id`) | `:73` (`for gid, group_files…`), `:83-84` (`'id': gid`, `source_globs …{gid}…`) — add comment stating distinction |
| `a,b` (`cluster.py:47-48` pair loop) | `cell_a, cell_b` | `:47-48` (`for (a,b), shared…: denom = min(cell_commits[a],…)`) — incidental clarity, same commit |

### T2.5 Cluster vocabulary → `proposed_clusters` / `cluster`

Sites: `cluster.propose_clusters` def `:62`, import+call `mri.py:3,22`; `mri.cell_paths` `:16-18,21` (dict of flat+domain cells passed to `detect_seam_drift` — rename to `cluster_paths`? Task Tier 2.5 lists `cell_paths` as variant; minimal rename: `cell_paths` → `cluster_paths` ONLY where it means routable cells, else keep); `mri.proposed_cells` `:22,38,49` (local + JSON key `'proposed_cells'` at `:38` + `sum(p['cut_set_count'] for p in proposed_cells)` at `:49`).
Execute: rename function `propose_clusters` → `propose_cluster_proposals`? NO — task says `→ proposed_clusters`. The function verb `propose_clusters` vs noun `proposed_clusters` are different roles: keep verb for function, use noun for data. Recommended Tier-2 rename: `proposed_cells` LOCAL (`:22,49`) → `proposed_clusters`; function name `propose_clusters` KEEP (verb is correct for a factory). JSON key `'proposed_cells'` (`:38`, schema `topo.mri/1`) UNCHANGED here — renaming the emitted key is a SCHEMA change → Tier 3 sign-off (see Decisions; alternative renames key + `suggested_ledger_seed` sync + doc sync).

---

## TIER 3 — contract/cache-sensitive (explicit strategy + user sign-off; one commit, `VERSION` →0.3.3, OR three separate commits if user prefers per-item rollback)

Execution order T3: (a) `invs` cache migration first (data layer), (b) `blast_radius_leaks` key decision, (c) ratchet packet fields, (d) `mri` gloss. Verify with full suite + cache-specific probes below. Rollback: `git revert <tier3-commit>` (or per-item commits `tier3a/b/c/d` if user elects — RECOMMEND per-item commits here despite "one commit per tier" default, because cache/schema items have independent blast radii).

Verification Tier 3 (LIST ONLY):
```
ruff check . && python -m unittest discover -s tests -v && python -m unittest discover -s tools/repo_topo/tests -v
rm -rf .agents/artifacts/topo/index.db && python -m repo_topo.cli build-maps --root . --write --no-cache || true
python - <<'EOF'
# cache-migration probe (execute phase): seed legacy row with {"invs": [...]}, read via new from_dict, assert invariants non-empty
EOF
git grep -n 'blast_radius_leaks\|proposed_cells\|scope_pack_argv\|"check"' -- tools scripts docs references assets || true
```

### T3.1 `invs` → `invariants` (FileFact field; serializes into SQLite cache) — CONTRACT/CACHE

Sites: field def `tools/repo_topo/repo_topo/extractors/ir.py:36` (`invs: list`), `to_dict/:38-39` (`asdict` — key follows field name), `from_dict/:42-43` (`cls(**data)` — strict, breaks on legacy rows); producers `scanner.py:175` (`invs = sorted(set(INV_RE…))`), `:192` (`invs=invs`); consumers `btree.py:82` (`f.invs`), `:108` (`'invariants': invs` output key — already `invariants` on the wire), `:196-197` (`surf['invariants']`); cache `store/sqlite_cache.py:9` (`CACHE_REL`), `:20` (DDL `payload TEXT`), `:31,34` (`from_dict(json.loads(row[3]))`), `:41` (`json.dumps(fact.to_dict())`); rows keyed by `(rel_path, mtime_ns, size, sha256)` (`sqlite_cache.py:24-30` fast-path `mtime_ns+size`, slow-path `sha256`).
What silently breaks if skipped: after rename, `from_dict` on a pre-rename row (payload key `invs`) raises `TypeError: unexpected keyword` or (if tolerated elsewhere) yields `invariants == []` → `btree` surface `invariants: []`, `invariants.index.json` empties, `validate_topology` external-closure/`scope_pack` context silently loses invariant links; `mtime_ns+size` fast-path means stale rows are READ (not recomputed) until files change.
RECOMMENDED migration (ONE strategy, tolerant-reader — no version bump, no wipe required):
1. Rename field `invs` → `invariants` (`ir.py:36`, `scanner.py:175,192`, `btree.py:82`).
2. Harden `from_dict` to accept legacy rows: `data = dict(data); if 'invs' in data and 'invariants' not in data: data['invariants'] = data.pop('invs'); data.pop('invs', None); return cls(**{k: v for k,v in data.items() if k in FIELDS})` (or explicit field list) — legacy cache rows self-heal on read; new rows write `invariants`.
3. Document ephemeral-cache note in `sqlite_cache.py:1` docstring (`rm .agents/artifacts/topo/index.db` or `--no-cache` forces full rescan; `.agents/artifacts/` is git-ignored per `.gitignore`).
REJECTED alternatives: schema/version bump on `file_facts` table (heavier, needs migration SQL for an ephemeral cache); documented wipe only (works but forces full rescan on large repos and leaves a crash window if a user keeps the old db).

### T3.2 `blast_radius_leaks` JSON key (`scope_pack.py:88`, schema `topo.scope-pack/1`) — CONTRACT

Sites: producer `scope_pack.py:68` (`leaks = blast_radius_one_hop…`), `:88` (`'blast_radius_leaks': leaks[:30]`); impl `dag.py:56-67` (`blast_radius_one_hop`, `leaked` set — Tier 1 renames to `neighbors`); schema strings `:19,34,72` (`topo.scope-pack/1` — key lives under this schema); consumer check: `scripts/workflowlib/topology.py` has NO `blast_radius` reference (verified — `run/:128-146` is key-agnostic passthrough, `report/:149-155` persists verbatim) → no in-repo parser breaks; docs: shipped `docs/`, `references/cellular.md:23` (says `read_only_context`, not the key), `assets/` (no key) — NO shipped-doc key citation; key IS cited in design docs `.agents/artifacts/cell-architecture.md:1681,4119` + `foundation-source.md:4119,4243` (example payloads, not contracts) and `references/cellular.md` implies the concept.
Options (user signs one): (A) KEEP key `blast_radius_leaks`, rename locals only (`leaked→neighbors`, `leaks→neighbors` at `scope_pack.py:68`) — RECOMMENDED (minimal; key is already illustrative (`blast_radius` domain term in `SYS_REQUIRED` `validate_topology.py:31`), renaming buys little and forces every example/doc/consumer sync); (B) RENAME key → `neighbors_1hop` (or `adjacent_violations`) + sync `scope_pack.py:88`, all example payloads, `references/cellular.md:23` gloss, and bump `topo.scope-pack/1` → `/2` or document as breaking. Do NOT do (B) silently in a safe tier.

### T3.3 `ratchet.scope_pack_argv` (`:76`) vs `check` (`:83`) — are these emitted packet fields?

Sites: `ratchet.py:69-85` (packet dict: `:70 packet_id`, `:71 cell_id`, `:72-75` states/edges, `:76 'scope_pack_argv'`, `:77-84` `suggested_plan_item{id,capability,outcome,files,invariants,check,evidence}`), `:83 'check': ['repo-topo','migration','next',…]`; emitter `migration_next.py:29` (`packet` from `next_packet`), `:52-58` (`'packet': packet` under schema `topo.migration-next/1`), `:40,47` (`packet['current_state'/'cell_id'/'remaining_cut_edges']` read server-side — internal).
Verdict: YES, both are emitted JSON (`packet.scope_pack_argv` and `packet.suggested_plan_item.check` are read by agents/harnesses to run the next command) → SCHEMA → Tier 3 sign-off, NOT Tier 2. `suggested_plan_item` shape mirrors the assess-plan `ITEM_KEYS` (`steps.py:139`: `id,capability,outcome,files,invariants,check,evidence`) but is produced by `repo-topo`, not validated by `check_assess` — renaming `check` → `check_argv` would DIVERGE the two shapes (harness must map). Options: (A) KEEP both keys (RECOMMENDED — `check` matches plan-item vocabulary; `scope_pack_argv` is an explicit argv list, self-describing); (B) rename `check` → `check_argv` + `scope_pack_argv` → `scope_pack_command` with schema bump + `references/brownfield.md:12`/`cellular.md:24` + `migration_next` consumer sync. Tier accordingly: (A) = no Tier-3 edit (close with rationale); (B) = Tier-3 breaking change.

### T3.4 `mri` subcommand — do NOT rename (ADR 0006 contract); expand gloss only

Sites (subcommand = contract, keep): `cli.py:37` (`sub.add_parser('mri',…)`), `:78-80` (dispatch), `topology.py:108-109` (`mri_argv` → `['repo-topo','mri',…]`), `steps.py:32` (prompt`` `repo-topo mri --root .` ``), `tests/test_topology.py:76`, `tools/repo_topo/tests/test_repo_topo.py:54`, `docs/adr/0006-cellular-topology-and-external-context.md:16` (contract list `build-maps, scope-pack, mri, migration next`), `references/cellular.md:15,24`, `docs/deep-dive.html:351,420`.
Gloss targets (safe, Tier 3 doc-only): `commands/mri.py:1` (`"""repo-topo mri command handler."""`), `:7` (`def run_mri…`), `cli.py:37` (`help='Structural and git co-change MRI'`).
Expansion: NO expansion found in code, ADR 0006, or references (acronym never expanded — confirmed by grep `MRI|readiness|index|inspection` returning only the bare token in shipped files). Do NOT invent. Candidates as OPEN QUESTION OQ3: (a) Migration Readiness Index, (b) Module Relationship Index, (c) Map Readiness Inspection. RECOMMEND (a) as gloss candidate IF the owner confirms intent (output ranks migration clusters + ledger seed at `mri.py:44-52`), else keep bare `mri` with one-line description `Structural and git co-change cluster report (mri)` and no expansion. Doc edit (if approved): `mri.py:1,7` docstrings + `references/cellular.md` one-line gloss; subcommand, `run_mri` symbol, `topo.mri/1` schema, `mri_argv` — all UNCHANGED.

---

## OPEN QUESTIONS — surface, never decide silently

- **OQ1 — `SKIP` (`audit.py:23`) vs `SKIP_DIRS` (`validate_topology.py:16`) contents differ — POLICY, not a rename.** `audit.SKIP = {'.git','node_modules','.venv','venv','vendor','target','dist','build','__pycache__','.terraform'}` (`audit.py:23`, prune at `:74`) vs `validate_topology.SKIP_DIRS = {'.git','node_modules','.venv','venv','dist','build','__pycache__','.agents'}` (`validate_topology.py:16`, prune at `:48,295`) vs third variant `scanner.SKIP_DIRS = {…,'.agents','coverage'}` (`scanner.py:11`, prune at `:46`). Audit prunes `vendor/target/.terraform` but NOT `.agents`; validators prune `.agents` but NOT those. Which trees must each tool see? (e.g. should `audit` skip `.agents`? should `validate_topology` skip `vendor/target`?). Owner decides policy; Tier 2 does NAMES only.
- **OQ2 — `ENV_OK` duplicated + `ENV_OK[:3]` silently drops `.envrc` — refactor beyond naming.** `audit.py:31` and `validate.py:17` both `ENV_OK = ('.env.example','.env.sample','.env.template','.envrc')`; `validate.py:131` iterates `ENV_OK[:3]` (drops `.envrc`), while `audit.py:91` and `validate.py:228` use full `ENV_OK`. Consolidate (single source? `registry`? shared helper?) or document intentional divergence? Owner decides; no rename in any tier changes the slice.
- **OQ3 — `mri` expansion wording.** See T3.4 candidates. Owner supplies or rejects expansion; default is no expansion.
- **OQ4 — `blast_radius_leaks` key rename vs keep.** See T3.2 options (A) keep / (B) rename+bump. Owner signs.
- **OQ5 — registry `*_TOKENS` judgment (grep `docs/deep-dive.html` for citations).** Result: `docs/deep-dive.html` contains NO `BOUNDARY_WIRING`/`SECRET_WIRING` citations (verified via grep `docs/` — only pills for `validate_topology.py`/`repo-topo`/`check-budgets.mjs` at `:267,269,376,395,450-470`; `BOUNDARY`/`SECRET` symbols appear only in `registry.py:15,19` + `audit.py:21,226,233` + generated bundles). Judgment: `*_TOKENS` rename is doc-safe; the semantic claim (entries are substring tokens, not wiring) is grounded at `registry.py:14,18` comments + `audit.py:223-233` (`token in text`). Owner confirms token semantics, then Tier 1 proceeds.

---

## Criteria (checkable, observable outcomes — not a test recipe)

- Tier 1 done: `git grep -n '\bTOOL\b\|\bRECORD\b\|_verboten\|_test_path\|_covered\|_anchored\|def clip\|def envelope\|def emit\|launcher\|BOUNDARY_WIRING\|SECRET_WIRING' -- scripts tests` returns only historical/allowed hits (e.g. `DECISIONS`, `RECORD_ID`, `RECORD_PATH`); `ruff check .` clean; both unittest suites green; `audit.py`/`validate.py`/`validate_topology.py` JSON outputs unchanged except names.
- Tier 2 done: `git grep -n 'audit\.walk\|audit\.matches\|from ..graph.btree\|propose_clusters.*cells\|\\btid\\b' -- scripts tools tests` empty (modulo allowed `check_btree_topology` string, explicitly kept); module `cell_maps.py` imports resolve; `validate_topology --root .` exit/behaviour unchanged.
- Tier 3 done (per approved option): legacy cache row with `invs` key reads as `invariants` non-empty (probe), or documented wipe performed; `topo.scope-pack/1` / `topo.migration-next/1` / `topo.mri/1` payloads validate against their schemas with the approved key set; `repo-topo mri --help` still offers `mri` subcommand.
- OQs resolved by owner replies (policy/text), not by code; no `docs/adr/*` modified; `VERSION` bumped once per executed tier commit.

## Decisions (consequential choices; routine reversible detail omitted)

- **D1 Homonyms → qualified constants (`GATE_TOOL/TOPO_TOOL/RECORD_PATH/RECORD_ID`).** Basis: three modules, three values/namespaces; qualified names read correctly at `import` sites. Alternative: single shared `constants.py` — rejected (adds import edge, `test_imports.py` budget, cross-skill copy cost). Owner: user (approve names).
- **D2 `steps._text→is_nonempty` (not `is_text`).** Basis: returns `bool`; `is_text` would collide semantically with `guard/topology._text→str|None`. Those two KEEP `_text` (minimal diff; both are `str|None` cleaners with identical contract — a follow-up could unify to `_clean_text`, deferred).
- **D3 Predicates → `is_*`, qualified.** Basis: predicate-shaping convention; `guard.is_available` vs `topology.is_available` vs `scanner.is_test_path` always module-qualified. Alternative `is_test_file` — rejected (larger diff, no gain).
- **D4 `clip→truncate`, `envelope→new_envelope`, `emit→print_envelope`.** Basis: `clip` hides truncation+ellipsis; `envelope` is noun-as-verb; `emit` hides print+token-scrub side effect. Alternatives (`shorten/make_envelope`) rejected as less precise.
- **D5 Flow unifies on `stage`, `launcher→cmd_prefix`.** Basis: CLI contract is already `--stage` (`workflow.py:29`) + ADR 0001 stateless; `phase` appears only in internals. `cli.launcher` builder name kept (it answers "how to relaunch", not the prefix itself).
- **D6 Runners → `run_argv` family with gate qualifier + `cli` exception.** Basis: `topology.run/steps._run/guard._run_gate` all execute an argv list (same verb, different retry/parse); collapsing `_run`+`_run_gate` loses the gate retry semantic; `cli.run` takes an action thunk, not argv — misnaming it `run_argv` would be a new misnomer. Serious alternative (literal single `run_argv` everywhere) rejected for that reason. Owner: user (confirm exception).
- **D7 `*_WIRING→*_TOKENS`; `FULL_SHA` stays raw.** Basis: entries are substring tokens (`token in text`, `audit.py:226,233`); no doc citations. `FULL_SHA` has ONE `re.match` site (`ci_read.py:190`) — compiling saves nothing; raw keeps diff minimal.
- **D8–D11 Locals as tabled.** Basis: expand to the domain noun already used at the site (`questions_asked`, `capability`, `waiver_id`, `expires`, `rule_id`/`cell_id`, `match`/`metrics`, `member`, `neighbors`, `should_write`, `make_*`, `check`, `feature`, `envVar`, …). Alternative (shorter aliases) rejected — audit asked for explicitness.
- **D12 Tier 2 names-only (`walk_files`/`match_glob` canonical; SKIP sets untouched).** Basis: `walk_files`/`match_glob` state the semantics; implementations differ by POLICY (OQ1). Merging pruners would change audit/validate coverage silently — refused.
- **D13 Git helpers → private `_git`.** Basis: zero cross-module importers (grep); all four are internal wrappers. Alternative (public `git` for scripts) rejected — preserves the flagged homonym. Signatures unchanged (tuple vs str shapes stay).
- **D14 `btree→cell_maps`, keep check-display string.** Basis: not a B-tree (depth ≤2); module rename is safe (3 imports). Check name `'btree topology budgets hold'` is JSON output + test-asserted (`validate_topology.py:367`, tests `:66,91`) → contract, deferred.
- **D15 `cell_id` canonical; `gid` distinct.** Basis: `ratchet.packet['cell_id']` (`ratchet.py:71`) is the wire noun; `gid` is a legacy-bucket group, not a routed cell.
- **D16 Cluster verb kept, data noun unified; JSON key deferred.** Basis: `propose_clusters` (verb) vs `proposed_clusters` (data) are different roles; renaming the `topo.mri/1` key is schema-breaking → Tier 3.
- **D17 Cache: tolerant `from_dict` (recommend).** Basis in T3.1. Owner: user (confirm vs wipe/bump).
- **D18 Blast key: KEEP (recommend).** Basis in T3.2. Owner: user.
- **D19 Ratchet fields ARE schema (Tier 3).** Basis: emitted under `topo.migration-next/1` (`migration_next.py:52-58`). Recommend KEEP. Owner: user.
- **D20 `mri` subcommand kept; gloss only with owner wording.** Basis: ADR 0006 contract. Owner: user (supply expansion or accept bare gloss).

## Assumptions

- `git grep` result sets above are complete for shipped code (`scripts/`, `tools/repo_topo/`, `tests/`, `assets/`, `docs/`, `references/`, `README.md`, `SKILL.md`); `.agents/artifacts/**` example payloads mentioning old names do not require sync unless the Tier-3 schema options elect (B).
- No external importer relies on the renamed private symbols (verified for `git`, `walk`, `matches`, `TOOL/RECORD`; execute phase must re-run `git grep` for each old name before committing).
- `.agents/artifacts/topo/index.db` is ephemeral/git-ignored; a tolerant reader is sufficient (no durability guarantee needed).
- `VERSION` bump + rollback conventions hold: one commit per tier (Tier 3 optionally per-item), each bumping `VERSION` +0.0.1 at execute time.
- No project script/test was run during planning (per READ-ONLY constraint); all verification commands are listed for the execute phase.

```json
{
  "requirements": [
    {"id": "R1", "statement": "Draft the rename/fix plan grouped into the approval tiers (Tier 1 safe module-internal, Tier 2 multi-file in-repo unifications, Tier 3 contract/cache-sensitive), for SEPARATE user approval before any code edit.", "observableTest": "Plan contains Tier 1 / Tier 2 / Tier 3 sections each with change table, execution order, verification commands, and rollback note; no code file modified."},
    {"id": "R2", "statement": "For EVERY rename, grep the whole repo (scripts/, tools/repo_topo/, tests/, assets/, docs/, references/, README.md, SKILL.md) and list EVERY occurrence site as file:line; a rename missing its complete site list is an incomplete entry.", "observableTest": "Each table entry lists definition plus all use sites as file:line; spot-check via git grep returns no unlisted shipped-code hit."},
    {"id": "R3", "statement": "For each tier give: change table (old -> new + all sites), execution order, verification commands for the execute phase (read README.md/guard wiring for the canonical checks — ruff, the test runner, validate scripts; LIST them, do not run them), and rollback note (one commit per tier).", "observableTest": "Each tier section contains a change table, an ordered step list, a fenced verification command block that was not executed during planning, and a one-commit rollback line."},
    {"id": "R4", "statement": "Anything that is a schema/contract change or policy decision must be flagged, never buried in a safe tier.", "observableTest": "Schema/contract/policy items carry CONTRACT/POLICY flags and sit in Tier 3 or OPEN QUESTIONS, not in Tier 1/2 tables."},
    {"id": "R5", "statement": "Remain READ-ONLY: read/grep only; do NOT edit code; do NOT run any project script or test; the only write is the plan document.", "observableTest": "Working tree has no code modifications; only the plan document is added via submit."},
    {"id": "R6", "statement": "Respect constraints: Python 3.9+ stdlib-only; ruff.toml selects E4/E7/E9/F only; kebab-case CLI subcommands and JSON schema shapes are contracts; docs/adr/*.md are immutable records; VERSION 0.3.0 (+0.0.1 per commit at execute time).", "observableTest": "Plan cites the constraint sources, proposes no stdlib/clause/ADR/subcommand/schema violations, and schedules VERSION bumps per tier commit."},
    {"id": "R7", "statement": "Surface OPEN QUESTIONS OQ1-OQ5, never decide silently (SKIP vs SKIP_DIRS policy, ENV_OK duplication and ENV_OK[:3] drop, mri expansion wording, blast_radius_leaks key rename vs keep, registry *_TOKENS judgment with docs/deep-dive.html citations).", "observableTest": "OPEN QUESTIONS section lists OQ1-OQ5 with evidence and leaves each decision to the owner."}
  ],
  "slices": {
    "sharedContracts": ["scripts/workflowlib/registry.py", "tools/repo_topo/repo_topo/extractors/ir.py"],
    "slices": [
      {"name": "workflowlib", "writePaths": ["scripts/workflowlib/guard.py", "scripts/workflowlib/topology.py", "scripts/workflowlib/steps.py", "scripts/workflowlib/flow.py", "scripts/workflowlib/cli.py", "tests/test_guard.py", "tests/test_workflow.py", "tests/test_topology.py"], "task": "Tier 1 items 1-6 (constants, predicates, flow/cli, registry tokens) plus Tier 2 git-direction renames touching workflowlib; update paired tests."},
      {"name": "core-scripts", "writePaths": ["scripts/audit.py", "scripts/ci_read.py", "scripts/validate.py", "scripts/validate_topology.py", "assets/topology/check-budgets.mjs", "tests/test_audit.py", "tests/test_ci_read.py", "tests/test_validate.py", "tests/test_validate_topology.py"], "task": "Tier 1 items 4/7/8/10/11 (envelope helpers, FULL_SHA decision, cryptic locals, test factories, JS locals) plus Tier 2 walk/match unification; update paired tests."},
      {"name": "repo-topo", "writePaths": ["tools/repo_topo/repo_topo/cli.py", "tools/repo_topo/repo_topo/extractors/scanner.py", "tools/repo_topo/repo_topo/extractors/ir.py", "tools/repo_topo/repo_topo/graph/btree.py", "tools/repo_topo/repo_topo/graph/cluster.py", "tools/repo_topo/repo_topo/graph/dag.py", "tools/repo_topo/repo_topo/graph/ratchet.py", "tools/repo_topo/repo_topo/commands/scope_pack.py", "tools/repo_topo/repo_topo/commands/build_maps.py", "tools/repo_topo/repo_topo/commands/mri.py", "tools/repo_topo/repo_topo/commands/migration_next.py", "tools/repo_topo/repo_topo/store/sqlite_cache.py", "tools/repo_topo/tests/test_repo_topo.py"], "task": "Tier 1 item 9 plus Tier 2 btree/cell-id/cluster renames plus Tier 3 invs-cache migration, blast-key, ratchet-packet, and mri-gloss decisions with paired tests."}
    ]
  }
}
```

