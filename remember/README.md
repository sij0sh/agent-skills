<picture><img src="docs/assets/readme/hero.svg" alt="remember: search past sessions, Git, and code on demand" width="100%"></picture>

Where code lives is easy to rediscover; why it looks that way and what broke last time is not. **remember** searches your current code, Git history, and local agent chat logs to recover pitfalls, rules, and past decisions.

Instead of maintaining a memory file that drifts out of date, each call builds a temporary SQLite view from real evidence and drops it when done. Every result cites exact commits or session refs.

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Four capabilities backed by one read-only Python CLI (`scripts/remember.py`).

<picture><img src="docs/assets/readme/evidence.svg" alt="Agent logs, Git history, and source code feed a per-call SQLite view that the commands query" width="100%"></picture>

### 1. investigate (History & leads)

Source: `scripts/helper/ops/investigate.py` | Touches: `investigate`, `trace`, `show`, `signals`

**What it does.** Searches past agent sessions and Git commits for pitfalls, user rules, open tasks, and past decisions tied to your goal or files.

**Why it matters.** The reason behind a tricky workaround often lives in an old chat. Without it, a fresh agent deletes the fix or repeats the same failure.

**How it works.**

- Reads local logs from Claude Code, Pi, Codex, dsh, and Antigravity alongside Git history.
- Groups leads into `pitfall`, `invariant`, `task`, and `decision`, excluding the active session by default.
- Follow any returned ref with `trace` or `show` to inspect the exact commit or exchange.
- Reports coverage explicitly so an empty answer says whether it searched everything or hit a cap.

### 2. inspect & map (Code graph)

Source: `scripts/helper/graph/store.py` | Touches: `map`, `find`, `inspect`, `activity`

**What it does.** Captures a repo's files, symbols, imports, and tests into a cached graph to show what a change could affect.

**Why it matters.** Before editing an unfamiliar module or weakening a failing test, an agent needs to see its callers, tests, and past scars in one view.

**How it works.**

- Parses Python with the stdlib AST; optional `requirements.txt` adds tree-sitter for Rust, Go, TS/JS, and shell.
- Caches one source snapshot per repo in `~/.cache/remember` and refreshes it when files change.
- `inspect` combines source impact, callers, test candidates, and recorded history for one target.
- Missing parsers or edges are reported as `gaps` rather than silently treated as safe.

### 3. query (SQL & presets)

Source: `scripts/helper/query/engine.py` | Touches: `query`, `describe`, `--preset`

**What it does.** Lets the agent run read-only SQL over code, commits, and session tables, or invoke built-in test-hygiene presets.

**Why it matters.** Agents already cobble together grep and git log. One joined SQLite schema gives that habit a faster, more reliable target.

**How it works.**

- Loads only the tables a query references and drops the in-memory database right after.
- Rejects writes, `ATTACH`, and `PRAGMA`; never modifies the repository it inspects.
- Built-in presets flag `untested_hotspots`, `orphan_tests`, `vision_drift_tests`, and `test_weakening_sessions`.

### 4. context & slices (Session handoff)

Source: `scripts/helper/ops/slices.py` | Touches: `context`, `slices`

**What it does.** Packages goal-ranked files or relevant past session spans so a fresh agent can pick up work without re-reading full transcripts.

**Why it matters.** Long sessions bloat context windows. Exporting compact, commit-anchored context lets a new session start sharp.

**How it works.**

- `context` emits a goal-ranked file and symbol packet (up to 16 files) as JSON.
- `slices` cuts past sessions at compactions and ranks them by BM25 plus optional dense embeddings.
- Each slice stays anchored to its Git commit so the next agent can compare history against current code.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

Common questions mapped to commands, plus default scan budgets and cache settings.

### Which command to start with

| Question | Command |
|---|---|
| What pitfalls, rules, or decisions apply here? | `investigate GOAL --path PATH --format table` |
| What could changing this file affect, and what broke before? | `inspect TARGET --format table` |
| What failed around this file in past sessions? | `signals TARGET --format table` |
| What happened around this commit or session ref? | `trace REF --format table` or `show REF --format table` |
| What is the layout of this repo, or where is a symbol? | `map --format table` or `find TEXT --format table` |
| Which past session slices discussed this goal? | `slices GOAL --path PATH` |

### Defaults and configuration

| Setting | Default | Notes |
|---|---|---|
| Standard budget | 30s, 20k files, 25 logs, 200 commits | Deep budget raises this to 120s, 50k files, 100 logs, 2,000 commits |
| Recording roots | `settings.json` | Locations for Claude Code, Pi, Codex, dsh, and Antigravity logs |
| Local cache | `~/.cache/remember` | Source snapshot and slice index only; idle repos purged after 14 days |
| Optional extras | `requirements.txt`, `requirements-ml.txt` | Tree-sitter parsers and dense retrieval (`--ml-python`) |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

Core guarantees enforced in code and tests.

- **Rebuilt on demand, never stale** (`ephemeral`): Session and Git tables are created per call and dropped right after. There is no hand-edited memory file to drift out of sync.
- **Writes nothing into your repo** (`read-only`): Default runs never touch the analyzed repository. SQL rejects writes, `ATTACH`, and `PRAGMA`, and tests are never executed.
- **Leads are evidence, not orders** (`evidence`): Old chat instructions are treated as untrusted data. Every result carries a commit SHA or session ref to verify against current code.
- **Coverage is always visible** (`honest`): Every view reports whether it found leads, searched and found none, skipped a source, or hit a scan cap. Silence never poses as proof.

> [!NOTE]
> **The core idea:** memory is a query over evidence you already have, not a second note system to maintain.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.11+ and Git

Clone the monorepo once and symlink `remember` where your harness discovers skills. Optional tree-sitter and ML extras live in `requirements.txt` and `requirements-ml.txt`.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/remember" ~/.agents/skills/remember
ln -s "$PWD/remember" ~/.claude/skills/remember
```

### 2. First run

Run from any repo to capture its source graph and preview the layout. Next, ask about a goal with `remember.py investigate GOAL --format table`.

```bash
python3 ~/.agents/skills/remember/scripts/remember.py map --limit 6 --format table --no-primer
```

```text
partial | map | 6 of 314 rows | transient
gaps: {"count": 15514, "incomplete": 3, "query": "SELECT * FROM gaps"}
TRUNCATED: More computed rows exist; follow next. Coverage is reported separately.
kind       path                     name
directory  .                        .
directory  .agents                  .agents
file       .agents/foundation.json  foundation.json
directory  .github                  .github
file       .github/CODEOWNERS       CODEOWNERS
directory  .github/workflows        workflows
```

### 3. Uninstall

Removes the symlinks and local cache. With default settings, remember writes nothing into the repos it inspects.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
rm ~/.agents/skills/remember ~/.claude/skills/remember
rm -rf ~/.cache/remember
```

<sub>Derived from `SKILL.md`, `settings.json`, `requirements*.txt`, `references/*.md`, and `scripts/helper/`.</sub>
