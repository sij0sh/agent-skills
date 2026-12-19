---
name: vibe-git
description: Safe, simple terms Git for coding agents and vibe coders - invisible savepoints, undo/rewind, pre-commit risk checks, and atomic multi-commit execution through stateless stdlib CLI scripts.
disable-model-invocation: true
---

# Vibe Git

Turn working-tree changes into clean, reviewable commits with safe undo via the
scripts below. Scripts own Git state, hashes, flags, hooks, and rollback; you
own grouping and plain-language explanations. Never run `git reset --hard`,
`git checkout -- .`, `git clean`, `git stash`, `git push --force`, or
`git commit --no-verify`.

Set `S` to this skill's absolute `scripts` directory (Python 3.11+ stdlib; run
in the repo or pass `--root DIR`). Errors go to stderr as JSON (`ok: false`).

Read on demand:
- `references/contracts.md` — CLI flags, schemas, flag triggers, errors.
- `references/vibe-git-guide.md` — grouping, subjects/rationales, plain-language flag messages.
- `references/recovery.md` — before any rewind or after a rolled-back commit.
- `references/example-commit-plan.json` — sample CommitPlan JSON.

## Session start (optional, recommended)

- `python3 "$S/gitflow.py" baseline` records preexisting dirty files so `scan`
  marks them `preexisting`.
- Before risky edits: `python3 "$S/gitflow.py" savepoint --label "before X"`.

## Commit workflow

1. Run `python3 "$S/gitflow.py" scan` and read the temp `scan-packet.json`.
   Never guess paths or stats. Stop if clean or if `next:` says STOP.
2. Run `python3 "$S/gitflow.py" diff --paths a b [--max-bytes N]` only for files
   you did not just write. Explain every `high` flag in plain language and get
   informed user consent before committing it:
   - `SECRET_RISK`: defer by default; set `ackSecretRisk: true` only if confirmed safe.
   - `MIXED_STAGED`: defer, or set `ackMixedStaged: true` (commits the full working-tree file).
   - Unedited preexisting WIP (`editedSinceBaseline: false`) defaults to `deferred[]`.
   - If every changed path is deferred (`commits[]` would be empty), stop and
     report what was left out; do not run `commit`.
3. Pipe one CommitPlan listing every changed path exactly once across
   `commits[]` and `deferred[]`:
   ```bash
   python3 "$S/gitflow.py" commit --plan - <<'JSON'
   {"snapshotId": "<from scan>",
    "commits": [{"id": "c1", "kind": "feature|fix|refactor|chore|revert",
      "subject": "Imperative one-line summary", "rationale": "Why these belong together",
      "paths": ["src/a.ts"], "dependsOn": []}],
    "deferred": [{"path": "notes.md", "reason": "User WIP"}]}
   JSON
   ```
   Invalid plans mutate nothing. Execution runs real `git commit` per step
   (hooks and signing honored); any failure rolls back all commits and the index
   while leaving working-tree files as-is. Fix the cause, re-scan, resubmit.

Done when `commit` exits 0 with `remaining_changes` equal to the deferred
count (or skipped because all paths were deferred). Report commit count,
subjects, deferred paths with reasons, safety savepoint name, and any
`inspector_hint:`.

## Undo

`python3 "$S/gitflow.py" savepoint --list`, preview with
`python3 "$S/gitflow.py" rewind --to NAME [--paths ...] --dry-run`, show the
user what will change, then rerun without `--dry-run`. Rewind updates
working-tree files only (HEAD and index untouched) and saves the current state
first when anything differs.

## Invariants

- `snapshotId` must come from the latest `scan`/`status`; any edit or staging
  change invalidates it.
- Never hand-edit `scan-packet.json` or refs under `refs/vibe-git/`.
