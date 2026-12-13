<picture><img src="docs/assets/readme/hero.svg" alt="agent-skills: minimal skills for coding agents" width="100%"></picture>

Four installable skills for Claude Code, Pi, and similar agents: `foundation` checks repo guardrails, `remember` searches past sessions and Git, `readme` writes and verifies READMEs, and `semantic-instructions` keeps agent prose minimal.

Each `SKILL.md` stays short and free of workflow rails. Deterministic Python scripts verify objective facts, while pure judgment stays in plain sentences.

<p align="center">

[The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Each skill lives in its own folder with its own `SKILL.md`, README, and (where deterministic checks apply) scripts and tests.

<picture><img src="docs/assets/readme/skills.svg" alt="An agent harness loads four skills; each produces checks, evidence, a README, or tighter instructions" width="100%"></picture>

### 1. foundation (Guardrails)

Source: `foundation` | Touches: `discover.py`, `generate.py`, `self_test.py`, `blocks/*.py`

**What it does.** Profiles a repo and generates one standalone, self-tested `scripts/guardrails.py` tailored to its languages, task runner, and mode (`greenfield` or `brownfield`).

**Why it matters.** Coding agents make fast local edits and easily tangle a codebase. Hard file-size limits, boundary rules, and real CI checks keep projects maintainable.

**How it works.**

- Runs a read-only profile first (`discover.py`) without executing any code in your repo.
- Composes only the applicable checks (`loc_budget`, `ci_parity`, `secrets_hygiene`, `ci_feedback`, optional `maps_cellular`) into one `scripts/guardrails.py`.
- Verifies the generated script with synthetic negative tests (`self_test.py`) before committing.
- Commented-out YAML, `if: false` steps, zero-file scans, and skipped CI runs always fail.

### 2. remember (Agent memory)

Source: `remember` | Touches: `investigate`, `inspect`, `trace`, `show`, `query`

**What it does.** Searches your current code, Git history, and past agent chat logs to recover why code is written the way it is.

**Why it matters.** The reason behind a tricky fix or rule often lives in an old chat or commit. Without it, a fresh agent deletes the workaround or repeats the mistake.

**How it works.**

- Reads local session logs from Claude Code, Pi, Codex, and similar harnesses alongside Git and source files.
- Builds a queryable SQLite view on demand instead of keeping a stale memory file.
- Returns evidence leads with exact commit SHAs and session refs to check against current code.
- Writes nothing into your repo; local caches stay in `~/.cache/remember`.

### 3. readme (README verifier)

Source: `readme` | Touches: `readmeflow.py`, `svglint.py`, `brief.json`, `body.md`

**What it does.** Turns a temporary JSON brief into a project `README.md`: copyable markdown for words, animated linted SVG for banners and diagrams.

**Why it matters.** Deterministic rendering and linting catch stale renders, broken links, unsafe SVGs, and unverified commands without forcing the model onto workflow rails.

**How it works.**

- Three stateless commands: `init` writes a brief skeleton, `render` builds SVGs and `body.md`, `verify` lints everything.
- Diagram recipes (`graph`, `loop`, `layers`, `compare`, `bars`) or agent-drawn SVGs, all checked by `svglint`.
- Commands appear verbatim in the README, and any unrun command gets an untested warning.
- Temporary run files live in the OS temp dir and are deleted when `verify` passes.

### 4. semantic-instructions (Prompt craft)

Source: `semantic-instructions` | Touches: `SKILL.md`, `AGENTS.md`, `prompts`, `evals`

**What it does.** Guides an agent to write, edit, review, and simplify agent instructions down to the shortest sufficient set.

**Why it matters.** Overly verbose prompts dilute attention, override frontier reasoning with workflow rails, and teach the model bloated prose habits.

**How it works.**

- Lives in one 8-line `SKILL.md` with no helper scripts or state machine.
- Keeps only non-inferable context, constraints, formats, and safety boundaries.
- Drops rules with no behavioral effect and tests literal compliance against intent.
- Uses plain sentences so the agent does not mirror verbose AI prose tells.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

When to reach for each skill, and how minimal skills differ from verbose prompt rails.

### When to use each skill

| Skill | Reach for it when | Skip it when |
|---|---|---|
| `foundation` | Setting up or auditing guardrails in a Python, JS/TS, Go, or Rust repo | Tiny scratch scripts or generated-only repos |
| `remember` | Resuming work, switching agents, chasing recurring bugs, or touching unfamiliar code | Small edits where reading the current file already tells the full story |
| `readme` | Writing or rewriting a project README with runnable commands | Quick typo fixes or one-paragraph edits |
| `semantic-instructions` | Creating, editing, reviewing, or simplifying `SKILL.md`, `AGENTS.md`, or prompts | Writing regular application code or end-user documentation |

### Minimal skills vs. verbose prompt rails

| Aspect | Verbose prompt rails | These skills |
|---|---|---|
| Reasoning | Step-by-step prose tells the model how to think on every turn | Short `SKILL.md` supplies missing context; the model decides how to work |
| Verification | Agent guesses or quietly skips checks | Python scripts verify objective facts (`na`, `partial`, `untested`) |
| State | Hand-maintained notes or memory files that drift | Rebuilt on demand from code, Git, logs, or a temp brief |
| Context cost | Large prompt loaded on every matching turn; dilutes attention | Brief plain sentences; scripts and references load only when needed |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

What all four skills share under the hood.

- **Short prompts, real scripts** (`minimal`): Each `SKILL.md` fills only missing context. Objective checks, parsing, and rendering live in tested Python scripts; pure judgment stays in plain prose.
- **Derived from source, never stale** (`fresh`): Guardrail results, history views, and README visuals are rebuilt from current files, Git, or logs on demand instead of hand-edited.
- **Read-only until you say yes** (`approval`): Audits and history lookups never modify your repo. Writes happen only on explicit invocation or after you approve the plan.
- **Honest about unknowns** (`honest`): Unrun commands get an untested warning, partial scans say `partial`, and skipped rules are recorded as `na` instead of faking green.

> [!NOTE]
> **The core idea:** let the model judge and propose, and let deterministic scripts verify the facts.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.11+

Clone once, then symlink each skill where your coding agent discovers skills.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
for s in foundation remember readme semantic-instructions; do
  ln -s "$PWD/$s" ~/.agents/skills/$s
  ln -s "$PWD/$s" ~/.claude/skills/$s
done
```

### 2. First run

Audit this repo with `foundation` from the clone root. In an agent, call `/foundation`, `/readme`, or let it use `remember` and `semantic-instructions`.

```bash
python3 scripts/guardrails.py --root . --skip-runner --skip-ci
```

```text
Guardrails (/path/to/agent-skills) [brownfield]
----------------------------------------------------------------
[PASS] loc-budget
       - Scanned 119 non-test source file(s); max 399/400 LoC.
[PASS] ci-parity
       - Verified 3 active CI command(s) across 1 workflow(s).
[PASS] secrets-hygiene
       - Active .env ignore rule, clean git index, and active secret scanner verified.
[SKIP] runner-check
       - Skipped via --skip-runner.
[SKIP] ci-feedback
       - Skipped via --skip-ci.
----------------------------------------------------------------
PASS
```

### 3. Uninstall

Removes the skill symlinks and `remember`'s local cache. Repos you inspected are untouched.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
rm ~/.agents/skills/{foundation,remember,readme,semantic-instructions} ~/.claude/skills/{foundation,remember,readme,semantic-instructions}
rm -rf ~/.cache/remember
```

<sub>Derived from `foundation/SKILL.md`, `remember/SKILL.md`, `readme/SKILL.md`, `semantic-instructions/SKILL.md`, each skill's README, `mise.toml`, and `readme/scripts/`.</sub>
