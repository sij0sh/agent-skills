# remember-to-retcon

Layer 3 pipe adapter: `remember context` ContextPacket v1 (stdin) -> retcon CuratedCheckpoint v2 (stdout), or `--to-context` -> retcon ContextPacket (for `mergeContextPackets` / `compile --from-context`).

remember and retcon stay blind to each other; execution policy (thinking, write paths, invariants, baseline, primer, closing anchor) lives here.

Node >= 22.18 (runs `.ts` directly), stdlib only. Design: `remember/.agents/artifacts/retcon-adapter.md`.

## Use

`retcon` is published on npm as [`@retcon/core`](https://www.npmjs.com/package/@retcon/core) (bin `retcon`):
`npm install -g @retcon/core`, or run it ad hoc with `npx @retcon/core ...`. Verified end to end
against `@retcon/core@0.2.3` (`validate` + `compile --dry-run`, `validate --from-context`).

```bash
python3 "$S/remember.py" context "Fix promo cache mutation" --path src/discounts.ts --include-pitfalls \
  | node adapters/remember-to-retcon/remember-to-retcon.ts --thinking low --write-path src/discounts.ts \
  | retcon compile --cwd . --stdout > session.jsonl
# ad hoc, no global install:  | npx @retcon/core compile --cwd . --stdout > session.jsonl
```

Retcon's builtin `compile --from-context` expects its own packet shape (top-level `goal`,
`baseline_cmd`, `{start, end}` ranges), not remember's (`query.goal`, `test_cmd`, `{offset, limit}`
ranges) — that mismatch is what this adapter bridges.

Flags: `--goal`, `--thinking off|low|high|max` (low), `--write-path P` (repeat), `--invariant TEXT` (repeat), `--baseline CMD`, `--baseline-recorded FILE` (`{command, content, isError?, exitCode?}`; not with `--baseline`; replaces `test_cmd`), `--max-baseline-bytes N` (tail trim, default 16000, max 64000), `--no-baseline`, `--max-read-bytes N`, `--max-single-file-bytes N`, `--primer FILE` (retcon CheckpointPrimer JSON), `--to-context`. Errors exit 2.

Closing anchor omits file lists: retcon appends its post-budget read manifest.

In-process: `import { contextToCheckpoint, toRetconContext, trimBaselineTail } from "./remember-to-retcon.ts"`.

## Mapping

| ContextPacket | CuratedCheckpoint |
| --- | --- |
| `query.goal` | `task.goal` (`--goal` wins) |
| `query.paths`, `files[reason=target]` | `task.targets` |
| `files[]` (`ranges` -> one slice each) | `files` |
| `repo_map`, `repo` | `repo_map`, `repo` (head lowercased, 7-40 hex) |
| `pitfalls[verified!=false].text` | `verified_pitfalls` |
| `invariants[authority=human].text` + `--invariant` | `verified_invariants` |
| `test_cmd` | `baseline_cmd` (`--baseline` wins; `--baseline-recorded` -> `baseline_recorded`) |
| `budget.max_*_bytes` | `options.maxReadBytes` / `maxSingleFileBytes` |

Unknown packet fields ignored (tolerant reader).

## Test

`node --test 'adapters/*/test/*.test.ts'` (part of `mise run test`).
