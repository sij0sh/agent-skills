<picture><img src="docs/assets/readme/hero.svg" alt="inspector: simple terms codebase maps and commit receipts" width="100%"></picture>

**inspector** compiles one offline `docs/report.html` that a non-technical builder can read: a clickable system map, blast radius per capability, and a build log that explains every commit in simple terms with warnings you can push back on.

<picture><img src="docs/assets/readme/report.png" alt="inspector report for its own repo: totals, effort split, clickable capability map, and per-capability cards" width="100%"></picture>

*inspector's own report: 4 capabilities across 13 product files, widest blast radius 89%.*

## Why inspector

- **Scripts measure, the agent explains.** `reportflow.py` computes LoC, churn, blast radius, test coverage, and warning flags. The agent only writes capped, jargon-free prose, and `verify` rejects digits, file names, or symbols in that prose.
- **Incremental, not regenerated.** File blurbs are keyed by git blob hash, so each commit refreshes only stale entries. `prep-commit` lists exactly which map, blurbs, and flags need attention.
- **Flags must be answered.** Every deterministic flag on a commit needs a matching simple terms watch-out with a copyable pushback prompt, or the receipt fails validation.
- **Honest coverage.** With `remember` installed, receipts add session evidence (test weakening, thrash, reversals). Without it, a regex fallback runs and the report is badged as such.

| Watch-out flag | Severity | Raised when |
|---|---|---|
| `COUPLING_JUMP` | high | New cross-capability edge, or a capability's blast radius jumps 10+ points |
| `TEST_WEAKENED` | high | Tests edited or weakened after a failure, or tests shrink while product code changes |
| `UNVERIFIED_CHANGE` | med | Over 30 product lines change with no verified test outcome |
| `BLOAT_CEILING` | med | A touched file exceeds 500 lines or grows 200+ in one commit |
| `NEW_DEPENDENCY` | med | An external package absent at the parent commit appears |
| `DESIGN_REVERSAL` | med | A change revisits an earlier decision or drifts its tests (`remember` only) |
| `SESSION_THRASH` | low | Two or more failed fixes or corrections on touched files in the session (`remember` only) |

## Quick start

**Requires:** Python 3.11+ and Git. Stdlib only. Optional: the `remember` skill, found automatically next to inspector or in `~/.agents/skills` / `~/.claude/skills`.

### Install

Installed with the rest of [agent-skills](../README.md#install). Manual-only (`disable-model-invocation: true`): no context cost until you type `/inspector`.

### First run

In the target repo, type `/inspector`. The agent scans, drafts `docs/report-data/map.json` and `files.json`, then renders. After each commit, call it again for a receipt. The script steps:

```bash
S=~/.agents/skills/inspector/scripts
python3 "$S/reportflow.py" scan
python3 "$S/reportflow.py" verify
```

```text
PASS: docs/report.html (4 capabilities, widest blast: Code Scanner & Memory Bridge 89%)
```

## Reference

| Command | Does |
|---|---|
| `scan` | Writes temp `facts.json` (provider, stale blurbs) |
| `prep-commit --rev HEAD` | Temp commit packet: map changes, stale blurbs, flags |
| `append --draft FILE` | Adds a receipt; script injects metrics and evidence |
| `rollup --since SHA --draft FILE` | Collapses a branch into one milestone receipt |
| `verify` | Strict validation against a fresh scan, renders HTML, deletes temp files |

Committed files: `docs/report-data/map.json`, `files.json`, `ledger.jsonl` (append-only), and `docs/report.html`. Schemas live in `schemas/`; contracts and writing rules in [references/](references/contracts.md).

<sub>Derived from `SKILL.md`, `VERSION` (0.1.3), `scripts/reportflow.py`, `scripts/receipt_rules.py`, `scripts/remember_bridge.py`, and `references/contracts.md`.</sub>
