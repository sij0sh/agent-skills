# Savepoints, rewind, and failed commits

## Savepoints

- `savepoint --label "before X"` snapshots every non-ignored file, tracked or
  not, as a commit object under `refs/vibe-git/savepoints/`. HEAD, branch,
  index, and stash are untouched; `git status` and `git log` do not change.
- Ignored files (`.env` when gitignored, `node_modules/`, build output) are
  not captured, and rewind never deletes them.
- Savepoints are local refs. `git push` never sends them, but
  `git push --mirror` would. Drop sensitive ones with `savepoint --drop NAME`.
- `commit` and `rewind` create `auto-before-commit` / `auto-before-rewind`
  savepoints themselves.

## Rewind

1. `savepoint --list` and pick by `label`/`createdAt`. `--to` also takes a
   full ref or any revision (`HEAD`, a sha, a branch).
2. Always preview: `rewind --to NAME [--paths ...] --dry-run`. `restore:`
   files get the target's content; `delete:` files exist now but not in the
   target and will be removed.
3. Tell the user what changes, then rerun without `--dry-run`.

Rules:

- Rewind changes working-tree files only. HEAD and the index stay as they
  are, so after rewinding to an older revision `git status` shows the
  difference as unstaged edits.
- Without `--paths`, the whole tree is matched to the target: rewinding to a
  revision deletes untracked files (including user WIP) absent there. Prefer
  a savepoint taken before the edit, or limit with `--paths`.
- Every real rewind prints `safety_savepoint:`; rewinding to that undoes the
  rewind.
- Rewind never rewrites history. To undo commits already made, add a new
  `revert` commit through the normal plan, or ask the user.

## Failed commit

`commit` stderr has `rolledBack: true`: every commit from this run was
removed, HEAD and the real index were restored exactly, and files were left
as they are (a formatter hook may have edited some).

1. Read `error` (hook output is included) and `failedAt`.
2. Fix the cause in the code. Never bypass hooks or signing.
3. Re-run `scan` (the snapshot changed) and resubmit the full plan.

If the user wants the pre-commit files back exactly, rewind to the
`safetySavepoint` from the error payload.
