# Contracts: CLI, files, flags, errors

Canonical schemas: `schemas/` (JSON Schema Draft 2020-12).

## CLI (`scripts/gitflow.py`)

`--root DIR` works before or after the subcommand. Exit 0 on success, 1 on
error (stderr JSON `{"ok": false, ...}`).

| Command | Flags | Stdout |
| --- | --- | --- |
| `baseline` | | `baseline: N preexisting dirty path(s) recorded -> PATH` |
| `status` | `--json` | One line, or JSON `{dirty,total,session,preexisting,branch,snapshotId}` |
| `scan` | | `packet:`, `snapshot:`, `branch:`, `pre_commit_flags:`, `reversibility:`, `next:` |
| `diff` | `--paths P... [--max-bytes 24000]` | JSON `{diffs:[{path,status,mixedStaged,diff,truncated}]}` |
| `savepoint` | `--label L` / `--list [--limit 20]` / `--drop NAME` | `savepoint: NAME (sha)` or JSON list |
| `rewind` | `--to NAME\|REF\|REV [--paths P...] [--dry-run]` | `rewound:`/`would_rewind:`, `restore:`, `delete:`, `safety_savepoint:` (when changed) |
| `commit` | `--plan FILE\|- [--dry-run]` | `committed:`, `remaining_changes:`, optional `inspector_hint:` (dry-run: `{ok,dryRun,order}`) |

`diff` shares remaining bytes equally per file (512-byte floor) and accepts old
rename paths as aliases.

## Files and lifecycle

| File | Location | Lifecycle |
| --- | --- | --- |
| `session-baseline.json` | `$TMP/vibe-git-<sha256(root)[:12]>/` | Written by `baseline`; removed when a commit leaves the tree clean |
| `scan-packet.json` | same | Written by `scan`; removed after any successful `commit` |
| Savepoints | `refs/vibe-git/savepoints/<UTC ms>Z-<slug>` | Local refs; kept until `savepoint --drop` |

Nothing is written inside the target repo.

## `snapshotId`

`<HEAD[:12]|unborn>:<worktree tree[:12]>:<index digest[:8]>`. Built via a
temporary index (`git add -A`, respecting ignore rules); real index untouched.
Any file edit, new file, or staging change alters it.

## Scan packet (`scan-packet.v1`)

`changes[]`: `path`, `oldPath` (renames/copies), `status`, `indexStatus`,
`worktreeStatus`, `mixedStaged`, `preexisting`, `editedSinceBaseline` (only when
`preexisting`), `insertions`/`deletions` (vs HEAD; untracked = line count),
`lines`, `binary`, `secretRisk`, `test`. Also `unsafeOperation` (conflicts or
merge/rebase/cherry-pick/revert/bisect), `newDependencies`, `flags[]`,
`reversibility` + `reversibilityReasons`, `inspectorDetected`.

## Watch-out flags

| Flag | Severity | Trigger |
| --- | --- | --- |
| `SECRET_RISK` | high | `.env*` (excluding `.example/.sample/.template/.dist`), keys, credential files, or token patterns (files <= 256 KB) |
| `MIXED_STAGED` | high | Both staged and unstaged edits |
| `TEST_WEAKENED` | high | Product code changed while test deletions exceed additions |
| `BLOAT_CEILING` | med | Product code file > 500 lines or `insertions > 200` |
| `NEW_DEPENDENCY` | med | Package absent at HEAD added to `package.json`, `Cargo.toml`, `pyproject.toml`, `requirements.txt`, or `go.mod` |
| `UNVERIFIED_LARGE` | med | `insertions + deletions > 30` product lines with no test file touched |

`reversibility`: `hard` (new dependency, `schemas?/`/`migrations?/`/`.schema.json`/`.sql`),
`moderate` (high flag, > 5 files, deletes or renames), else `easy`.

## CommitPlan (`commit-plan.v1`)

- Unknown fields rejected (`additionalProperties: false`).
- `snapshotId` must match live snapshot.
- `commits[]` non-empty; every changed path listed once across `commits[].paths`
  or `deferred[]`. Conflicted paths rejected.
- `id`: `^[a-z][a-z0-9_-]{0,31}$`. `dependsOn`: DAG; topo order, plan-order ties.
- `kind`: `feature|fix|refactor|chore|revert` (`Vibe-Kind:` trailer).
  `subject`: 1 line, 3–120 chars. `rationale`: 5–600 chars (commit body).
  `deferred[].reason`: 3–200 chars.
- `MIXED_STAGED` paths need `ackMixedStaged: true` (commits full working-tree file).
- `SECRET_RISK` paths need `ackSecretRisk: true`.
- Staged renames accept new or old path and remove the old path automatically.

## Commit errors

| Error | Fix |
| --- | --- |
| `stale or invalid snapshotId` | Re-run `scan`, rebuild plan |
| `changed path missing from plan` | Add to a commit or `deferred[]` |
| `path has no uncommitted changes` | Fix typo or re-scan |
| `assigned twice` | Keep path in one commit or `deferred[]` only |
| `cannot commit while ... is active` | User must finish or abort the Git op |
| `no effective changes for paths` | Paths match HEAD; defer them |
| `git commit failed (hook or signing)` | Fix cause shown in `error`; never bypass |

Rollback stderr: `{ok:false, rolledBack:true, failedAt, undoneCommits,
safetySavepoint, error, next}` (`safetySavepoint` is a full ref). HEAD and real
index are restored byte-for-byte; working-tree files are left as-is.
