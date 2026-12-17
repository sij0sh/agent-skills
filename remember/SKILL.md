---
name: remember
description: Memory for coding agents - known pitfalls, invariants, task state, and decisions from past sessions and commits, plus code relationships. Use at the start of sessions for discovery or when historic context would be useful. Skip for standalone questions, pure edits with no history needed, or when the user already gave full context.
---

# Remember

Recover historical evidence from current source, Git history, and past agent sessions--evidence only, not verified rules. Stop once you have enough evidence for the current task (or a command reports nothing found within the archive horizon) and proceed with the task.

Set `S` to this skill's absolute `scripts` directory (Python 3.11+; run from source root or pass `--repo DIR`). Pass `--format table` on `investigate`, `find`, `inspect`, `activity`, `signals`, `trace`, `show`, and `query` to avoid raw JSON coverage envelopes, and do not pipe output through `head`. The active session is excluded by default (`--include-current` includes it).

## Commands (`python3 "$S/remember.py" ...`)

| Command | Returns |
| --- | --- |
| `investigate [GOAL] [--path P] [--error E]` | Leads (`pitfall`, `invariant`, `task`, `decision`) and matching `prior_work` commits. |
| `map [PATH]` | Current source structure (and recent orientation primer). |
| `find TEXT` | Matching paths, symbols, or literal occurrences. |
| `inspect TARGET [--intent change\|bug\|review] [--changed] [--path P]` | Source, evidence leads, consumers, dependencies, and history for one item. |
| `activity TARGET` | Chronological recorded operations, outcomes, and witnesses for a file or symbol. |
| `signals TARGET` | Failed exchanges, corrections, checkpoint gaps, repeated reads, post-fix failures, and verification gaps. |
| `trace REF` | Branch-aware episode around a request, failure, checkpoint, or commit. |
| `show REF` | Full source, session event, commit, or `next[].ref` continuation. |
| `context GOAL [--path P] [--include-pitfalls] [--include-invariants]` | Unpaged `ContextPacket` v1 JSON: ranked files/ranges, repo map, pitfalls, invariants, verification targets, `test_cmd`, coverage. |
| `slices GOAL [--path P] [--symbol S] [--export-snapshots] [--cards]` | Unpaged `HistoricSliceSet` JSON: compaction-bounded session slices with Git anchors. |
| `audit SESSION_FILE [--prior-recording F] [--path P]` | Unpaged audit JSON for one session (no source graph): dimensions, test-weakening/unattributed-test signals, rereads, open calls. |
| `query 'SELECT ...' \| --preset NAME` | Read-only SQLite over built-in tables (`describe TABLE` lists columns; presets: `untested_hotspots`, `orphan_tests`, `vision_drift_tests`, `test_weakening_sessions`; `session_digests` summarizes sessions). |

## References (read only when needed)

- Read [references/runtime.md](references/runtime.md) when checking runtime contracts, SQL tables, presets, or archive horizon rules.
- Read [references/graph.md](references/graph.md) when you need `map`, `find`, `inspect`, or `show` graph details and flags.
- Read [references/history.md](references/history.md) when you need `investigate` views, `prior_work` ranking weights, episode/slice rules, `context` evidence fields, or `audit` output.
- Read [references/reader.md](references/reader.md) when configuring Fact-Plugins, setup, or harness recording formats (dsh, Antigravity, Pi).
- Read [references/architecture.md](references/architecture.md) when diagnosing remember's internal cache state (`$XDG_CACHE_HOME/remember`) or Python module flow.
