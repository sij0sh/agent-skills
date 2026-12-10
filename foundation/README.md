<picture><img src="docs/assets/readme/hero.svg" alt="foundation: automated guardrails for agent-built codebases" width="100%"></picture>

Coding agents make fast local edits that easily bloat files, tangle imports, and drift from CI. **foundation** audits your repo against seven engineering guardrails and wires standard open-source tools to enforce them.

All scripts use the Python 3.9+ standard library only, audit read-only without executing your repo's code, and never write a file until you approve the plan.

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## How it works

Every `/foundation` run follows four steps in order.

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: audit -&gt; propose -&gt; wire -&gt; verify" width="100%"></picture>

1. **audit** - Run `check_convictions.py --root . --json` and read `.agents/foundation.json` if present. Read-only.
2. **propose** - Group failing guardrails by impact and propose the smallest fix using tools your repo already uses. Ask which fixes to apply or mark `na`.
3. **wire** - Apply only the items you approved from `assets/` templates, record decisions in `.agents/foundation.json`, and generate maps if cellular.
4. **verify** - Run `check_guardrails.py` (convictions, `mise run check`, CI for the pushed commit). Report what passed and what remains.

> [!TIP]
> **The core idea:** a guardrail only passes if a real command enforces it in `check` or CI. An unwired config file or placeholder command fails.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Three stdlib Python scripts do the checking; starter templates do the wiring.

### 1. check_convictions.py (Guardrail audit)

Source: `scripts/check_convictions.py` | Touches: `--root`, `--json`, `mise.toml`, `package.json`, `.github/workflows`

**What it does.** Scores any repo against all seven guardrails and prints a PASS, FAIL, or NA report (or JSON with `--json`).

**Why it matters.** Config files that nobody runs are easy to fake. Requiring each tool to be wired into the chain CI actually runs makes a PASS trustworthy.

**How it works.**

- Parses `mise.toml` tasks, `package.json` scripts, and GitHub Actions without executing repo code.
- Rejects placeholder commands (`echo`, `:`, `true`, `<your-*`) and unwired linters or scanners.
- Reads `.agents/foundation.json` in the target repo for approved `na` items and custom thresholds.
- Imports `topology.py` directly so file-size caps and map freshness share one source of truth.

### 2. topology.py (Size & map checks)

Source: `scripts/topology.py` | Touches: `--root`, `--write`, `--json`, `root.map.json`, `cell.map.json`

**What it does.** Enforces file and module size caps and generates small JSON repo maps for modular (cellular) codebases.

**Why it matters.** Huge files overflow an agent's context window and are hard to review. Machine-generated maps give agents a fast index that cannot drift.

**How it works.**

- Caps non-test files at 400 lines by default (`max_file_loc`).
- For cellular layouts, caps each module at 15 direct children, 10k lines, and 65k tokens.
- Compiles `.agents/maps/root.map.json` and `cell.map.json` with `--write`.
- Fails in default read-only mode if committed maps are out of date.

### 3. check_guardrails.py (Full verify loop)

Source: `scripts/check_guardrails.py` | Touches: `--root`, `--json`, `--skip-mise`, `--skip-ci`, `mise run check`, GitHub Actions

**What it does.** One command for agents: convictions, local `mise run check`, then GitHub Actions status for the pushed `HEAD`.

**Why it matters.** Agents stop at "tests pass locally". Reading red CI back, with the failing step and log lines, closes the loop without a human.

**How it works.**

- Skips CI when the tree is dirty or `HEAD` is unpushed; waits up to 5 min for pending runs.
- On failure lists failed jobs, steps, annotations, and `##[error]` plus tail lines of each job log.
- Uses `gh api` (needs Actions: read); falls back to unauthenticated API only when `gh` is absent.
- Emits `guardrails.check/1` JSON with `--json`.

### 4. assets/ (Starter templates)

Source: `assets` | Touches: `mise.toml`, `ci.yml`, `biome.json`, `ruff.toml`, `tach.toml`

