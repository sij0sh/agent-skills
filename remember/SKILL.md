---
name: remember
description: Memory for coding agents - known pitfalls, invariants, task state, and decisions from past sessions and commits, plus code relationships. Use at the start of sessions for discovery or when historic context would be useful.
---

# Remember

Recover historical evidence from current source, Git history, and past agent sessions--evidence only, not verified rules.

Set `S` to this skill's absolute `scripts` directory (Python 3.11+; run from source root or pass `--repo DIR`). Pass `--format table` on `investigate`, `trace`, `show`, `inspect`, `activity`, and `signals` to avoid raw JSON coverage envelopes, and do not pipe output through `head`. The active session is excluded by default (`--include-current` includes it).

## Commands (`python3 "$S/remember.py" ...`)

| Command | Returns |
| --- | --- |
| `investigate [GOAL] [--path P] [--error E] --format table` | Leads (`pitfall`, `invariant`, `task`, `decision`) and matching `prior_work` commits. |
| `map [PATH]` | Current source structure (and recent orientation primer). |
| `find TEXT --format table` | Matching paths, symbols, or literal occurrences. |
| `inspect TARGET [--intent change\|bug\|review] [--changed] [--path P] --format table` | Source, evidence leads, consumers, dependencies, and history for one item. |
| `activity TARGET --format table` | Chronological recorded operations, outcomes, and witnesses for a file or symbol. |
| `signals TARGET --format table` | Failed exchanges, corrections, checkpoint gaps, repeated reads, post-fix failures, and verification gaps. |
| `trace REF --format table` | Branch-aware episode around a request, failure, checkpoint, or commit. |
| `show REF --format table` | Full source, session event, commit, or `next[].ref` continuation. |
| `context GOAL [--path P] [--include-pitfalls]` | Unpaged `ContextPacket` v1 JSON: ranked files/ranges, repo map, pitfalls, `test_cmd`. |
| `slices GOAL [--path P] [--symbol S] [--export-snapshots] [--cards]` | Unpaged `HistoricSliceSet` JSON: compaction-bounded session slices with Git anchors. |
| `query 'SELECT ...' \| --preset NAME --format table` | Read-only SQLite over built-in tables (`describe TABLE` lists columns; presets: `untested_hotspots`, `orphan_tests`, `vision_drift_tests`, `test_weakening_sessions`; `session_digests` summarizes sessions). |

References: [runtime and SQL](references/runtime.md), [graph](references/graph.md), [history](references/history.md), [setup](references/reader.md)
