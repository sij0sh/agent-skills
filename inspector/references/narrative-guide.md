# Narrative guide: writing map and receipt prose

Two prose surfaces share one voice: `docs/report-data/map.json` (what the
system is) and receipt `narrative` objects in `docs/report-data/ledger.jsonl`
(what a commit changed). Scripts own all measurements, flags, and badges; you
write only short simple terms synthesis inside schema caps.

## Map grouping: job-shaped capabilities

- Group `facts.files[].path` by job and failure behaviour (files that start
  together and fail together), named for a human job ("Fresh Workspace
  Builder"), never a folder, layer, or technology.
- Assign `layer` by role, not directory:
  - `entry` - receives triggers, commands, or events and starts work.
  - `core` - the main jobs the software exists to do.
  - `integration` - optional bridges to external tools or services (note
    optionality in `if_it_fails` when true).
  - `foundation` - genuinely shared rules or utilities everything relies on
    (not a junk drawer).
- Small repos: fewer capabilities are fine. Never split one job just to hit a
  count, or merge two jobs just to shrink.

## The 4-question card

One or two short simple terms sentences each, inside schema caps:

- `job` - what it does for the user or system.
- `trigger` - what event starts it.
- `handoff` - what it produces or passes on, and to whom.
- `if_it_fails` - user-visible consequence, what keeps working, failure mode.

## Simple terms rules (map and receipt prose)

- No file names, extensions, symbol names, backticks, or code spans in map
  `summary`, card fields, `takeaways`, or receipt `headline`, `summary`,
  `what_changed`, `strengths`, `watchouts[].plain`.
- No measured numbers (line counts, percentages, edit counts, dates) in prose.
  Scripts print metrics and badges; prefer words ("a size limit") over figures.
  `pushback` prompts may name a concrete amount if the instruction needs it;
  still keep them plain.
- ASCII only; no em/en dashes, curly quotes, symbols, or emojis. Write plain
  hyphens or commas.
- Max about 20 words per sentence. One idea per field; do not chain clauses with
  semicolons or colons.
- Lead with effect, not mechanism ("builds a smaller replacement session and
  switches only if it saves space"). Put unavoidable technical terms in the
  map's `glossary`.
- `name`: Title Case, accomplishment-shaped ("Emergency Space Saver").
- Flow `label`: short verb phrase in arrow direction ("requests fresh notes").

## Receipt narratives (Build Log)

A receipt answers: what did this change build, what trade-offs did it lock in,
and what should the owner push back on?

- `headline` (<= 90 chars): one accomplishment-shaped sentence or phrase.
- `summary` (<= 260 chars): 1-2 sentences naming the capability effect and any
  main risk; do not repeat the commit subject verbatim or mention file paths.
- `capabilities`: 1-8 existing map capability ids actually touched by the change.
- `what_changed` (1-5 items, 8-160 chars): effect-shaped outcomes mapped to
  capability names, not a file-by-file diff ("Wired Session Watchdog directly
  into Fresh Workspace Builder internals").
- `strengths` (0-3 items, 8-180 chars): wins grounded in the diff or verified
  code; skip filler praise. Never invent a benefit the code does not support.
- `watchouts`: one entry for **every** flag in `metrics.flags`, matching the
  exact flag ID, with:
  - `plain` (15-220 chars): what is tangled, untested, risky, or reversed, and
    the concrete consequence for the owner. Translate the deterministic witness;
    do not restate raw numbers or file names.
  - `pushback` (15-220 chars): one imperative instruction the owner can paste
    back to their coding agent to fix or de-risk it (decouple, add a test,
    restore assertions, remove the dependency, rename to match reality).
  - `severity`: `high` for `COUPLING_JUMP` / `TEST_WEAKENED`, `med` for
    `UNVERIFIED_CHANGE` / `BLOAT_CEILING` / `NEW_DEPENDENCY` /
    `DESIGN_REVERSAL`, `low` for `SESSION_THRASH`; extra `ADVISORY` entries are
    allowed for useful non-flag advice when no flag fired.

### Flag-to-simple terms translation

| Flag | What it means | Watch-out + push-back pattern |
| --- | --- | --- |
| `COUPLING_JUMP` | New cross-capability edge or sharp blast-radius jump | Name the two capabilities that are now tangled, what breaks if one changes, and ask for a narrow interface or decoupling. |
| `UNVERIFIED_CHANGE` | Product change landed without observed passing tests | Name the untested capability and ask for a specific failing case plus a passing test that proves it. |
| `TEST_WEAKENED` | Tests edited, shrunk, or removed after a failure | High severity: name what assertion coverage was lost and ask to restore assertions and fix the cause. |
| `BLOAT_CEILING` | Touched file crosses 500 lines or grows fast | Warn that the file is getting hard to change safely and ask to split out one cohesive piece with tests. |
| `NEW_DEPENDENCY` | New external package added | Name the lock-in/upkeep trade-off and ask whether a small local helper would do the same job. |
| `SESSION_THRASH` | Repeated failed fixes or corrections in the session | Flag the brittle area and ask for a focused test or smaller reproducible step before further edits. |
| `DESIGN_REVERSAL` | Commit reverses an earlier choice or drifts tests | Explain what direction shifted and ask to reconcile the old decision or update the governing docs/tests. |

### Anti-sycophancy rules

- Scripts raise flags; you must not drop, downgrade, or reword away a fired
  flag. Explain it honestly in simple terms and give an actionable push-back.
- Strengths must describe actual user-facing or maintenance effects visible in
  the diff or packet context, never generic praise ("clean code", "flexible
  architecture") or unsupported claims.
- If coverage is `remember_partial` or `fallback_regex`, say less about session
  outcomes; do not claim a test run or human prompt happened unless the packet
  recorded it.
- Trivial commits (kind `chore`, no flags, tiny delta) collapse to one-line
  maintenance entries in the Build Log; keep their headline short and concrete.

## Examples

Shape examples only (not literal repo content):

- `references/example-pi-graft-narrative.json` - map object.
- `references/example-receipt-draft.json` - receipt draft object.


## File blurbs (`docs/report-data/files.json`)

Every product and reference file gets one compact hash-gated entry:

- `role` (3-48 chars): short simple terms tag shown in the appendix row.
- `blurb` (15-220 chars): what the file does in one sentence.
- `whyItExists` (15-180 chars): why the system keeps it separate.
- `pieces` (up to five for scripts, four for reference files): the main
  behaviors or sections, with a plain `label` plus `does` and `why`.
- `symbol` is optional metadata for scripts and must exactly match a name in
  `facts.files[].symbols`; non-script pieces must set it to `null`.
- Optional `ifChangedCarelessly` (max 180 chars) is the amber watch-out shown in
  the expanded drawer.

The same simple terms firewall applies: ASCII only, no backticks, no file
extensions, and no measured digits in prose. Literal code names belong only in
`symbol`. Tiny re-export files may use `pieces: []`; do not pad trivial files.
Refresh only paths listed in `commit-packet.json.staleBlurbs` after a commit.
