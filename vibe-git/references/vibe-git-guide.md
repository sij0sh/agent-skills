# Grouping commits and explaining them

## Grouping

- One commit = one independently acceptable/revertable reason. Split refactors
  from fixes; keep a fix with its test.
- `dependsOn`: shared helpers before callers, schema before readers; no
  artificial edges.
- Group generated files (lockfiles, snapshots, builds) with the change that
  produced them.
- Defer: `preexisting` with `editedSinceBaseline: false`, scratch files,
  secrets, and unreviewed changes when the user asked to review first.
- `preexisting` with `editedSinceBaseline: true` mixes user WIP with yours;
  tell the user and ask before committing.
- Prefer 1–4 commits.

## Subjects and rationales

- Subject: imperative, user-visible outcome, no trailing period
  (`Stop double-applying discount codes`, not `fix bug`).
- `kind`: `feature` new capability, `fix` bug fixed, `refactor` same behavior,
  `chore` tooling/deps/docs, `revert` undoing an earlier change.
- Rationale: 1–2 sentences on why and how verified. Never claim tests ran if
  they did not.

## Explaining flags in plain language

Lead with the risk, then the choice (<= 2 sentences each, no Git jargon):

| Flag | Risk | Choice |
| --- | --- | --- |
| `SECRET_RISK` | Looks like a password or key; committing copies it into history. | Leave it out (default), or commit only if confirmed fake/safe |
| `MIXED_STAGED` | Part of this file was set aside to commit, and it changed again since. | Commit the whole current file, or leave it out |
| `TEST_WEAKENED` | Tests shrank while product code changed, reducing coverage. | Restore checks, or explain why removed |
| `BLOAT_CEILING` | File grew large at once, making later edits riskier. | Split now, or commit with follow-up note |
| `NEW_DEPENDENCY` | Adds an external package (harder to undo). | Confirm it is wanted |
| `UNVERIFIED_LARGE` | Sizeable change with no test touched. | Add/run tests, or commit noted as unverified |