**What it does.** Starter configs the agent adapts into your repo during the wire step: task runner, CI, linters, and import-boundary rules.

**Why it matters.** Using standard open-source tools instead of bespoke scripts means your repo keeps working cleanly even without this skill.

**How it works.**

- `assets/js-ts/` provides `biome.json` and `dependency-cruiser.cjs`.
- `assets/python/` provides `ruff.toml` and `tach.toml`.
- Includes starter `mise.toml`, GitHub Actions `ci.yml`, and `AGENTS.cellular.md`.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

The seven guardrails (`convictions`) and what each one requires to pass.

<picture><img src="docs/assets/readme/boundaries.svg" alt="hexagonal-boundaries: imports flow one way, shell to flows to cells to kernel" width="100%"></picture>

### The 7 guardrails

| Guardrail | Passes when |
|---|---|
| `runtime-parity` | `mise.toml` + `mise.lock` pin runtimes (no `latest`), real `setup`/`lint`/`test`/`check` tasks exist, and CI runs `mise run check`. |
| `hexagonal-boundaries` | One-way imports (`shell -> flows -> cells -> kernel`) enforced by `dependency-cruiser`, `tach`, `import-linter`, or import tests in `arch`/`check`. |
| `topology-budgets` | Non-test files stay at or under 400 lines; cellular repos wire `topology.py` into `arch` or `check`. |
| `derived-maps` | Generated `root.map.json` and `cell.map.json` are checked in CI and updated via `maps:write`. Marked `NA` for non-cellular repos. |
| `static-hygiene` | One fast linter/formatter per stack (`biome`, `ruff`) wired into `check`; TypeScript adds `tsc --noEmit` and `knip`. |
| `secrets-hygiene` | `.env*` is gitignored, no tracked `.env` or `.agents/artifacts/` files exist, and `gitleaks` (or similar) runs in tasks or CI. |
| `tamper-resistance` | A CI diff guard or `CODEOWNERS` protects boundary, linter, and workflow configs from silent edits. |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

Rules enforced across every audit and wire run.

- **Real commands, not config files** (`evidence`): A placeholder (`echo`, `<your-*>`) or a linter that `check` and CI never invoke still fails the audit.
- **Derived from the repo, never hand-kept** (`stateless`): Every rule is verified from current files and configs instead of manual inventories or expiring waiver lists.
- **Brownfield ratchet for legacy code** (`ratchet`): Quarantine existing legacy code under one `legacy_root` with a line ceiling and block new modules from importing it.
- **Read-only audit, safe by default** (`sandbox`): Never executes unread repo scripts or installers, never touches production or secrets, and writes nothing before approval.

> [!NOTE]
> **Approval first:** no file is written before you agree, and a skipped check is never reported as green.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.9+ (stdlib only)

Clone the monorepo once and symlink `foundation` where your coding agent discovers skills. Invoke it explicitly with `/foundation`.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/foundation" ~/.agents/skills/foundation
ln -s "$PWD/foundation" ~/.claude/skills/foundation
```

### 2. First run

Run from the agent-skills clone root (or point `--root` at any repo). Exits 0 when nothing fails, 1 otherwise; add `--json` for structured output.

```bash
python3 ~/.agents/skills/foundation/scripts/check_convictions.py --root .
```

```text
Convictions (/path/to/agent-skills)
----------------------------------------------------------------
[PASS] runtime-parity
[PASS] hexagonal-boundaries
[PASS] topology-budgets
[NA  ] derived-maps
       - Marked n/a in .agents/foundation.json.
[PASS] static-hygiene
[PASS] secrets-hygiene
[PASS] tamper-resistance
----------------------------------------------------------------
PASS
```

### 3. Uninstall

Removes the skill symlinks only. Any guardrails you already wired into your repos keep working on their own.

> [!WARNING]
> Untested: this command was not run while writing this README.

```bash
rm ~/.agents/skills/foundation ~/.claude/skills/foundation
```

<sub>Derived from `SKILL.md`, `scripts/check_convictions.py`, `scripts/topology.py`, and `assets/`.</sub>
