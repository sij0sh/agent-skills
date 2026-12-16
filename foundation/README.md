<picture><img src="docs/assets/readme/hero.svg" alt="foundation: guardrails for agent-built codebases" width="100%"></picture>

Coding agents edit fast and tangle codebases: files bloat, CI steps get commented out, secrets slip in. **foundation** profiles your repo and generates one standalone `scripts/guardrails.py` that refuses to pass without real evidence.

<picture><img src="docs/assets/readme/before-after.svg" alt="Without foundation an agent can claim done early; with it one script checks size, wiring, secrets, and pushed CI" width="100%"></picture>

## Why foundation

- **One generated file, no runtime dependency.** `generate.py` composes only the checks your repo needs into one stdlib-only script. Uninstall the skill and your guardrails keep running.
- **Profiled, not templated.** `discover.py` reads languages, runner, CI, linters, and oversized files without running your code, then emits a plan you approve before anything is written.
- **Proven able to fail.** `self_test.py` feeds the generated script bad repos. A check that cannot fail is false confidence, so the script is not committed until every negative test is rejected.
- **Agent decides when, script decides pass.** Your `AGENTS.md` tells agents to run it before commit, after push, and at session end. Commented YAML, `if: false`, zero scanned files, and skipped CI runs always fail.

| Check | Passes only when |
|---|---|
| `loc-budget` | Non-test files stay <= 400 LoC; brownfield files over budget never grow (ratchet) |
| `ci-parity` | CI runs active commands, the runner `check`, and every detected linter |
| `secrets-hygiene` | `.env` is ignored, no secrets are tracked, a secret scanner actually runs |
| `runner-check` | The plan's `check` command exits 0 |
| `ci-feedback` | Required GitHub workflows succeed on the pushed commit; failures print job logs |
| `maps-cellular` | Optional: cell barrels, names, and maps match the code |

## Quick start

**Requires:** Python 3.9+ and Git. Stdlib only, nothing to install.

### Install

Installed with the rest of [agent-skills](../README.md#install). It is manual-only (`disable-model-invocation: true`), so it costs no context until you call it.

### First run

In the target repo, type `/foundation`. The agent profiles, shows the plan, and generates only after you approve. The same pipeline by hand:

```bash
S=~/.agents/skills/foundation/scripts
python3 "$S/discover.py" --root . --json
python3 "$S/generate.py" --root . --output scripts/guardrails.py
python3 "$S/self_test.py" --script scripts/guardrails.py
python3 scripts/guardrails.py --root . --skip-runner --skip-ci
```

A fresh one-file repo fails until CI and a scanner are wired:

```text
[PASS] loc-budget
       - Scanned 1 non-test source file(s); max 1/400 LoC.
[FAIL] ci-parity
       - No CI workflow files found (.github/workflows/*.yml or .gitlab-ci.yml).
[FAIL] secrets-hygiene
       - No active (uncommented) secret scanner found in CI steps or runner tasks.
[SKIP] runner-check
[SKIP] ci-feedback
FAIL (2 failing: ci-parity, secrets-hygiene)
```

Wire `--skip-runner --skip-ci` into your `check` task and CI, then commit. Starter configs for new repos (`mise.toml`, `ci.yml`, ruff, biome, tach, dependency-cruiser) are in `assets/`.

## Reference

<picture><img src="docs/assets/readme/flow.svg" alt="Pipeline: discover -&gt; confirm -&gt; generate -&gt; self-test -&gt; verify" width="100%"></picture>

| Flag | Where | Effect |
|---|---|---|
| `--mode auto\|greenfield\|brownfield` | discover, generate | Auto picks greenfield at <= 3 source files |
| `--max-loc N` | discover, generate | Per-file limit (default 400) |
| `--maps` | discover, generate | Add the cellular maps check |
| `--plan FILE\|-` | generate | Use an approved plan file or stdin |
| `--json` | guardrails | `guardrails.check/2` JSON; exit 0 pass, 1 fail |
| `--no-wait`, `--ci-timeout N` | guardrails | CI wait (default 300s) |

<details><summary>Supported inputs</summary>

| Input | Detected |
|---|---|
| Languages | Python, TypeScript, JavaScript, Go, Rust |
| Runners | `mise`, `make`, `just`, `npm`/`pnpm`/`yarn`/`bun`, `cargo`, `go` |
| CI | GitHub workflows, `.gitlab-ci.yml` (CI feedback is GitHub-only) |
| Linters | `ruff`, `biome`, `eslint`, `golangci-lint`, `clippy` |
| Boundaries | `tach`, `dependency-cruiser`, import-linter, `depguard`, Cargo deny |

For `mise`, `ci-parity` also requires pinned tools, `lockfile = true`, and a committed `mise.lock`.

</details>

Re-running `generate.py` overwrites hand edits to `scripts/guardrails.py`.

<sub>Derived from `SKILL.md`, `VERSION`, `scripts/discover.py`, `scripts/generate.py`, `scripts/self_test.py`, `blocks/*.py`, and `assets/`.</sub>
