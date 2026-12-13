<picture><img src="docs/assets/readme/hero.svg" alt="foundation: guardrails for agent-built codebases" width="100%"></picture>

Coding agents edit fast. They can bloat files, skip real checks, or commit secrets. **foundation** profiles your repo read-only. It then generates one guardrails script for that repo.

You approve the plan before anything is written. The generated script uses only the Python standard library. It refuses to pass without real file or CI evidence.

<picture><img src="docs/assets/readme/before-after.svg" alt="Without foundation an agent can claim done early; with it one script checks size, wiring, secrets, and pushed CI" width="100%"></picture>

<p align="center">

[How it works](#how-it-works) - [Key terms](#key-terms) - [The parts](#the-parts) - [What you get](#what-you-get) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## How it works

Five steps run in order. Discovery and confirmation write nothing. Generation starts only after you approve the plan.

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: discover -&gt; confirm -&gt; generate -&gt; self-test -&gt; verify" width="100%"></picture>

1. **discover** - Run `discover.py --root . --json`. It reads languages, runner, CI, linters, and oversized files. It runs none of your code.
2. **confirm** - Review the `foundation.plan/1` JSON plan. Check greenfield or brownfield mode. Check the LoC ratchet and cellular maps.
3. **generate** - Run `generate.py` for `scripts/guardrails.py`. Only blocks that fit the plan are included. Re-running overwrites hand edits.
4. **self-test** - Run `self_test.py --script scripts/guardrails.py`. It feeds bad input in temp repos. Covered checks must fail there.
5. **verify** - Wire the script into `AGENTS.md`, CI, and your runner. Run it before commit, after push, and at session end.

> [!TIP]
> A guardrail passes only on active evidence. Comments, placeholders, zero files, and skipped required CI never count.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Key terms

- **Guardrails script**: `scripts/guardrails.py` in your repo. It is the only file foundation adds there by default. It uses Python standard library only.
- **CI**: Continuous integration. A server runs your checks on every push. Workflows live in `.github/workflows/` or `.gitlab-ci.yml`.
- **Task runner**: One command that runs lint and tests. Examples are `mise`, `make`, and `just`. The usual name is `check`.
- **Greenfield / brownfield**: Greenfield means new or tiny: 3 or fewer source files. Brownfield means existing code with history worth keeping.
- **LoC budget and ratchet**: LoC counts code lines, excluding blanks and comments. Default limit is 400 per file. A ratchet caps old oversized files at today's size.
- **Cellular maps**: Optional layout for large modular apps. Code is grouped into cells, each with one public barrel file. Maps index cells for agents.
- **Secret scanner**: A tool such as `gitleaks` that hunts leaked keys. `.env` files hold keys. They belong in `.gitignore`, never in git.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Three builder scripts create one target script. The blocks inside it do the checking. Starter templates are optional, for new repos only.

### 1. discover.py (Read-only profiler)

Source: `scripts/discover.py` | Touches: `--root`, `--mode`, `--max-loc`, `--maps`, `--json`

**What it does.** Reads your repo and prints a `foundation.plan/1` JSON plan. It writes nothing and executes none of your code.

**Why it matters.** Real files make a trustworthy plan. You see languages, runner, and risks before you approve any write.

**How it works.**

- Detects Python, TypeScript, JavaScript, Go, and Rust files. Test files are excluded from counts.
- Finds the runner: `mise`, `make`, `just`, package managers, `cargo`, or `go`.
- Reads CI workflows, detected linters, and import-boundary configs.
- Oversized brownfield files enter `baseline_ratchet` at their current size.

### 2. generate.py + blocks/ (One-file composer)

Source: `scripts/generate.py` | Touches: `--plan`, `--root`, `--output`

**What it does.** Merges the plan `CONFIG` with fitting blocks into one standalone `scripts/guardrails.py`.

**Why it matters.** Your repo gets one standard-library file. It does not need the skill scripts to keep running.

**How it works.**

- Always includes `core`, `loc_budget`, `ci_parity`, `secrets_hygiene`, and `ci_feedback`.
- Adds `maps_cellular` only when the plan enables cellular maps.
- `--plan FILE` uses an approved plan. `--plan -` reads stdin. No `--output` prints to stdout.
- The output is executable. Re-running foundation overwrites hand edits to it.

### 3. self_test.py (Negative tests)

Source: `scripts/self_test.py` | Touches: `--script`

**What it does.** Feeds deliberate failures to the generated script in temp repos. Running it is required before you commit the script.

**Why it matters.** A check that passes bad input is false confidence. These tests prove covered checks can fail.

**How it works.**

- A file over the LoC limit in the main language must fail `loc-budget`.
- A repo with zero source files must fail, unless greenfield allows empty.
- Commented CI, `if: false` steps, and commented `.env` ignore rules must fail.
- Mocked `skipped` and `neutral` GitHub conclusions must fail `ci-feedback`.

### 4. Generated checks (blocks/) (Stages in your repo)

Source: `blocks/core.py` | Touches: `--skip-runner`, `--skip-ci`, `--json`, `--write-maps (cellular)`

**What it does.** Blocks become the stages agents run. They check file size, CI wiring, secrets, local tests, and pushed CI.

**Why it matters.** Local tests passing is not enough. Agents also need proof that real CI ran the same checks.

**How it works.**

- `core` parses workflows and runners. `loc_budget` counts effective lines, skipping tests and vendored folders.
- `ci_parity` requires active commands. `secrets_hygiene` requires an active secret scanner.
- `ci_feedback` waits for GitHub runs on the pushed commit. It prints failed jobs and log tails.
- `maps_cellular` is optional. It checks barrels, file names, budgets, and map freshness.

### 5. assets/ (Starter templates)

Source: `assets` | Touches: `mise.toml`, `ci.yml`, `AGENTS.cellular.md`

**What it does.** Optional copy-ready configs for new repos. They cover the runner, CI, linters, and import boundaries.

**Why it matters.** Standard open-source tools outlive this skill. Your repo keeps working cleanly without foundation installed.

**How it works.**

- Python: `ruff.toml` lints. `tach.toml` enforces one-way module boundaries.
- JavaScript/TypeScript: `biome.json` formats and lints. `dependency-cruiser.cjs` enforces import rules.
- `mise.toml` pins tool versions and defines `check`. `ci.yml` runs it on GitHub Actions.
- `AGENTS.cellular.md` shows cellular agents where to run guardrails and maps.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## What you get

Foundation generates one file in your repo. Wiring it into CI and the runner is your next step.

| File or wiring | What it is |
|---|---|
| `scripts/guardrails.py` | Standalone standard-library checker generated from your approved plan. |
| `AGENTS.md` line (you wire it) | Tells agents to run guardrails before commit, after push, and at session end. |
| Runner and CI wiring (you wire it) | Calls guardrails with `--skip-runner --skip-ci` inside `check` or CI. |
| `assets/` templates (optional) | New-repo configs you copy and adapt. Brownfield repos usually skip them. |
| Cellular maps (optional) | Generated `root.map.json` and `cell.map.json` index files. Refresh with `--write-maps`, then commit. |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

Defaults and flags below come from `discover.py`, `generate.py`, and the generated script.

### Generated stages

| Stage | Passes when |
|---|---|
| `loc-budget` | At least one non-test file is scanned. Files stay at or under 400 LoC. Ratcheted files never grow. |
| `maps-cellular` (optional) | Enabled plans only. Barrels and file names pass. Maps match code. Cell caps warn only, by default. |
| `ci-parity` | Active CI commands exist. The runner `check` runs in CI. Detected linters and boundary tools run in CI or runner tasks. |
| `secrets-hygiene` | `.gitignore` actively ignores `.env`. No secrets are tracked. An active secret scanner runs. |
| `runner-check` | The plan `check_cmd` exits 0. `--skip-runner` skips. No command is `na`. A missing binary fails. |
| `ci-feedback` | A required GitHub workflow succeeds on the clean pushed commit. Failures print jobs, steps, and logs. Private repos need `gh` auth. |

For `mise` runners, `ci-parity` also needs pinned tools (no `latest`), `lockfile = true`, and `mise.lock`.

### Profiler and generator

| Flag | What it does |
|---|---|
| `--mode` (discover/generate) | `auto`, `greenfield`, or `brownfield`. Auto uses greenfield at 3 or fewer source files. |
| `--max-loc N` | Per-file effective LoC limit for non-test files. Default is 400. |
| `--maps` | Forces the optional cellular maps block into the generated script. |
| `--plan FILE` | Generate from an approved plan file. `--plan -` reads the plan from stdin. |
| `--output FILE` | Write `guardrails.py` to this path. Omit it to print the script to stdout. |

### Generated script

| Flag | What it does |
|---|---|
| `--root DIR` | Repository to check. Default is `.` (current directory). |
| `--json` | Prints `guardrails.check/2` JSON. Exit code is 0 on pass, 1 on fail. |
| `--skip-runner`, `--skip-ci` | Skip that stage. Use both inside your own `check` task or CI job. |
| `--no-wait`, `--ci-timeout N` | `ci-feedback` waits 300 seconds by default. `--no-wait` fails fast instead. |
| `--write-maps` | Cellular scripts only. Regenerates `repo.map/1` maps, then commit them. |

### Supported inputs

| Input | Detected forms |
|---|---|
| Languages | Python, TypeScript, JavaScript (`.mjs`, `.cjs` included), Go, Rust |
| Runners | `mise`, `make`, `just`, `npm`/`pnpm`/`yarn`/`bun`, `cargo`, `go` |
| CI reading | GitHub workflows and `.gitlab-ci.yml`. CI feedback is GitHub-only. |
| Linters | `ruff`, `biome`, `eslint`, `golangci-lint`, `clippy` (with Cargo) |
| Boundary tools | `tach`, `dependency-cruiser`, import-linter, import tests, `depguard`, Cargo deny rules |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

Each rule below is enforced by the generated script or its tests.

- **Active evidence only** (`evidence`): Commented YAML, `if: false`, and placeholders fail. An unwired config file earns no pass.
- **No silent empty pass** (`no-empty-pass`): Zero scanned files fail `loc-budget`. A skipped required CI run fails `ci-feedback`.
- **One file in your repo** (`one-file`): Skill logic stays in the skill. Your repo receives only the generated script and configs you choose.
- **Approval before writes** (`approval-first`): `discover.py` only reads. The `/foundation` workflow writes nothing before you approve the plan.
- **Shrink, never grow** (`ratchet`): Oversized brownfield files may shrink or stay. Growing one breaches its ratchet and fails.
- **Detected tools must run** (`parity`): Detected linters and boundary tools must run in CI or runner tasks. `mise` needs `mise.lock` too.

> [!NOTE]
> A `skip` or `na` stage means not applicable, or skipped on purpose. It is never reported as a pass for that stage.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.9+, git

Clone the monorepo once. Symlink `foundation` where your agent finds skills. Invoke it with `/foundation`.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/foundation" ~/.agents/skills/foundation
ln -s "$PWD/foundation" ~/.claude/skills/foundation
```

### 2. First run

Run this in the target repo. Approve the plan before generating. First runs fail `ci-parity` and `secrets-hygiene` until CI and a scanner are wired.

```bash
python3 ~/.agents/skills/foundation/scripts/discover.py --root . --json
python3 ~/.agents/skills/foundation/scripts/generate.py --root . --output scripts/guardrails.py
python3 ~/.agents/skills/foundation/scripts/self_test.py --script scripts/guardrails.py
python3 scripts/guardrails.py --root . --skip-runner --skip-ci
```

```text
Guardrails (/path/to/repo) [greenfield]
----------------------------------------------------------------
[PASS] loc-budget
       - Scanned 1 non-test source file(s); max 1/400 LoC.
[FAIL] ci-parity
       - No CI workflow files found (.github/workflows/*.yml or .gitlab-ci.yml).
[FAIL] secrets-hygiene
       - No active (uncommented) secret scanner found in CI steps or runner tasks.
[SKIP] runner-check
       - Skipped via --skip-runner.
[SKIP] ci-feedback
       - Skipped via --skip-ci.
----------------------------------------------------------------
FAIL (2 failing: ci-parity, secrets-hygiene)
```

### 3. Uninstall

Removes the skill symlinks only. Generated `scripts/guardrails.py` files stay in your repos and keep working.

```bash
rm ~/.agents/skills/foundation ~/.claude/skills/foundation
```

<sub>Derived from `SKILL.md`, `scripts/discover.py`, `scripts/generate.py`, `scripts/self_test.py`, `blocks/*.py`, and `assets/`.</sub>
