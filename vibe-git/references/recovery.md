# Savepoints, rewind, and failed commits

## Savepoints

- Snapshots all non-ignored files (tracked or untracked) under
  `refs/vibe-git/savepoints/`. HEAD, branch, index, stash, `git status`, and
  `git log` are untouched.
- Ignored files (gitignored `.env`, `node_modules/`, build output) are excluded
  and never deleted by rewind.
- Local refs only: `git push` ignores them, but `git push --mirror` sends them.
  Drop sensitive ones with `savepoint --drop NAME`.
- `commit` and `rewind` auto-create `auto-before-commit` / `auto-before-rewind`.

## Rewind

1. Run `savepoint --list` (`--to` also accepts a full ref or revision).
2. Preview: `rewind --to NAME [--paths ...] --dry-run` (`restore:` overwrites,
   `delete:` removes files absent from target).
3. Tell the user what changes, then rerun without `--dry-run`.

Rules:
- Updates working-tree files only; HEAD and index stay put (rewinding to an
  older revision shows unstaged diffs).
- Without `--paths`, matches the full tree and deletes untracked files (including
  WIP) absent in target; prefer a savepoint or limit with `--paths`.
- When files change, prints `safety_savepoint:` (full ref) to undo the rewind.
- Never rewrites history; to undo committed work, add a `revert` commit via a
  plan or ask the user.

## Failed commit

On stderr `rolledBack: true`: commits from this run were removed, HEAD and
index restored byte-for-byte, and working-tree files left as-is (a hook or
formatter may have modified them).

1. Read `failedAt` and `error` (includes hook output).
2. Fix the cause; never bypass hooks or signing.
3. Re-run `scan` and resubmit the full plan.

To restore pre-commit files verbatim, rewind to `safetySavepoint` from the error payload.
