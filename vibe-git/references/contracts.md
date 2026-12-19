# Contracts: CLI, files, flags, errors

Schemas are canonical under `schemas/` (JSON Schema Draft 2020-12).

## CLI (`scripts/gitflow.py`)

`--root DIR` is accepted before or after the subcommand. Exit 0 on success,
1 on any error (stderr JSON `{"ok": false, ...}`).

| Command | Flags | Stdout |
| --- | --- | --- |
| `baseline` | | `baseline: N preexisting dirty path(s) recorded -> PATH` |
| `status` | `--json` | One line, or JSON `{dirty,total,session,preexisting,branch,snapshotId}` |
| `scan` | | `packet:`, `snapshot:`, `branch:`, `pre_commit_flags:`, `reversibility:`, `next:` |
| `diff` | `--paths P... [--max-bytes 24000]` | JSON `{diffs:[{path,status,mixedStaged,diff,truncated}]}` |
| `savepoint` | `--label L` / `--list [--limit 20]` / `--drop NAME` | `savepoint: NAME (sha)` or JSON list |
| `rewind` | `--to NAME|REF|REV [--paths P...] [--dry-run]` | `rewound:`/`would_rewind:`, `restore:`, `delete:`, `safety_savepoint:` |
| `commit` | `--plan FILE|- [--dry-run]` | `committed:`, `remaining_changes:`, optional `inspector_hint:` |

`diff` gives each file an equal share of the remaining byte budget, so one
lockfile cannot starve source diffs. Old rename paths are accepted as aliases.

## Files and lifecycle

| File | Location | Lifecycle |
| --- | --- | --- |
| `session-baseline.json` | `$TMP/vibe-git-<sha256(root)[:12]>/` | Written by `baseline`; removed when a commit leaves the tree clean |
| `scan-packet.json` | same | Written by `scan`; removed after any successful `commit` |
| Savepoints | `refs/vibe-git/savepoints/<UTC ms>Z-<slug>` | Local refs; kept until `savepoint --drop` |

Nothing is written inside the target repo's working tree.

## `snapshotId`

`<HEAD[:12]|unborn>:<working-tree tree[:12]>:<index digest[:8]>`. The tree is
built in a temporary index (`git add -A`, ignore rules respected), so the real
index is never touched. Any file edit, new file, or staging change alters it.

## Scan packet (`scan-packet.v1`)

`changes[]`: `path`, `oldPath` (staged renames), `status`, `indexStatus`,
`worktreeStatus`, `mixedStaged`, `preexisting`, `editedSinceBaseline` (only
when preexisting), `insertions`/`deletions` (vs HEAD; untracked = line count),
`lines`, `binary`, `secretRisk`, `test`. Plus `unsafeOperation` (merge,
rebase, cherry-pick, revert, bisect, or conflicts), `newDependencies`,
`flags[]`, `reversibility` + reasons, `inspectorDetected`.

## Watch-out flags (same IDs and vocabulary as `inspector`)

| Flag | Severity | Trigger |
| --- | --- | --- |
| `SECRET_RISK` | high | `.env*` (not `.example/.sample/.template`), keys, credential files, or token patterns in files <= 256 KB |
| `MIXED_STAGED` | high | File has both staged and unstaged edits |
| `TEST_WEAKENED` | high | Product code changed while tests delete more lines than they add |
| `BLOAT_CEILING` | med | Product code file > 500 lines or +200 lines |
| `NEW_DEPENDENCY` | med | Package absent at HEAD appears in `package.json`, `Cargo.toml`, `pyproject.toml`, `requirements.txt`, or `go.mod` |
| `UNVERIFIED_LARGE` | med | > 30 product lines changed and no test file touched |

`reversibility`: `hard` (new dependency, schema or migration files),
`moderate` (high flag, > 5 files, deletes or renames), else `easy`.

## CommitPlan (`commit-plan.v1`)

- `snapshotId` must equal the live snapshot at `commit` time.
- Every changed path appears exactly once in `commits[].paths` or `deferred[]`.
- `id` matches `^[a-z][a-z0-9_-]{0,31}$`; `dependsOn` forms a DAG; commits run
  in topological order, ties in plan order.
- `kind`: `feature | fix | refactor | chore | revert` (written as trailer
  `Vibe-Kind:`). `subject` one line, 3-120 chars. `rationale` 5-600 chars,
  becomes the commit body.
- Mixed staged paths need `ackMixedStaged: true`: the full working-tree
  version is committed, not just the staged part.
- `SECRET_RISK` paths need `ackSecretRisk: true`.
- Committing a staged rename by new path also removes the old path.

## Commit errors

| Error text | Meaning / fix |
| --- | --- |
| `stale or invalid snapshotId` | Tree or index changed since scan. Re-run `scan`, rebuild plan |
| `changed path missing from plan` | Assign it to a commit or `deferred[]` |
| `path has no uncommitted changes` | Typo, or path already committed; re-scan |
| `assigned twice` | Path in two commits, or in a commit and `deferred[]` |
| `cannot commit while ... is active` | Merge/rebase/etc. in progress; user must finish or abort |
| `no effective changes for paths` | Paths equal HEAD (e.g. added then deleted); defer them |
| `git commit failed (hook or signing)` | Read the hook output in `error`; fix the cause, never bypass |

Rollback payload: `{ok:false, rolledBack:true, failedAt, undoneCommits,
safetySavepoint, error, next}`. HEAD and the real index are restored
byte-for-byte; working-tree files are not modified by rollback.
