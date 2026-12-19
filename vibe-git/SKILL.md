---
name: vibe-git
description: Safe, simple terms Git for coding agents and vibe coders - invisible savepoints, undo/rewind, pre-commit risk checks, and atomic multi-commit execution through stateless stdlib CLI scripts.
disable-model-invocation: true
---

# Vibe Git

Turn the working tree into clean, reviewable commits and give the user a safe
undo, without raw Git choreography. Scripts own Git state, snapshot hashes,
risk flags, hooks, and rollback; you own commit grouping and simple terms
explanations. Never run `git reset --hard`, `git checkout -- .`, `git clean`,
`git stash`, `git push --force`, or `git commit --no-verify` yourself.

Set `S` to this skill's absolute `scripts` directory (Python 3.11+ stdlib
only; run from the repo or pass `--root DIR`). Every command prints a few
routing lines; errors go to stderr as JSON with `ok: false`.

- Read `references/contracts.md` for exact CLI flags, packet fields, flag rules, and error meanings.
- Read `references/vibe-git-guide.md` when grouping commits or explaining flags to a non-technical user.
- Read `references/recovery.md` before any rewind or when a commit rolls back.
- Open `references/example-commit-plan.json` when drafting a plan.

## Session start (optional, recommended)

`python3 "$S/gitflow.py" baseline` records files already dirty before you
edit, so `scan` marks them `preexisting` and you can defer the user's own WIP.
Before a risky edit: `python3 "$S/gitflow.py" savepoint --label "before X"`.

## Commit workflow (end of task or on request)

1. `python3 "$S/gitflow.py" scan` writes temp `scan-packet.json` and prints
   `snapshot`, counts, and watch-out flags. Never guess paths or stats.
   Stop if clean or if `next:` says STOP.
2. Read `scan-packet.json`. Pull diffs only for files you did not just write:
   `python3 "$S/gitflow.py" diff --paths a b [--max-bytes N]`.
   Explain every `high` flag to the user in simple terms before committing;
   `SECRET_RISK` paths go in `deferred[]` unless the user confirms.
3. Pipe one CommitPlan covering every changed path exactly once across
   `commits[]` and `deferred[]` (preexisting, unedited WIP defaults to
   `deferred[]`):
   ```bash
   python3 "$S/gitflow.py" commit --plan - <<'JSON'
   {"snapshotId": "<from scan>",
    "commits": [{"id": "c1", "kind": "feature|fix|refactor|chore|revert",
      "subject": "Imperative one-line summary", "rationale": "Why these belong together",
      "paths": ["src/a.ts"], "dependsOn": []}],
    "deferred": [{"path": "notes.md", "reason": "User WIP"}]}
   JSON
   ```
   Validation fails closed with zero mutations. Execution takes a safety
   savepoint, runs real `git commit` per step (hooks and signing honored),
   and on any failure rolls back every commit and the index; the working
   tree is never touched. Fix the cause, re-scan, resubmit.

Done when `commit` exits 0 and its `remaining_changes` equals the number of
deferred paths. If it prints `inspector_hint:`, tell the user.

## Undo

`python3 "$S/gitflow.py" savepoint --list`, then
`python3 "$S/gitflow.py" rewind --to NAME [--paths ...] --dry-run`; show the
user what will change, then rerun without `--dry-run`. Rewind restores files
only (HEAD and index untouched) and always saves the current state first.

## Invariants

- `snapshotId` must come from the latest `scan`/`status`; any edit or
  staging after that makes `commit` reject the plan.
- `ackMixedStaged` / `ackSecretRisk` only with the user's informed consent.
- Never edit `scan-packet.json` or refs under `refs/vibe-git/` by hand.
