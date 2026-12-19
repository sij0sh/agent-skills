<picture><img src="docs/assets/readme/hero.svg" alt="vibe-git: savepoints, undo, and safe atomic commits for coding agents" width="100%"></picture>

Coding agents fumble Git: they guess what changed, sweep your half-done work into their commits, skip hooks, and leave no clean way back. **vibe-git** gives the agent a few safe, outcome-shaped commands (savepoint, rewind, scan, commit) and keeps the risky Git mechanics inside tested scripts.

## Why vibe-git

- **Scripts own Git, the agent owns meaning.** `gitflow.py` measures the tree, flags risks, runs hooks, and rolls back. The agent only groups files into commits and explains them in simple terms.
- **All or nothing.** A commit plan must account for every changed path and match a fresh snapshot, or nothing happens. If a hook rejects commit 3 of 3, commits 1 and 2 are undone and your staged index is restored byte-for-byte.
- **Undo without fear.** Savepoints are invisible refs: no stash, no branch switch, no index change. Every rewind saves the current state first, so a rewind can be rewound.
- **Your work stays yours.** `baseline` marks files that were dirty before the agent started, so they are deferred, not committed.
- **Zero tool churn.** Plain Python CLI through the agent's shell, no registered tools, so the prompt cache stays warm. Watch-out flag names match `inspector`.

| Watch-out flag | Severity | Raised when |
|---|---|---|
| `SECRET_RISK` | high | `.env`, key, or credential file, or a token pattern; commit needs explicit consent |
| `MIXED_STAGED` | high | A file has both staged and unstaged edits |
| `TEST_WEAKENED` | high | Tests shrink while product code changes |
| `BLOAT_CEILING` | med | A code file exceeds 500 lines or grows 200+ |
| `NEW_DEPENDENCY` | med | A package absent at HEAD appears in a manifest |
| `UNVERIFIED_LARGE` | med | Over 30 product lines change with no test touched |

## Quick start

**Requires:** Python 3.11+ and Git 2.25+. Stdlib only.

### Install

Installed with the rest of [agent-skills](../README.md#install). Manual-only (`disable-model-invocation: true`): no context cost until you type `/vibe-git`.

### First run

Type `/vibe-git` at the start of a task (records a baseline) and again when you want the work committed. The script steps:

```bash
S=~/.agents/skills/vibe-git/scripts
python3 "$S/gitflow.py" scan
python3 "$S/gitflow.py" commit --plan plan.json
```

```text
committed: 2 commit(s): 135eb13033 (c1), ebcd74b94c (c2)
remaining_changes: 1 | safety_savepoint: 20261219T190148512Z-auto-before-commit
```

## Reference

| Command | Does |
|---|---|
| `baseline` | Records files already dirty so `scan` marks them preexisting |
| `scan` | Writes temp `scan-packet.json`: changes, snapshot, flags, reversibility |
| `diff --paths ...` | Fair-budgeted diffs for only the files the agent needs |
| `commit --plan FILE` | Validates, takes a savepoint, commits in dependency order, rolls back on failure |
| `savepoint --label L` | Invisible snapshot of every non-ignored file (`--list`, `--drop`) |
| `rewind --to NAME` | Restores files (or `--paths`) from a savepoint or revision; `--dry-run` previews |

Nothing is written into your repo's files; temp packets live in the OS temp dir. Schemas are in `schemas/`; contracts, grouping rules, and recovery in [references/](references/contracts.md).

<sub>Derived from `SKILL.md`, `VERSION` (0.0.2), `scripts/gitflow.py`, `scripts/scan_tree.py`, `scripts/savepoints.py`, and `references/contracts.md`.</sub>
