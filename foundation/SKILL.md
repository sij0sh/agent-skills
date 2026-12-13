---
name: foundation
description: Profile a repository and generate a single, self-tested guardrails script (LoC budgets/ratchet, CI parity, secrets hygiene, optional cellular maps, and GitHub Actions feedback) for greenfield or brownfield repos.
disable-model-invocation: true
---

# Foundation

Profile a repository and generate one standalone, stdlib-only `scripts/guardrails.py` tailored to its languages, task runner, and mode (`greenfield` or `brownfield`).

With `S` set to this skill's `scripts/` directory (Python 3.9+):
1. **Discover** (read-only): `python3 "$S/discover.py" --root . --json` emits a `foundation.plan/1` JSON plan (detected languages, runner, CI, boundaries, brownfield LoC ratchet, cellular maps).
2. **Confirm**: Present the plan to the user and get explicit approval before writing files or executing repo commands.
3. **Generate**: `python3 "$S/generate.py" --root . --output scripts/guardrails.py` (or `--plan <file>`) composes `CONFIG` + only the applicable blocks from `blocks/` into one standalone script.
4. **Self-test**: `python3 "$S/self_test.py" --script scripts/guardrails.py` verifies synthetic failures (oversized file in repo's language, zero-file repo, commented-out CI/secret steps, skipped CI runs) exit non-zero. Must pass before committing.
5. **Wire & verify**:
   - Starter templates for greenfield repos live in `assets/`.
   - Wire `python3 scripts/guardrails.py --root . --skip-runner --skip-ci` into the repo's check task/CI.
   - Ensure `AGENTS.md` instructs agents to run `python3 scripts/guardrails.py --root .` before committing, after pushing, or at end of session (use `assets/AGENTS.cellular.md` for cellular layouts).
   - Run `python3 scripts/guardrails.py --root .` to verify.

Never modify repository files or execute unread repository scripts, hooks, or installers without explicit user approval.
