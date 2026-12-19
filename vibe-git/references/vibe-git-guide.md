# Grouping commits and explaining them

## Grouping

- One commit = one reason a reviewer would accept or revert it on its own.
  Split a refactor from the fix that needed it; keep a fix with its test.
- Order with `dependsOn`: shared helpers before callers, schema before code
  that reads it. Do not add edges that are not real.
- Generated files (lockfiles, snapshots, builds) go with the change that
  produced them, never alone.
- Defer, do not commit: preexisting WIP with `editedSinceBaseline: false`,
  scratch files, secrets, and anything the user has not seen when they asked
  to review first.
- Preexisting files you did edit (`editedSinceBaseline: true`) mix the user's
  work with yours. Say so and ask before committing them.
- Prefer 1-4 commits. Many tiny commits are as hard to review as one blob.

## Subjects and rationales

- Subject: imperative, user-visible outcome, no trailing period.
  Good: `Stop double-applying discount codes`. Bad: `fix bug`, `update checkout.ts`.
- `kind`: `feature` new capability, `fix` wrong behavior corrected,
  `refactor` same behavior new shape, `chore` tooling/deps/docs, `revert`
  undoing an earlier change.
- Rationale: why, in one or two sentences, including how it was checked
  ("covered by a new checkout test"). Never claim tests ran if they did not.

## Explaining flags in simple terms

Lead with the risk, then the choice. Keep each to two sentences.

| Flag | Say | Offer |
| --- | --- | --- |
| `SECRET_RISK` | "This file looks like it holds a password or key. Committing it would copy that secret into history." | Leave it out (default), or commit only if they confirm it is fake/safe |
| `MIXED_STAGED` | "You had already set aside part of this file for a commit, and it changed again since." | Commit the whole current file, or leave it out |
| `TEST_WEAKENED` | "Tests got smaller while the product code changed, so less is being checked." | Restore the removed checks, or explain why they were wrong |
| `BLOAT_CEILING` | "One file grew a lot at once, which makes it harder to change safely later." | Split it now, or commit and note a follow-up |
| `NEW_DEPENDENCY` | "This adds an outside package the project now depends on." | Confirm it is wanted; it is harder to undo |
| `UNVERIFIED_LARGE` | "A sizeable change with no test touched, so nothing proves it works." | Add or run a test, or commit and say it is unverified |

After committing, report: number of commits, their subjects, what was left
out and why, and the safety savepoint name for undo.
