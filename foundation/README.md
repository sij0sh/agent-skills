<picture><img src="docs/assets/readme/hero.svg" alt="foundation: automated guardrails for agent-built codebases" width="100%"></picture>

Coding agents make fast local edits that easily bloat files, tangle imports, and drift from CI. **foundation** profiles your repository and generates **one** self-contained, stdlib-only `scripts/guardrails.py` tailored to your languages, task runner, and mode (`greenfield` or `brownfield`).

All scripts use the Python 3.9+ standard library only, profile read-only without executing your repo's code, and never write a file until you approve the plan.

<p align="center">

[How it works](#how-it-works) - [The parts](#the-parts) - [Quick reference](#quick-reference) - [Design principles](#design-principles) - [Getting started](#getting-started)

</p>

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## How it works

Every `/foundation` run follows four steps in order.

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: discover -&gt; generate -&gt; self-test -&gt; verify" width="100%"></picture>

1. **discover** - Run `discover.py --root . --json` to profile languages, task runner (`mise`, `make`, `just`, `npm`/`pnpm`/`yarn`/`bun`, `cargo`, `go`), CI workflows, linters, boundary configs, and any existing files over 400 LoC. Read-only.
2. **confirm** - Review the `foundation.plan/1` JSON (greenfield vs. brownfield mode, brownfield per-file LoC ratchet, optional cellular maps).
3. **generate & self-test** - Run `generate.py` to assemble `scripts/guardrails.py` from verified `blocks/*.py` primitives, then run `self_test.py` against synthetic violations in a temp directory to prove every check actually fails on bad input.
4. **wire & verify** - Wire `python3 scripts/guardrails.py --root .` into `AGENTS.md` and CI/runner tasks, then run it to verify local checks and pushed GitHub Actions status.

> [!TIP]
> **The core idea:** a guardrail only passes if an active, uncommented command enforces it in CI or your runner, and at least one real file/run was verified. Zero scanned files or skipped CI runs never pass silently.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## The parts

Three skill scripts compose and test the target repo's single `scripts/guardrails.py` from modular `blocks/`.

### 1. discover.py (Read-only repo profiler)

Source: `scripts/discover.py` | Touches: `--root`, `--mode`, `--max-loc`, `--maps`, `--json`

- Auto-detects repo source languages (`.py`, `.ts`/`.tsx`, `.js`/`.jsx`, `.go`, `.rs`) and test patterns.
- Detects existing runners (`mise.toml`, `Makefile`, `justfile`, `package.json`, `Cargo.toml`, `go.mod`) without forcing `mise.lock` onto brownfield repos.
- Builds a brownfield `baseline_ratchet` for existing files over 400 LoC so they can shrink but never grow.

### 2. generate.py + blocks/ (Deterministic composer)

Source: `scripts/generate.py`, `blocks/*.py` | Touches: `--plan`, `--root`, `--output`

- Merges `CONFIG` and only the applicable stdlib blocks (`core`, `loc_budget`, `ci_parity`, `secrets_hygiene`, `ci_feedback`, and optional `maps_cellular`) into **one** standalone `scripts/guardrails.py`.
- Zero dead stack code or extra config files in the target repo.

### 3. self_test.py (Negative self-test gate)

Source: `scripts/self_test.py` | Touches: `--script`

- Tests the freshly generated `scripts/guardrails.py` in isolated temp directories against synthetic failures:
  - Oversized file in the repo's primary detected language.
  - Empty repo (0 matching source files — refuses silent `PASS`).
  - Commented-out CI steps, `if: false` steps, and commented-out `.gitignore` `.env` rules.
  - Mocked `skipped` and `neutral` GitHub Actions runs (refuses `PASS`).

### 4. assets/ (Optional greenfield starter templates)

Source: `assets` | Touches: `mise.toml`, `ci.yml`, `AGENTS.cellular.md`, `js-ts/`, `python/`

- Starter configs for greenfield repos: `biome.json`, `dependency-cruiser.cjs`, `ruff.toml`, `tach.toml`, `mise.toml`, `ci.yml`, and `AGENTS.cellular.md`.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Quick reference

The checks bundled into `scripts/guardrails.py`:

<picture><img src="docs/assets/readme/boundaries.svg" alt="hexagonal-boundaries: imports flow one way, shell to flows to cells to kernel" width="100%"></picture>

| Stage | Passes when |
|---|---|
| `loc-budget` | At least one non-test source file is scanned, every file stays `<= max_file_loc` (400 default), and no brownfield ratcheted file grows. |
| `ci-parity` | Active (uncommented, non-`if: false`, non-placeholder) CI and runner commands invoke required checks, linters, and boundary tools (`pytest`, `unittest`, `go test`, `cargo test`, `tach`, `depcruise`, `golangci-lint`, `cargo-deny`). |
| `secrets-hygiene` | `.gitignore` has an active `.env` rule, no `.env*` or `.agents/artifacts/` files are tracked in git, and an active secret scanner (`gitleaks`, `trufflehog`, `detect-secrets`) runs in CI or tasks. |
| `runner-check` | The repo's configured check command (`mise run check`, `make check`, `just check`, `cargo test`, etc.) exits 0 (guarded against recursion). |
| `ci-feedback` | For clean, pushed `HEAD` commits on GitHub, at least one workflow run finishes with `conclusion == "success"` and all required workflows succeed; on failure prints failed jobs, steps, annotations, and job logs. |
| `maps-cellular` *(optional)* | Included only for cellular layouts; validates barrels, filename grammar, cell budgets, and `.agents/maps/` freshness (`--write-maps`). |

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Design principles

- **Evidence over config files**: Commented-out YAML, `if: false` steps, placeholders (`echo`, `:`, `true`), and skipped CI runs always fail.
- **One file in the target repo**: Intelligence stays in the skill; the target repo carries only `scripts/guardrails.py`.
- **Greenfield opinions, brownfield pragmatism**: Adopt existing runners and per-file LoC ratchets in brownfield repos without forcing `mise.lock` or directory rewrites.
- **Read-only discovery, approval first**: Never modifies files or executes unread repo scripts without explicit user approval.

<picture><img src="docs/assets/readme/divider.svg" alt="" width="100%"></picture>

## Getting started

### 1. Install

**Requires:** Python 3.9+ (stdlib only)

```bash
git clone git@github.com:sij0sh/agent-skills.git
cd agent-skills
ln -s "$PWD/foundation" ~/.agents/skills/foundation
ln -s "$PWD/foundation" ~/.claude/skills/foundation
```

### 2. First run

```bash
python3 ~/.agents/skills/foundation/scripts/discover.py --root . --json
python3 ~/.agents/skills/foundation/scripts/generate.py --root . --output scripts/guardrails.py
python3 ~/.agents/skills/foundation/scripts/self_test.py --script scripts/guardrails.py
python3 scripts/guardrails.py --root .
```

### 3. Uninstall

```bash
rm ~/.agents/skills/foundation ~/.claude/skills/foundation
```

<sub>Derived from `SKILL.md`, `scripts/{discover,generate,self_test}.py`, `blocks/*.py`, and `assets/`.</sub>
